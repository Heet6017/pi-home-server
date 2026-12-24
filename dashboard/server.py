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
import math
import mimetypes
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
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlparse

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
PORT = int(os.environ.get("DASH_PORT", "8080"))
DISK = os.environ.get("DASH_DISK", "/mnt/hdd")
BACKUP_DIR = Path(os.environ.get("DASH_BACKUP_DIR", os.path.join(DISK, "iPhone Backup")))
PASS_FILE = ROOT / "password.hash"
SECRET_FILE = ROOT / "secret.key"
HISTORY_FILE = ROOT / "history.json"
PIHOLE_KEY = ROOT / "pihole.key"
PIHOLE_API = os.environ.get("DASH_PIHOLE_API", "http://127.0.0.1/api")
DOCKER_IMG = "docker-data.img"  # Docker's disk image (homelab/) holds databases and secrets: never list or serve it
TRASH = ".dashboard-trash"  # deletes go here first; nothing is erased by one tap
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


class Background:
    """Refresh a slow reader (seconds-long) on its own thread so page loads never wait for it."""

    def __init__(self, fn, every, initial=None):
        self.fn, self.every, self.val, self.at = fn, every, initial, 0
        self.wake = threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            try:
                self.val = self.fn()
            except Exception as e:  # keep the thread alive; show the reason in the UI
                self.val = {"available": False, "reason": str(e)}
            self.wake.wait(self.every)
            self.wake.clear()

    def __call__(self):
        return self.val

    def refresh(self):
        self.wake.set()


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


# ---------------------------------------------------------------- file browser

def safe_path(rel):
    """Map a path from the browser to a real path that is guaranteed to stay on the disk."""
    root = os.path.realpath(DISK)
    p = os.path.realpath(os.path.join(root, str(rel or "").replace("\\", "/").lstrip("/")))
    if os.path.commonpath([root, p]) != root:
        raise ValueError("path is outside the disk")
    if os.path.relpath(p, root).lower() == DOCKER_IMG:
        raise ValueError("this file is protected")
    return Path(p)


def rel_of(path):
    r = os.path.relpath(path, os.path.realpath(DISK)).replace("\\", "/")
    return "" if r == "." else r


def list_dir(rel):
    d = safe_path(rel)
    out = []
    with os.scandir(d) as it:
        for e in it:
            if e.name in (TRASH, DOCKER_IMG, "System Volume Information", "$RECYCLE.BIN") or e.name.endswith(".part"):
                continue
            try:
                st = e.stat()
                is_dir = e.is_dir()
            except OSError:
                continue
            out.append({"name": e.name, "dir": is_dir, "size": 0 if is_dir else st.st_size, "mtime": int(st.st_mtime)})
    out.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    return {"path": rel_of(d), "items": out}


INLINE_OK = {
    "image/jpeg", "image/png", "image/gif", "image/webp", "image/heic", "image/heif",
    "video/mp4", "video/quicktime", "video/webm", "video/x-m4v",
    "audio/mpeg", "audio/mp4", "audio/x-m4a", "audio/wav", "audio/x-wav", "application/pdf", "text/plain",
}


def parse_range(header, size):
    """'bytes=a-b' -> (start, end) inclusive; None = whole file; 'bad' = not satisfiable."""
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", (header or "").strip())
    if not m or not (m.group(1) or m.group(2)):
        return None
    if m.group(1):
        start = int(m.group(1))
        end = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
    else:
        start, end = max(0, size - int(m.group(2))), size - 1
    return (start, end) if start <= end else "bad"


def fs_op(op, rel, name=""):
    target = safe_path(rel)
    root = os.path.realpath(DISK)
    if op == "mkdir":
        new = target / safe_filename(name)
        new.mkdir()
        return rel_of(new)
    if str(target) == root:
        raise ValueError("cannot change the disk itself")
    if op == "rename":
        new = target.parent / safe_filename(name)
        if new.exists():
            raise FileExistsError(f"{new.name} already exists")
        target.rename(new)
        return rel_of(new)
    if op == "trash":
        bin_ = Path(root) / TRASH
        bin_.mkdir(exist_ok=True)
        dest = bin_ / f"{datetime.now():%Y%m%d-%H%M%S}-{target.name}"
        shutil.move(str(target), str(dest))
        return rel_of(dest)
    raise ValueError("unknown operation")

