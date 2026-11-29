#!/usr/bin/env python3
"""Pi Dashboard: live server stats, file-share power switch and iPhone backup.

Python standard library only. Run on the Raspberry Pi:
    python3 server.py --set-password   # once
    python3 server.py                  # serves http://<pi>:8080
"""
import getpass
import hashlib
import hmac
import json
import os
import random
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
PORT = int(os.environ.get("DASH_PORT", "8080"))
DISK = os.environ.get("DASH_DISK", "/mnt/hdd")
BACKUP_DIR = Path(os.environ.get("DASH_BACKUP_DIR", os.path.join(DISK, "iPhone Backup")))
PASS_FILE = ROOT / "password.hash"
SECRET_FILE = ROOT / "secret.key"
DEMO = os.environ.get("DASH_DEMO") == "1"  # fake stats, no system commands: try the UI on any PC
SESSION_DAYS = 30
FREE_SPACE_RESERVE = 1024**3  # never fill the disk to the last byte
CHUNK = 1024 * 1024

STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
}

# ---------------------------------------------------------------- auth

def hash_password(pw, salt=None, rounds=200_000):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), rounds).hex()
    return f"pbkdf2${rounds}${salt}${digest}"


def check_password(pw, stored):
    try:
        _, rounds, salt, digest = stored.strip().split("$")
        return hmac.compare_digest(hash_password(pw, salt, int(rounds)).split("$")[3], digest)
    except ValueError:
        return False


