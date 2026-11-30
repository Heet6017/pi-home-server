<div align="center">

<img src="web/apple-touch-icon.png" width="112" alt="Pi Server Dashboard logo">

# Pi Server Dashboard

**Turn a Raspberry Pi and an old hard disk into a home server you actually enjoy using.**

File sharing · iPhone photo backup · network-wide ad blocking · remote access · one beautiful dashboard

[![CI](https://github.com/Heet6017/pi-server-dashboard/actions/workflows/ci.yml/badge.svg)](https://github.com/Heet6017/pi-server-dashboard/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-2EE6C5.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-6E8BFF.svg)
![Dependencies: 0](https://img.shields.io/badge/dependencies-0-B57CFF.svg)
![Raspberry Pi 4/5](https://img.shields.io/badge/Raspberry%20Pi-4%20%7C%205-C51A4A.svg)

<img src="docs/images/screenshot-overview.png" alt="Dashboard overview: health orb, temperature gauge, disk space, ad blocker, disk health and 24-hour history" width="100%">

</div>

---

## Table of contents

- [Why](#why)
- [Features](#features)
- [Screenshots](#screenshots)
- [The build](#the-build)
- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Using it](#using-it)
- [Configuration](#configuration)
- [Security](#security)
- [API](#api)
- [Development](#development)
- [Troubleshooting](#troubleshooting)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License](#license)

## Why

A Raspberry Pi with a USB hard disk makes a great home server, but running one usually means SSH, a Pi-hole page, a Tailscale page and a pile of commands. **Pi Server Dashboard puts all of it in one place** that works on a phone, a tablet or a PC, at home or anywhere through Tailscale.

It is **one Python file with zero dependencies** and a single HTML page. Nothing to build and no Docker. It idles at a few MB of RAM.

## Features

| | |
|---|---|
| 🩺 **Live health** | Temperature gauge, CPU, memory, SD card, live network speed and under-voltage/throttling warnings |
| 💽 **Hard disk** | Free space ring, SMART health (verdict, bad sectors, power-on time, disk temperature) |
| 📈 **24-hour history** | Temperature, CPU and disk-use graphs, one point a minute, kept across restarts |
| 🌐 **Every way in** | Ethernet, Wi-Fi and Tailscale addresses with **one-tap copy** of the exact path for Windows Explorer and iPhone Files |
| 🛡️ **Ad blocker** | Optional [Pi-hole](https://pi-hole.net) install. Shows ads blocked today, % of requests, devices protected and top blocked domains, with an ON/OFF switch and a 5-minute pause |
| 👥 **Connected devices** | Who has the disk open right now (Samba), devices using the ad blocker, Tailscale devices online |
| 📱 **iPhone backup** | Pick photos and videos in Safari. They land in `iPhone Backup/<year>/<month>/`, and duplicates are skipped |
| 🗂️ **File browser** | Browse, stream video with seeking, download, upload anywhere, new folder, rename, delete to a safe trash folder |
| ⚡ **System** | File-server ON/OFF, restart Samba, Tailscale, SSH or the dashboard, run software updates with a live log, hold-to-confirm restart and shutdown |
| ✨ **Feels good** | Built on animation principles and UX laws (Fitts, Hick, Miller, Doherty, Jakob). Respects *reduced motion* |

## Screenshots

<div align="center">
<img src="docs/images/screenshot-mobile.png" alt="Phone view: overview, network addresses and system controls" width="100%">
<br><sub>Phone: overview · ways to reach your server · system controls</sub>
</div>

<table>
<tr>
<td width="50%"><img src="docs/images/screenshot-network.png" alt="Network tab with copy-paste addresses, ad blocker and connected devices"><br><sub><b>Network</b>: addresses, ad blocker, connected devices</sub></td>
<td width="50%"><img src="docs/images/screenshot-power.png" alt="System tab with file server switch, services and updates"><br><sub><b>System</b>: file-server switch, services, updates, power</sub></td>
</tr>
<tr>
<td colspan="2"><img src="docs/images/screenshot-files.png" alt="File browser"><br><sub><b>Files</b>: browse the hard disk from any device</sub></td>
</tr>
</table>

> Screenshots come from the built-in demo mode, so all numbers and addresses are fake.

## The build

A real, running setup: a **Raspberry Pi 4 Model B** and a **1 TB 2.5" USB disk** in a ventilated box on the wall, wired to the home router.

<table>
<tr>
<td width="50%"><img src="docs/images/hardware-pi4-and-disk.jpg" alt="Raspberry Pi 4 in its case next to a red 1 TB USB hard disk"><br><sub>Raspberry Pi 4 Model B and the 1 TB disk</sub></td>
<td width="50%"><img src="docs/images/install-wall.webp" alt="Server box mounted on the wall next to the router"><br><sub>Mounted on the wall, Ethernet to the router</sub></td>
</tr>
<tr>
<td><img src="docs/images/enclosure-top.webp" alt="Ventilated plastic enclosure seen from the front"><br><sub>Ventilated enclosure: holes on every side</sub></td>
<td><img src="docs/images/enclosure-side.webp" alt="Enclosure side view showing the stacked disk and Pi"><br><sub>Disk at the bottom, Pi on top, cables through the side</sub></td>
</tr>
<tr>
<td colspan="2" align="center"><img src="docs/images/enclosure-inside.webp" alt="Disk taped inside the enclosure, official power supply box beside it" width="60%"><br><sub>Disk fixed with double-sided tape; official 5V 3A USB-C supply</sub></td>
</tr>
</table>

<details>
<summary><b>Bill of materials and build tips</b></summary>

| Part | Notes |
|---|---|
| Raspberry Pi 4 Model B (2 GB+) or Pi 5 | Use the **blue USB 3** ports for the disk |
| Official USB-C power supply (5V 3A for Pi 4) | Phone chargers cause disk disconnects |
| 2.5" USB hard disk (any size) | Powered by the Pi. A 3.5" disk needs its own power adapter |
| microSD card, 16 GB+ | Holds the OS only. Your data lives on the disk |
| Ethernet cable | 3–8× faster than Pi 4 Wi-Fi for file transfers |
| A box with plenty of holes | Keep the Pi off bare metal so its solder points can't short |

- Check heat after a big copy: the dashboard warns at 70 °C and the Pi slows itself at 80 °C.
- `throttled` warnings on the Overview mean the power supply is too weak.
- Shut down from the **System** tab before unplugging, so nothing is mid-write.

</details>

## How it works

```mermaid
flowchart LR
  subgraph Devices
    P[📱 iPhone] ; L[💻 Laptop] ; T[📺 TV]
  end
  subgraph Pi[Raspberry Pi]
    D[Pi Server Dashboard<br/>server.py :8080]
    S[Samba<br/>\\pi\hdd]
    H[Pi-hole<br/>DNS :53]
    TS[Tailscale]
    HDD[(1 TB disk<br/>/mnt/hdd)]
  end
  P & L -- browser --> D
  P & L -- files --> S
  T & P & L -- DNS --> H
  D -- reads --> HDD
  S --- HDD
  D -- REST API --> H
  D -- systemctl / smartctl via sudoers --> Pi
  TS -. remote access .- P & L
```

- **`server.py`**: Python standard library HTTP server. It reads `/proc`, `/sys`, `ip`, `tailscale status --json`, Pi-hole's local REST API and `smartctl`. It runs as your normal user. A sudoers file lets it run **only** a short list of exact root commands.
- **`web/index.html`**: the whole UI. Plain HTML, CSS and JS, no framework and no build step.
- **`install.sh`**: copies the app to `/opt/pi-dashboard`, sets up the systemd service, the sudoers rules, `smartmontools` and (optionally) Pi-hole.

## Quick start

**You need:** Raspberry Pi OS (Bookworm or Trixie, 64-bit) with SSH, the USB disk mounted at `/mnt/hdd`, and Samba sharing it as `hdd`. Optional: [Tailscale](https://tailscale.com).

```bash
git clone https://github.com/Heet6017/pi-server-dashboard.git
cd pi-server-dashboard
bash install.sh
```

The installer asks for:
1. a **dashboard password**
2. whether to install the **Pi-hole ad blocker** (`y`/`N`); on Pi-hole's blue screens, pressing Enter keeps the defaults
3. an **ad blocker password**, used for Pi-hole's own page and to link it to the dashboard

Then open **`http://<pi-ip>:8080`**. On iPhone, tap **Share → Add to Home Screen** to get an app icon.

To update later, `git pull && bash install.sh`. Your passwords and history are kept.

<details>
<summary><b>Never set up the disk or Samba? Start here</b></summary>

```bash
# find the disk (look for ~931G)
lsblk -f
# mount it at boot (NTFS shown; use ext4 for a Linux-formatted disk)
sudo mkdir -p /mnt/hdd
echo 'UUID=<your-uuid>  /mnt/hdd  ntfs3  defaults,nofail,uid=1000,gid=1000,umask=022  0  0' | sudo tee -a /etc/fstab
sudo systemctl daemon-reload && sudo mount -a
# share it
sudo apt install -y samba
printf '\n[hdd]\n   path = /mnt/hdd\n   writeable = yes\n   valid users = %s\n' "$USER" | sudo tee -a /etc/samba/smb.conf
sudo smbpasswd -a "$USER" && sudo systemctl restart smbd
```
</details>

## Using it

### Open your files
The **Network** tab shows the exact address for each case, with a copy button:

| Where | Address |
|---|---|
| At home, Windows File Explorer | `\\<pi-lan-ip>\hdd` |
| Anywhere, Windows (Tailscale on) | `\\<pi-tailscale-ip>\hdd` |
| iPhone Files → ⋯ → Connect to Server | `smb://<pi-tailscale-ip>` |

### Block ads on every device
Pi-hole only sees devices that use it for DNS:
- **Whole home:** set your router's DHCP **DNS server** to the Pi's LAN IP.
- **One device (e.g. a TV):** set its DNS to the Pi's LAN IP in the network settings. Change **both** DNS 1 and DNS 2.
- **Anywhere:** in the Tailscale admin console, open **DNS**, add the Pi's Tailscale IP as a nameserver, and turn on **Override DNS servers**.

> DNS ad blocking stops app, website and smart-TV ads and trackers. It **cannot** remove YouTube or streaming-service video ads, because those come from the same servers as the video.

## Configuration

Set these as `Environment=` lines in `/etc/systemd/system/pi-dashboard.service`:

| Variable | Default | Meaning |
|---|---|---|
| `DASH_PORT` | `8080` | Port to listen on |
| `DASH_DISK` | `/mnt/hdd` | Mount point of the data disk |
| `DASH_BACKUP_DIR` | `$DASH_DISK/iPhone Backup` | Where phone uploads go |
| `DASH_PIHOLE_API` | `http://127.0.0.1/api` | Pi-hole v6 API address |
| `DASH_DEMO` | unset | `1` = fake data, no system commands |

Change the dashboard password:
```bash
cd /opt/pi-dashboard && python3 server.py --set-password
```

## Security

- **Login:** PBKDF2-SHA256 password hash; signed, `HttpOnly`, `SameSite=Strict` session cookie (30 days). Changing the password logs out every device at once. Five wrong tries lock that IP out for a minute.
- **Least privilege:** runs as your user. `/etc/sudoers.d/pi-dashboard` allows only exact commands: start/stop/restart of named services, reboot, poweroff, `smartctl` read-only health, `apt-get update` and `-y upgrade`, `smbstatus --json`.
- **Files:** every path is resolved and confined to the disk. Uploads are written to `.part` files and renamed only when complete. Deletes go to `.dashboard-trash`. Only images, video, audio, PDF and text open in the browser; everything else downloads, with `nosniff` and a sandbox CSP.
- **Requests:** state-changing calls need a custom header, which cross-site pages cannot send without a preflight the server never answers.
- **Transport:** plain HTTP. Traffic over **Tailscale is encrypted**; on home Wi-Fi it is not. **Never** forward port 8080 to the internet. Use Tailscale instead.

Found a vulnerability? See [SECURITY.md](SECURITY.md).

## API

All endpoints except `/api/session` and `/api/login` need the session cookie. `POST` calls need the header `X-Pi-Dash: 1`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/session` | `{authed, has_password}` |
| `POST` | `/api/login` · `/api/logout` | `{password}` → session cookie |
| `GET` | `/api/stats` | Everything on the dashboard in one JSON object |
| `GET` | `/api/history` | 24 h of `[time, temp °C, cpu %, disk %]` |
| `GET` | `/api/files?path=` | List a folder on the disk |
| `GET` | `/api/download?path=&inline=1` | Download or stream (supports `Range`) |
| `POST` | `/api/upload?name=&mtime=&dir=` | Raw file body; `dir` omitted = phone backup folders |
| `POST` | `/api/fs` | `{op: mkdir\|rename\|trash, path, name}` |
| `POST` | `/api/action` | `{action}`: `share_on/off`, `restart_<service>`, `reboot`, `shutdown`, `adblock_on/off/pause` |
| `POST` | `/api/update` · `GET /api/updates` | Start apt upgrade · status and log |

## Development

Try it on any computer (Windows, macOS or Linux) with fake data:

```bash
python server.py --set-password
DASH_DEMO=1 DASH_DISK=./demo-data python server.py     # http://localhost:8080
```

Run the tests (standard library only):

```bash
python -m unittest discover tests
```

Project layout:
```
server.py            # the whole backend
web/index.html       # the whole frontend
web/icon.svg         # app icon (also apple-touch-icon.png)
install.sh           # installer for Raspberry Pi OS
tests/               # unit tests
docs/images/         # screenshots and build photos
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| Disk disconnects or reads slowly | Use the official power supply. Some USB casings need `usb-storage.quirks=<vid>:<pid>:u` in `/boot/firmware/cmdline.txt` |
| "Hard disk is not mounted" | `sudo mount -a`, then check `/etc/fstab`. For NTFS marked dirty, eject it safely on Windows once |
| Disk health says "does not share health data" | Your USB casing blocks SMART. Everything else still works |
| Ad blocker shows 0 requests | No device uses the Pi for DNS yet; see [Block ads](#block-ads-on-every-device) |
| Ads still show on a TV | Set DNS 2 to the Pi too, and turn off IPv6 on the router or TV if it has the option |
| Can't reach the dashboard away from home | Turn Tailscale on, and use the Tailscale IP |
| Locked out | `cd /opt/pi-dashboard && python3 server.py --set-password` |

## Roadmap

- [ ] Phone notifications (Telegram) when hot, disk almost full, or disk lost
- [ ] Thumbnails in the file browser
- [ ] Automatic scheduled backups of a laptop folder
- [ ] Jellyfin and Immich status cards
- [ ] HTTPS with Tailscale certificates

Ideas welcome: [open an issue](https://github.com/Heet6017/pi-server-dashboard/issues/new/choose).

## Contributing

Pull requests are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) first. The short version: keep it dependency-free, add a test for new logic, and check the UI on a phone-sized screen.

<details>
<summary><b>Design notes: animation principles and UX laws</b></summary>

| Principle | Where |
|---|---|
| Squash & stretch | power and ad-blocker switch knobs, folder when a file lands, buttons on press |
| Anticipation | knobs pull back before switching; restart/shutdown fill a ring while you hold |
| Staging | the screen dims and blurs so only the power moment is in focus |
| Pose to pose | cards enter in keyframed poses, staggered |
| Follow-through | temperature needle and tab pill overshoot, then settle |
| Slow in / slow out | ease-in-out on rings, bars and the background |
| Arcs | saved photos fly into the folder on a curve; ignite particles spiral out |
| Secondary action | fan icon spins faster as the Pi heats up; status dots pulse |
| Snappy timing | 140 ms feedback on every press |
| Exaggerated feedback | wrong password shakes; confetti when a backup finishes; numbers pop when they change |
| Solid drawing | shaded 3D status orb with a cast shadow |
| Fitts's law / big hit areas | bottom tab bar in thumb reach, 52 px+ targets, invisible padding on main controls |
| Hick's law | five sections, one main action per card |
| Miller's law | stats grouped into at most seven cards per view |
| Doherty threshold | switches move instantly; the server answers after |
| Postel's law | any file name is accepted and cleaned; password spaces are trimmed |
| Jakob's law | iOS-style tab bar, switches and action sheet; Windows-style share paths |
| Frequency of use | Overview first; risky power actions last and behind a hold |
| Reduced motion | all animation turns off when the device asks for it |

</details>

## License

[MIT](LICENSE). Use it, change it, share it.

<div align="center"><sub>Built with a Raspberry Pi, a spare hard disk and a lot of curiosity.</sub></div>