# ---------------------------------------------------------------- disk health

def disk_device():
    for line in read("/proc/mounts").splitlines():
        f = line.split()
        if len(f) > 1 and f[1] == DISK and f[0].startswith("/dev/sd"):
            return re.sub(r"\d+$", "", f[0])  # /dev/sda1 -> /dev/sda
    return None


def parse_smart(j):
    attrs = {a.get("id"): (a.get("raw") or {}).get("value", 0) for a in (j.get("ata_smart_attributes") or {}).get("table", [])}
    bad = sum(attrs.get(i, 0) or 0 for i in (5, 197, 198))
    passed = (j.get("smart_status") or {}).get("passed")
    return {
        "available": True,
        "model": j.get("model_name"),
        "passed": passed,
        "verdict": "failing" if passed is False else "warning" if bad else "healthy",
        "temp_c": (j.get("temperature") or {}).get("current"),
        "power_on_hours": (j.get("power_on_time") or {}).get("hours"),
        "bad_sectors": bad,
    }


def smart():
    dev = disk_device()
    if not dev or not re.fullmatch(r"/dev/sd[a-z]", dev):
        return {"available": False, "reason": "Hard disk not found"}
    if not os.path.exists("/usr/sbin/smartctl"):
        return {"available": False, "reason": "Health tool not installed (run install.sh again)"}
    for extra in (["-d", "sat"], []):  # most USB casings need -d sat
        out = run(["sudo", "-n", "/usr/sbin/smartctl", "-j", "-H", "-A", *extra, dev], timeout=20)
        try:
            j = json.loads(out)
        except json.JSONDecodeError:
            continue
        if "smart_status" in j:
            return parse_smart(j)
    return {"available": False, "reason": "This USB casing does not share health data"}

# ---------------------------------------------------------------- 24 h history

class History:
    """One point a minute for 24 h: [unix time, temp °C, cpu %, disk used %]."""

    def __init__(self, path, keep=1440):
        self.path, self.keep, self.mu = path, keep, threading.Lock()
        try:
            self.points = json.loads(path.read_text())[-keep:]
        except (OSError, ValueError):
            self.points = []

    def add(self, point):
        with self.mu:
            self.points.append(point)
            del self.points[:-self.keep]

    def get(self):
        with self.mu:
            return list(self.points)

    def save(self):
        with self.mu:
            data = json.dumps(self.points)
        try:
            self.path.write_text(data)
        except OSError:
            pass


def history_loop(hist, every=60):
    prev, n = cpu_sample(), 0
    while True:
        time.sleep(every)
        total, idle = cpu_sample()
        pt, pi = prev
        prev = (total, idle)
        cpu = 0.0 if total == pt else round(100 * (1 - (idle - pi) / (total - pt)), 1)
        temp = read("/sys/class/thermal/thermal_zone0/temp").strip()
        d = disk(DISK)
        hist.add([int(time.time()), round(int(temp) / 1000, 1) if temp.isdigit() else None, cpu,
                  round(100 * d["used"] / d["total"], 2) if d.get("mounted") else None])
        n += 1
        if n % 5 == 0:
            hist.save()


def demo_history():
    now = int(time.time())
    return [[now - (1440 - i) * 60, round(48 + 8 * abs(((i / 120) % 2) - 1) + random.random(), 1),
             round(5 + 25 * random.random() ** 3, 1), round(27.1 + i * 0.0002, 2)] for i in range(1440)]

# ---------------------------------------------------------------- services and updates

SERVICES = {"smbd": "File sharing (Samba)", "tailscaled": "Tailscale", "ssh": "SSH remote login", "pi-dashboard": "This dashboard"}


def services():
    return [{"unit": u, "name": n, "active": DEMO or service_active(u)} for u, n in SERVICES.items()]