def write_private(path, text):
    """Create/replace a file that only the owner can read, with no readable window."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def load_secret():
    # Read on every check, so --set-password logs everyone out without a restart.
    try:
        return bytes.fromhex(SECRET_FILE.read_text().strip())
    except (OSError, ValueError):
        write_private(SECRET_FILE, secrets.token_hex(32))
        return bytes.fromhex(SECRET_FILE.read_text().strip())


def make_token(secret, now=None):
    exp = str(int((now or time.time()) + SESSION_DAYS * 86400))
    return exp + "." + hmac.new(secret, exp.encode(), "sha256").hexdigest()


def token_valid(secret, token, now=None):
    exp, _, sig = (token or "").partition(".")
    if not exp.isdigit():
        return False
    good = hmac.new(secret, exp.encode(), "sha256").hexdigest()
    return hmac.compare_digest(good, sig) and int(exp) > (now or time.time())


class LoginLimiter:
    """5 wrong passwords from one IP -> locked for 60 s."""

    def __init__(self, limit=5, lock=60):
        self.limit, self.lock, self.fails, self.mu = limit, lock, {}, threading.Lock()

    def blocked(self, ip, now=None):
        now = now or time.time()
        with self.mu:
            n, until = self.fails.get(ip, (0, 0))
            return n >= self.limit and until > now

    def record(self, ip, ok, now=None):
        now = now or time.time()
        with self.mu:
            if ok:
                self.fails.pop(ip, None)
                return
            n, until = self.fails.get(ip, (0, 0))
            if n >= self.limit and until <= now:
                n = 0  # lock expired: start counting again
            self.fails[ip] = (n + 1, now + self.lock)

# ---------------------------------------------------------------- stats

def read(path, default=""):
    try:
        return Path(path).read_text()
    except OSError:
        return default


def run(cmd, timeout=3):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


class Cached:
    """Run an expensive reader at most once per `ttl` seconds."""

    def __init__(self, fn, ttl):
        self.fn, self.ttl, self.at, self.val, self.mu = fn, ttl, 0, None, threading.Lock()

    def __call__(self):
        with self.mu:
            if time.time() - self.at > self.ttl:
                self.val, self.at = self.fn(), time.time()
            return self.val


def decode_throttled(raw):
    """vcgencmd get_throttled bits -> readable flags."""
    try:
        v = int(raw.split("=")[-1], 16)
    except ValueError:
        return None
    names = {0: "under_voltage", 1: "freq_capped", 2: "throttled", 3: "soft_temp_limit"}
    return {
        "now": [n for b, n in names.items() if v >> b & 1],
        "since_boot": [n for b, n in names.items() if v >> (b + 16) & 1],
    }


def cpu_sample():
    parts = read("/proc/stat").split("\n", 1)[0].split()[1:]
    vals = [int(x) for x in parts] or [0, 0, 0, 0, 0]
    return sum(vals), vals[3] + (vals[4] if len(vals) > 4 else 0)


def net_bytes():
    out = {}
    for line in read("/proc/net/dev").splitlines()[2:]:
        name, _, rest = line.partition(":")
        f = rest.split()
        if len(f) >= 9:
            out[name.strip()] = (int(f[0]), int(f[8]))
    return out


def meminfo():
    m = {}
    for line in read("/proc/meminfo").splitlines():
        k, _, v = line.partition(":")
        m[k] = int(v.split()[0]) * 1024 if v.strip() else 0
    total = m.get("MemTotal", 0)
    return {"total": total, "used": total - m.get("MemAvailable", 0)}


def disk(path):
    if path != "/" and not os.path.ismount(path):
        return {"mounted": False}
    u = shutil.disk_usage(path)
    return {"mounted": True, "total": u.total, "used": u.used, "free": u.free}


def wifi_signal():
    for line in read("/proc/net/wireless").splitlines()[2:]:
        f = line.split()
        if f and f[0].rstrip(":") == "wlan0":
            return int(float(f[3]))
    return None


def interfaces():
    try:
        data = json.loads(run(["ip", "-j", "-4", "addr"]) or "[]")
    except json.JSONDecodeError:
        data = []
    out = {}
    for i in data:
        addrs = [a["local"] for a in i.get("addr_info", []) if a.get("family") == "inet"]
        out[i["ifname"]] = {"ip": addrs[0] if addrs else None, "up": "UP" in i.get("flags", [])}
    eth = out.get("eth0")
    if eth:
        speed = read("/sys/class/net/eth0/speed").strip()
        eth["speed_mbps"] = int(speed) if speed.isdigit() and int(speed) > 0 else None
    wl = out.get("wlan0")
    if wl:
        wl["ssid"] = run(["nmcli", "-t", "-g", "GENERAL.CONNECTION", "device", "show", "wlan0"]) or None
        wl["signal_dbm"] = wifi_signal()
    return out


def tailscale():
    try:
        st = json.loads(run(["tailscale", "status", "--json"], timeout=4) or "{}")
    except json.JSONDecodeError:
        st = {}
    if not st:
        return {"installed": shutil.which("tailscale") is not None, "running": False}
    me = st.get("Self") or {}
    peers = [
        {
            "name": p.get("HostName"),
            "os": p.get("OS"),
            "ip": (p.get("TailscaleIPs") or [None])[0],
            "online": bool(p.get("Online")),
        }
        for p in (st.get("Peer") or {}).values()
    ]
    return {
        "installed": True,
        "running": st.get("BackendState") == "Running",
        "ip": (me.get("TailscaleIPs") or [None])[0],
        "name": me.get("HostName"),
        "dns": (me.get("DNSName") or "").rstrip(".") or None,
        "peers": sorted(peers, key=lambda p: (not p["online"], p["name"] or "")),
    }


def service_active(name):
    return run(["systemctl", "is-active", name]) == "active"


def backup_summary():
    count, size, recent = 0, 0, []
    if BACKUP_DIR.is_dir():
        for p in BACKUP_DIR.rglob("*"):
            if p.is_file() and not p.name.endswith(".part"):
                st = p.stat()
                count += 1
                size += st.st_size
                recent.append((st.st_mtime, p.name, st.st_size))
    recent.sort(reverse=True)
    return {
        "dir": str(BACKUP_DIR),
        "count": count,
        "bytes": size,
        "recent": [{"name": n, "size": s, "mtime": int(t)} for t, n, s in recent[:8]],
    }


class Stats:
    def __init__(self):
        self.mu = threading.Lock()
        self.cpu_prev = cpu_sample()
        self.net_prev = (time.time(), net_bytes())
        self.throttled = Cached(lambda: decode_throttled(run(["vcgencmd", "get_throttled"])), 10)
        self.ifaces = Cached(interfaces, 5)
        self.ts = Cached(tailscale, 5)
        self.share = Cached(lambda: service_active("smbd"), 2)
        self.backups = Cached(backup_summary, 20)
        self.model = read("/proc/device-tree/model").strip("\x00\n ") or "Linux server"

    def rates(self):
        with self.mu:
            total, idle = cpu_sample()
            pt, pi = self.cpu_prev
            self.cpu_prev = (total, idle)
            cpu = 0.0 if total == pt else 100.0 * (1 - (idle - pi) / (total - pt))
            now, cur = time.time(), net_bytes()
            t0, prev = self.net_prev
            self.net_prev = (now, cur)
            dt = max(now - t0, 0.001)
            net = {
                k: {"rx": max(0, (v[0] - prev[k][0]) / dt), "tx": max(0, (v[1] - prev[k][1]) / dt)}
                for k, v in cur.items()
                if k in prev
            }
        return round(max(0.0, min(cpu, 100.0)), 1), net

    def snapshot(self):
        if DEMO:
            return demo_snapshot(self)
        cpu, net = self.rates()
        temp = read("/sys/class/thermal/thermal_zone0/temp").strip()
        return {
            "host": socket.gethostname(),
            "user": getpass.getuser(),  # the Samba login is the same user the service runs as
            "model": self.model,
            "time": int(time.time()),
            "uptime": int(float(read("/proc/uptime", "0").split()[0])),
            "load": os.getloadavg(),
            "cpu": cpu,
            "temp_c": round(int(temp) / 1000, 1) if temp.isdigit() else None,
            "throttled": self.throttled(),
            "mem": meminfo(),
            "disk": disk(DISK),
            "sd": disk("/"),
            "net": net,
            "ifaces": self.ifaces(),
            "tailscale": self.ts(),
            "share_on": self.share(),
            "backup": self.backups(),
        }

DEMO_STATE = {"share_on": True, "started": time.time()}


def demo_snapshot(stats):
    t = 52 + 6 * random.random()
    gb = 1000**3
    return {
        "host": "HEET-PATEL", "user": "heet_patel", "model": "Raspberry Pi 4 Model B (demo)", "time": int(time.time()),
        "uptime": int(time.time() - DEMO_STATE["started"]), "load": (0.42, 0.37, 0.30), "cpu": round(8 + 20 * random.random(), 1),
        "temp_c": round(t, 1), "throttled": {"now": [], "since_boot": []},
        "mem": {"total": 4 * gb, "used": int(1.3 * gb)},
        "disk": {"mounted": True, "total": 1000 * gb, "used": 271 * gb, "free": 729 * gb},
        "sd": {"mounted": True, "total": 15 * gb, "used": 6 * gb, "free": 9 * gb},
        "net": {"eth0": {"rx": random.random() * 4e6, "tx": random.random() * 6e5},
                "wlan0": {"rx": 1200.0, "tx": 800.0}, "tailscale0": {"rx": 3000.0, "tx": 1500.0}},
        "ifaces": {"eth0": {"ip": "192.168.31.87", "up": True, "speed_mbps": 1000},
                   "wlan0": {"ip": "192.168.31.140", "up": True, "ssid": "Home Wi-Fi", "signal_dbm": -58},
                   "tailscale0": {"ip": "100.87.199.127", "up": True}},
        "tailscale": {"installed": True, "running": True, "ip": "100.87.199.127", "name": "heet-patel",
                      "dns": "heet-patel.tail.ts.net",
                      "peers": [{"name": "desktop", "os": "windows", "ip": "100.67.161.45", "online": True},
                                {"name": "iphone", "os": "iOS", "ip": "100.90.1.2", "online": False}]},
        "share_on": DEMO_STATE["share_on"],
        "backup": stats.backups(),
    }

# ---------------------------------------------------------------- backup upload

SAFE_NAME = re.compile(r"[^\w.\- ()]+")


def safe_filename(name):
    """Accept any name the phone sends; keep only a harmless base name."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    base = SAFE_NAME.sub("_", base).strip(" .")
    return base[:150] or "file"