class Updater:
    """Runs apt in the background so the page stays responsive; keeps the last lines of output."""

    def __init__(self):
        self.mu = threading.Lock()
        self.running, self.ok, self.finished = False, None, None
        self.log = deque(maxlen=200)
        self.count = Background(lambda: 3 if DEMO else self.check(), 3600)

    @staticmethod
    def check():
        out = run(["apt", "list", "--upgradable"], timeout=30)
        return len([l for l in out.splitlines() if "/" in l]) if out else None

    def status(self):
        return {"running": self.running, "ok": self.ok, "finished": self.finished,
                "upgradable": self.count(),
                "reboot_required": os.path.exists("/run/reboot-required")}

    def start(self):
        with self.mu:
            if self.running:
                return False
            self.running, self.ok = True, None
            self.log.clear()
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def _run(self):
        ok = True
        steps = [[sys.executable, "-c", "print('demo: pretending to update')"]] if DEMO else [
            ["sudo", "-n", "/usr/bin/apt-get", "update"],
            ["sudo", "-n", "/usr/bin/apt-get", "-y", "upgrade"],
        ]
        for cmd in steps:
            self.log.append("$ " + " ".join(cmd[2:] if cmd[0] == "sudo" else cmd))
            try:
                p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True)
                for line in p.stdout:
                    self.log.append(line.rstrip())
                ok = p.wait() == 0 and ok
            except OSError as e:
                self.log.append(str(e))
                ok = False
            if not ok:
                break
        self.count.refresh()
        with self.mu:
            self.running, self.ok, self.finished = False, ok, int(time.time())


# ---------------------------------------------------------------- ad blocker (Pi-hole v6) and devices

class PiHole:
    """Talks to Pi-hole's local REST API; keeps one session and logs in again when it expires."""

    def __init__(self):
        self.sid, self.mu = None, threading.Lock()

    @staticmethod
    def installed():
        return os.path.exists("/usr/local/bin/pihole") or shutil.which("pihole") is not None

    def _req(self, method, path, body=None):
        headers = {"Content-Type": "application/json"}
        if self.sid:
            headers["X-FTL-SID"] = self.sid
        req = urllib.request.Request(PIHOLE_API + path, method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read() or b"{}")

    def _login(self):
        self.sid = None
        s = self._req("POST", "/auth", {"password": read(PIHOLE_KEY).strip()}).get("session") or {}
        if not s.get("valid"):
            raise PermissionError("Ad blocker password is wrong. Run install.sh again to relink it.")
        self.sid = s.get("sid")

    def call(self, method, path, body=None):
        with self.mu:
            try:
                if not self.sid:
                    self._login()
                return self._req(method, path, body)
            except urllib.error.HTTPError as e:
                if e.code != 401:
                    raise
                self._login()  # session expired
                return self._req(method, path, body)

    def stats(self):
        if not self.installed():
            return {"installed": False}
        if not PIHOLE_KEY.exists():
            return {"installed": True, "linked": False}
        try:
            s = self.call("GET", "/stats/summary")
            b = self.call("GET", "/dns/blocking")
            top = self.call("GET", "/stats/top_domains?blocked=true&count=5")
        except (OSError, ValueError, PermissionError) as e:
            return {"installed": True, "linked": True, "error": str(getattr(e, "reason", e))}
        q, c, g = s.get("queries") or {}, s.get("clients") or {}, s.get("gravity") or {}
        return {
            "installed": True, "linked": True,
            "enabled": b.get("blocking") == "enabled", "timer": b.get("timer"),
            "queries": q.get("total"), "blocked": q.get("blocked"), "percent": q.get("percent_blocked"),
            "clients": c.get("active"), "domains": g.get("domains_being_blocked"),
            "top": [{"domain": d.get("domain"), "count": d.get("count")} for d in top.get("domains") or []],
        }

    def set_blocking(self, on, timer=None):
        self.call("POST", "/dns/blocking", {"blocking": on, "timer": timer})


DEMO_ADS = {"installed": True, "linked": True, "enabled": True, "timer": None, "queries": 18432, "blocked": 4211,
            "percent": 22.8, "clients": 7, "domains": 1_243_811,
            "top": [{"domain": "ads.example-tracker.com", "count": 812}, {"domain": "telemetry.example.net", "count": 455},
                    {"domain": "pixel.example-ads.io", "count": 301}]}


def disk_clients():
    """IP addresses that have the hard disk open over Samba right now."""
    out = run(["sudo", "-n", "/usr/bin/smbstatus", "--json"], timeout=6)
    try:
        sessions = (json.loads(out).get("sessions") or {}).values()
    except (json.JSONDecodeError, AttributeError):
        return None
    return sorted({s.get("remote_machine") for s in sessions if s.get("remote_machine")})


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
        demo_health = {"available": True, "model": "WDC WD10SPZX (demo)", "passed": True, "verdict": "healthy",
                       "temp_c": 38, "power_on_hours": 5120, "bad_sectors": 0}
        self.health = Background((lambda: demo_health) if DEMO else smart, 1800, {"available": False, "reason": "Checking…"})
        self.services = Cached(services, 5)
        self.updates = Updater()
        self.pihole = PiHole()
        self.ads = Background((lambda: dict(DEMO_ADS)) if DEMO else self.pihole.stats, 10, {"installed": False})
        self.disk_clients = Background((lambda: ["192.168.1.20", "100.64.0.11"]) if DEMO else disk_clients, 10)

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
        base = demo_snapshot(self) if DEMO else self.live()
        base.update(health=self.health(), services=self.services(), updates=self.updates.status(),
                    ads=self.ads(), disk_clients=self.disk_clients())
        return base

    def live(self):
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
        "host": "pi-server", "user": "pi", "model": "Raspberry Pi 4 Model B (demo)", "time": int(time.time()),
        "uptime": int(time.time() - DEMO_STATE["started"]), "load": (0.42, 0.37, 0.30), "cpu": round(8 + 20 * random.random(), 1),
        "temp_c": round(t, 1), "throttled": {"now": [], "since_boot": []},
        "mem": {"total": 4 * gb, "used": int(1.3 * gb)},
        "disk": {"mounted": True, "total": 1000 * gb, "used": 271 * gb, "free": 729 * gb},
        "sd": {"mounted": True, "total": 15 * gb, "used": 6 * gb, "free": 9 * gb},
        "net": {"eth0": {"rx": random.random() * 4e6, "tx": random.random() * 6e5},
                "wlan0": {"rx": 1200.0, "tx": 800.0}, "tailscale0": {"rx": 3000.0, "tx": 1500.0}},
        "ifaces": {"eth0": {"ip": "192.168.1.50", "up": True, "speed_mbps": 1000},
                   "wlan0": {"ip": "192.168.1.51", "up": True, "ssid": "Home Wi-Fi", "signal_dbm": -58},
                   "tailscale0": {"ip": "100.64.0.10", "up": True}},
        "tailscale": {"installed": True, "running": True, "ip": "100.64.0.10", "name": "pi-server",
                      "dns": "pi-server.example.ts.net",
                      "peers": [{"name": "laptop", "os": "windows", "ip": "100.64.0.11", "online": True},
                                {"name": "iphone", "os": "iOS", "ip": "100.64.0.12", "online": False}]},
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


def target_path(name, mtime, size, root=None, folder=None):
    """Month folder for the file (or `folder` when given). Returns (path, already_saved)."""
    if folder is None:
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
    **{f"restart_{u}": ["sudo", "-n", "systemctl", "restart", u] for u in SERVICES},
}
DELAYED = {"reboot", "shutdown", "restart_pi-dashboard"}  # answer the browser first, then go down

# ---------------------------------------------------------------- sleep schedule
# A Pi 4 cannot power itself back on, so "off" = sleep: Docker/Coolify and the file share
# stop and the CPU drops to its lowest speed. Pi-hole DNS and this dashboard keep running.
SCHEDULE_FILE = ROOT / "schedule.json"
GOVERNOR = "/sys/devices/system/cpu/cpufreq/policy0/scaling_governor"
SLEEP_CMDS = [["sudo", "-n", "systemctl", "stop", "docker.socket", "docker", "containerd"],
              ["sudo", "-n", "systemctl", "stop", "smbd"]]