def target_path(name, mtime, size, root=None):
    """Month folder for the file. Returns (path, already_backed_up)."""
    when = datetime.fromtimestamp(mtime) if mtime else datetime.now()
    folder = (root or BACKUP_DIR) / when.strftime("%Y") / when.strftime("%m")
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    cand, n = folder / name, 1
    while cand.exists():
        if cand.stat().st_size == size:
            return cand, True
        cand = folder / f"{stem} ({n}){dot}{ext}"
        n += 1
    return cand, False

# ---------------------------------------------------------------- actions

ACTIONS = {
    "share_on": ["sudo", "-n", "systemctl", "start", "smbd"],
    "share_off": ["sudo", "-n", "systemctl", "stop", "smbd"],
    "reboot": ["sudo", "-n", "systemctl", "reboot"],
    "shutdown": ["sudo", "-n", "systemctl", "poweroff"],
}
DELAYED = {"reboot", "shutdown"}  # answer the browser first, then go down

# ---------------------------------------------------------------- http


class App:
    def __init__(self):
        load_secret()
        self.limiter = LoginLimiter()
        self.stats = Stats()


class Handler(BaseHTTPRequestHandler):
    app: "App"
    server_version = "PiDashboard/1.0"
    timeout = 60  # a stalled client cannot hold a thread forever

    def log_message(self, *args):
        if os.environ.get("DASH_DEBUG"):
            super().log_message(*args)

    def send_json(self, obj, code=200, headers=None):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def cookie_token(self):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "pidash":
                return v
        return None

    def authed(self):
        return token_valid(load_secret(), self.cookie_token())

    def body_size(self):
        """Content-Length as an int; -1 when missing, negative or not a number."""
        try:
            n = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return -1
        return n if n >= 0 else -1

    def read_json(self, limit=4096):
        n = self.body_size()
        if n < 0 or n > limit:
            return None
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return None

    def do_GET(self):
        path = urlparse(self.path).path
        if path in STATIC:
            fname, ctype = STATIC[path]
            f = WEB / fname
            if not f.exists():
                return self.send_error(404)
            data = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)
        elif path == "/api/stats":
            if not self.authed():
                return self.send_json({"error": "login"}, 401)
            self.send_json(self.app.stats.snapshot())
        elif path == "/api/session":
            self.send_json({"authed": self.authed(), "has_password": PASS_FILE.exists()})
        else:
            self.send_error(404)

    def do_POST(self):
        path = urlparse(self.path).path
        # A custom header forces a CORS preflight, which we never answer: blocks cross-site posts.
        if self.headers.get("X-Pi-Dash") != "1":
            return self.send_json({"error": "bad request"}, 400)
        if path == "/api/login":
            return self.login()
        if path == "/api/logout":
            return self.send_json({"ok": True}, headers={"Set-Cookie": "pidash=; Max-Age=0; Path=/; SameSite=Strict"})
        if not self.authed():
            return self.send_json({"error": "login"}, 401)
        if path == "/api/action":
            return self.action()
        if path == "/api/upload":
            return self.upload()
        self.send_error(404)

    def login(self):
        ip = self.client_address[0]
        if self.app.limiter.blocked(ip):
            return self.send_json({"error": "Too many tries. Wait a minute."}, 429)
        body = self.read_json() or {}
        stored = PASS_FILE.read_text() if PASS_FILE.exists() else ""
        ok = bool(stored) and check_password(str(body.get("password", "")).strip(), stored)
        self.app.limiter.record(ip, ok)
        if not ok:
            return self.send_json({"error": "Wrong password"}, 403)
        cookie = f"pidash={make_token(load_secret())}; Max-Age={SESSION_DAYS * 86400}; Path=/; HttpOnly; SameSite=Strict"
        self.send_json({"ok": True}, headers={"Set-Cookie": cookie})

    def action(self):
        name = (self.read_json() or {}).get("action")
        if name not in ACTIONS:
            return self.send_json({"error": "unknown action"}, 400)
        cmd = ACTIONS[name]
        if DEMO:
            if name.startswith("share_"):
                DEMO_STATE["share_on"] = name == "share_on"
            return self.send_json({"ok": True, "action": name, "share_on": DEMO_STATE["share_on"]})
        if name in DELAYED:
            self.send_json({"ok": True, "action": name})
            threading.Timer(2.5, lambda: subprocess.run(cmd, capture_output=True, timeout=20)).start()
            return
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        self.app.stats.share.at = 0  # force a fresh status on next poll
        if res.returncode != 0:
            return self.send_json({"error": res.stderr.strip() or "command failed"}, 500)
        self.send_json({"ok": True, "action": name, "share_on": service_active("smbd")})

    def upload(self):
        q = parse_qs(urlparse(self.path).query)
        size = self.body_size()
        if size < 0:
            return self.send_json({"error": "missing size"}, 411)
        # Without this check a missing disk would silently fill the SD card.
        if not DEMO and not os.path.ismount(DISK):
            self.drain(size)
            return self.send_json({"error": "Hard disk is not mounted"}, 503)
        if size > shutil.disk_usage(DISK).free - FREE_SPACE_RESERVE:
            self.drain(size)
            return self.send_json({"error": "Not enough space on the hard disk"}, 507)
        name = safe_filename(q.get("name", ["file"])[0])
        try:
            mtime = int(q.get("mtime", ["0"])[0]) / 1000
        except ValueError:
            mtime = 0
        dest, exists = target_path(name, mtime, size)
        if exists:
            self.drain(size)
            return self.send_json({"ok": True, "skipped": True, "name": dest.name})
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        left = size
        try:
            with open(tmp, "wb") as f:
                while left:
                    buf = self.rfile.read(min(CHUNK, left))
                    if not buf:
                        raise ConnectionError("upload cut off")
                    f.write(buf)
                    left -= len(buf)
                f.flush()
                os.fsync(f.fileno())
            if mtime:
                os.utime(tmp, (mtime, mtime))
            os.replace(tmp, dest)  # only complete files get the real name
        except (OSError, ConnectionError) as e:
            tmp.unlink(missing_ok=True)
            return self.send_json({"error": str(e)}, 500)
        self.app.stats.backups.at = 0
        self.send_json({"ok": True, "skipped": False, "name": dest.name, "folder": str(dest.parent)})

    def drain(self, size):
        while size > 0:
            buf = self.rfile.read(min(CHUNK, size))
            if not buf:
                break
            size -= len(buf)


def set_password():
    pw = getpass.getpass("New dashboard password: ")
    if len(pw) < 6:
        sys.exit("Use at least 6 characters.")
    if getpass.getpass("Again: ") != pw:
        sys.exit("Passwords do not match.")
    write_private(PASS_FILE, hash_password(pw))
    write_private(SECRET_FILE, secrets.token_hex(32))  # log out every old session
    print("Password saved.")


def main():
    if "--set-password" in sys.argv:
        return set_password()
    Handler.app = App()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    srv.daemon_threads = True
    print(f"Pi Dashboard on http://0.0.0.0:{PORT}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