WAKE_CMDS = [["sudo", "-n", "systemctl", "start", "containerd", "docker"],
             ["sudo", "-n", "systemctl", "start", "smbd"]]


def parse_hhmm(s):
    """'23:05' -> minutes since midnight; ValueError for anything else."""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(s))
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise ValueError("Time must look like 23:00")
    return int(m[1]) * 60 + int(m[2])


def in_sleep_window(now_min, off, on):
    """True when now is in [off, on). The window may cross midnight (23:00 -> 07:00)."""
    if off == on:
        return False
    return off <= now_min < on if off < on else (now_min >= off or now_min < on)


class Schedule:
    def __init__(self, path=SCHEDULE_FILE):
        self.path = path
        self.cfg = {"enabled": False, "off": "23:00", "on": "07:00"}
        try:
            self.cfg.update(json.loads(path.read_text()))
        except (OSError, ValueError):
            pass
        self.state, self.error, self.since = None, None, None  # state as last applied
        self.lock = threading.Lock()
        self.kick = threading.Event()

    def set(self, enabled, off, on):
        if parse_hhmm(off) == parse_hhmm(on):
            raise ValueError("Off and on times must be different")
        with self.lock:
            self.cfg = {"enabled": bool(enabled), "off": off, "on": on}
            self.path.write_text(json.dumps(self.cfg))
        self.kick.set()  # apply now, not at the next 30 s tick

    def wanted(self, now=None):
        t = now or datetime.now()
        if self.cfg["enabled"] and in_sleep_window(t.hour * 60 + t.minute, parse_hhmm(self.cfg["off"]), parse_hhmm(self.cfg["on"])):
            return "sleeping"
        return "awake"

    def tick(self):
        with self.lock:
            want = self.wanted()
            if self.state is None and not self.cfg["enabled"]:
                self.state = want  # timer never on: leave Docker, Samba and the CPU alone
            if want == self.state:
                return
            errs = []
            if not DEMO:
                for cmd in SLEEP_CMDS if want == "sleeping" else WAKE_CMDS:
                    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
                    if r.returncode:
                        errs.append(r.stderr.strip() or "failed: " + " ".join(cmd[2:]))
                r = subprocess.run(["sudo", "-n", "tee", GOVERNOR], input="powersave" if want == "sleeping" else "ondemand",
                                   capture_output=True, text=True, timeout=10)
                if r.returncode:
                    errs.append(r.stderr.strip() or "could not set CPU speed")
            self.state, self.error, self.since = want, "; ".join(errs) or None, time.time()

    def loop(self):
        while True:
            try:
                self.tick()
            except Exception as e:  # keep the loop alive; the error shows on the dashboard
                self.error = str(e)
            self.kick.wait(30)
            self.kick.clear()

    def status(self):
        return {**self.cfg, "state": self.state, "error": self.error, "since": self.since}

# ---------------------------------------------------------------- http


MONITOR_METRICS = {
    "cpu": '100 * (1 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m])))',
    "temp": 'max(node_thermal_zone_temp{type="cpu-thermal"})',
    "memory": "100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)",
    "disk": 'node_filesystem_avail_bytes{mountpoint="/mnt/hdd"}',
    "system": 'node_filesystem_avail_bytes{mountpoint="/"}',
    "docker": 'node_filesystem_avail_bytes{mountpoint="/mnt/docker-data"}',
    "read": 'sum(rate(node_disk_read_bytes_total{device="sda"}[5m]))',
    "write": 'sum(rate(node_disk_written_bytes_total{device="sda"}[5m]))',
    "receive": 'sum(rate(node_network_receive_bytes_total{device=~"eth0|wlan0"}[5m]))',
    "send": 'sum(rate(node_network_transmit_bytes_total{device=~"eth0|wlan0"}[5m]))',
    "drive_temp": "homelab_disk_smart_temperature_celsius",
    "smart": "homelab_disk_smart_healthy",
    "exporter": 'up{job="raspberry-pi"}',
    "backup": "homelab_backup_last_success_unixtime",
}
MONITOR_RANGES = {"6h": (21600, 120), "24h": (86400, 300), "7d": (604800, 1800)}
HISTORY_METRICS = set(MONITOR_METRICS) - {"smart", "exporter", "backup"}


def monitor_query(expression, period=None):
    params = {"query": expression}
    endpoint = "query"
    if period:
        duration, step = period
        now = int(time.time())
        params.update(start=now - duration, end=now, step=step)
        endpoint = "query_range"
    with urllib.request.urlopen(
        f"http://127.0.0.1:9090/api/v1/{endpoint}?{urlencode(params)}", timeout=2
    ) as response:
        data = json.load(response)
    if data["status"] != "success":
        raise ValueError("Prometheus query failed")
    rows = data["data"]["result"]
    return rows[0].get("values" if period else "value", []) if rows else []


def monitor_number(value):
    number = float(value)
    return number if math.isfinite(number) else None


def service_http_ok(url):
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            return response.status == 200
    except (OSError, ValueError):
        return False


def monitoring_snapshot(tailnet_ip):
    values = {}
    prometheus = service_http_ok("http://127.0.0.1:9090/-/ready")
    if prometheus:
        for key, expression in MONITOR_METRICS.items():
            try:
                sample = monitor_query(expression)
                values[key] = monitor_number(sample[1]) if sample else None
            except (OSError, ValueError, KeyError, IndexError):
                values[key] = None
    address = tailnet_ip if re.fullmatch(r"100(?:\.\d{1,3}){3}", tailnet_ip or "") else None
    immich = f"http://{address}:2283" if address else None
    return {
        "available": prometheus,
        "time": int(time.time()),
        "metrics": values,
        "immich_url": immich,
        "services": {
            "immich": service_http_ok(immich + "/api/server/ping") if immich else None,
            "coolify": service_http_ok("http://127.0.0.1:8000/login"),
            "prometheus": prometheus,
            "exporter": values.get("exporter") == 1 if values.get("exporter") is not None else None,
        },
    }


class App:
    def __init__(self):
        load_secret()
        self.limiter = LoginLimiter()
        self.stats = Stats()
        self.monitor = Background(lambda: monitoring_snapshot(self.stats.ts().get("ip")), 30,
                                  {"available": False, "metrics": {}, "services": {}})
        self.history = History(HISTORY_FILE)
        self.schedule = Schedule()
        threading.Thread(target=self.schedule.loop, daemon=True).start()
        if DEMO:
            self.history.points = demo_history()
        else:
            threading.Thread(target=history_loop, args=(self.history,), daemon=True).start()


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
        if DEMO and os.environ.get("DASH_DEMO_OPEN") == "1":
            return True  # demo with fake data only: lets screenshot tools skip the login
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
            self.send_header("Cache-Control", "no-store")  # phones always get the newest page after an update
            self.end_headers()
            self.wfile.write(data)
        elif path == "/api/session":
            self.send_json({"authed": self.authed(), "has_password": PASS_FILE.exists()})
        elif not path.startswith("/api/"):
            self.send_error(404)
        elif not self.authed():
            self.send_json({"error": "login"}, 401)
        elif path == "/api/stats":
            self.send_json(self.app.stats.snapshot())
        elif path == "/api/history":
            self.send_json(self.app.history.get())
        elif path == "/api/monitoring":
            self.send_json(self.app.monitor())
        elif path == "/api/monitoring/history":
            q = parse_qs(urlparse(self.path).query)
            metric = q.get("metric", ["cpu"])[0]
            period = MONITOR_RANGES.get(q.get("range", ["24h"])[0])
            if metric not in HISTORY_METRICS or period is None:
                return self.send_json({"error": "Unknown metric or range"}, 400)
            try:
                points = [[t, monitor_number(v)] for t, v in monitor_query(MONITOR_METRICS[metric], period)]
            except (OSError, ValueError, KeyError):
                return self.send_json({"error": "History unavailable"}, 503)
            self.send_json({"points": points, "duration": period[0], "step": period[1]})
        elif path == "/api/schedule":
            self.send_json(self.app.schedule.status())
        elif path == "/api/updates":
            u = self.app.stats.updates
            self.send_json({**u.status(), "log": list(u.log)[-60:]})
        elif path in ("/api/files", "/api/download"):
            q = parse_qs(urlparse(self.path).query)
            rel = q.get("path", [""])[0]
            if not DEMO and not os.path.ismount(DISK):
                return self.send_json({"error": "Hard disk is not mounted"}, 503)
            try:
                if path == "/api/files":
                    return self.send_json(list_dir(rel))
                f = safe_path(rel)
                if not f.is_file():
                    return self.send_json({"error": "not a file"}, 404)
                self.send_file(f, q.get("inline", ["0"])[0] == "1")
            except (ValueError, OSError) as e:
                self.send_json({"error": str(e)}, 400)
        else:
            self.send_error(404)

    def send_file(self, f, inline):
        size = f.stat().st_size
        rng = parse_range(self.headers.get("Range"), size)
        if rng == "bad":
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.end_headers()
            return
        start, end = rng or (0, size - 1)
        ctype = mimetypes.guess_type(f.name)[0] or ""
        if ctype not in INLINE_OK:  # html/svg/js from the disk must never run on the dashboard's origin
            inline, ctype = False, "application/octet-stream"
        self.send_response(206 if rng else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "sandbox; default-src 'none'; img-src 'self'; media-src 'self'")
        self.send_header("Content-Length", str(max(0, end - start + 1)))
        self.send_header("Accept-Ranges", "bytes")  # lets iPhone Safari play and seek videos
        if rng:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Disposition", f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(f.name)}")
        self.end_headers()
        left = end - start + 1
        try:
            with open(f, "rb") as fh:
                fh.seek(start)
                while left > 0:
                    buf = fh.read(min(CHUNK, left))
                    if not buf:
                        break
                    self.wfile.write(buf)
                    left -= len(buf)
        except (BrokenPipeError, ConnectionResetError):
            pass  # viewer closed or skipped ahead in the video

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
        if path == "/api/fs":
            b = self.read_json() or {}
            try:
                return self.send_json({"ok": True, "path": fs_op(b.get("op"), b.get("path", ""), str(b.get("name", "")))})
            except (ValueError, OSError) as e:
                return self.send_json({"error": str(e)}, 400)
        if path == "/api/schedule":
            b = self.read_json() or {}
            try:
                self.app.schedule.set(b.get("enabled"), str(b.get("off", "")), str(b.get("on", "")))
            except (ValueError, OSError) as e:
                return self.send_json({"error": str(e)}, 400)
            return self.send_json({"ok": True, **self.app.schedule.status()})
        if path == "/api/update":
            started = self.app.stats.updates.start()
            return self.send_json({"ok": started, "error": None if started else "An update is already running"})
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
        if name in ("adblock_on", "adblock_off", "adblock_pause"):
            return self.adblock(name)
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

    def adblock(self, name):
        on, timer = name == "adblock_on", (300 if name == "adblock_pause" else None)
        try:
            if DEMO:
                DEMO_ADS.update(enabled=on, timer=timer)
            else:
                self.app.stats.pihole.set_blocking(on, timer)
        except (OSError, ValueError, PermissionError) as e:
            return self.send_json({"error": str(getattr(e, "reason", e))}, 502)
        self.app.stats.ads.refresh()
        self.send_json({"ok": True, "enabled": on, "timer": timer})

    def upload(self):
        q = parse_qs(urlparse(self.path).query, keep_blank_values=True)  # dir="" means the disk root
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
        try:  # "dir" = upload into a folder chosen in the file browser
            folder = safe_path(q["dir"][0]) if "dir" in q else None
        except ValueError as e:
            self.drain(size)
            return self.send_json({"error": str(e)}, 400)
        dest, exists = target_path(name, mtime, size, folder=folder)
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
    if "--link-pihole" in sys.argv:  # password arrives on stdin, never on the command line
        write_private(PIHOLE_KEY, sys.stdin.read().strip())
        return print("Ad blocker linked to the dashboard.")
    Handler.app = App()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    srv.daemon_threads = True
    print(f"Pi Dashboard on http://0.0.0.0:{PORT}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
