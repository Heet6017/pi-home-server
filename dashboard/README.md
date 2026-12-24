<div align="center">

<img src="web/apple-touch-icon.png" width="96" alt="Dashboard icon">

# Pi Server Dashboard

**The monitoring and control panel for the [Pi Home Server](../README.md).**
One Python file, zero dependencies, works on phone, tablet and PC.

<img src="../docs/images/screenshot-overview.png" alt="Dashboard overview" width="100%">

</div>

## Features

| | |
|---|---|
| 🩺 **Live health** | Temperature gauge, CPU, memory, SD card, live network speed, under-voltage/throttling warnings |
| 💽 **Hard disk** | Free space ring, SMART health (verdict, bad sectors, power-on time, disk temperature) |
| 📈 **24-hour history** | Temperature, CPU and disk-use graphs, one point a minute, kept across restarts |
| 🌐 **Every way in** | Ethernet, Wi-Fi and Tailscale addresses with **one-tap copy** for Windows Explorer and iPhone Files |
| 🛡️ **Ad blocker** | Pi-hole stats (ads blocked, % of requests, devices protected, top blocked), ON/OFF switch, 5-minute pause |
| 👥 **Connected devices** | Who has the disk open (Samba), ad-blocker clients, Tailscale devices online |
| 📱 **iPhone backup** | Photos and videos from Safari into `iPhone Backup/<year>/<month>/`, duplicates skipped |
| 🗂️ **File browser** | Browse, stream video with seeking, download, upload, new folder, rename, delete to a safe trash folder |
| 📉 **Metrics** | CPU, memory, storage, disk health, network and service status, with 6-hour to 7-day graphs. Needs the [monitoring add-on](../homelab/README.md) |
| 🌙 **Sleep timer** | At a set time, Docker and the file share stop and the CPU slows down; ad blocking and the dashboard keep running |
| ⚡ **System** | File-server ON/OFF, restart Samba/Tailscale/SSH/dashboard, software updates with a live log, hold-to-confirm restart and shutdown |

<div align="center">
<img src="../docs/images/screenshot-mobile.png" alt="Phone view" width="100%">
</div>

<table>
<tr>
<td width="50%"><img src="../docs/images/screenshot-network.png" alt="Network tab"><br><sub><b>Network</b>: addresses, ad blocker, devices</sub></td>
<td width="50%"><img src="../docs/images/screenshot-power.png" alt="System tab"><br><sub><b>System</b>: switch, services, updates, power</sub></td>
</tr>
<tr><td colspan="2"><img src="../docs/images/screenshot-files.png" alt="File browser"><br><sub><b>Files</b>: the hard disk from any device</sub></td></tr>
</table>

> Screenshots come from demo mode; the numbers and addresses are fake.

## Install

Needs the disk mounted at `/mnt/hdd` and shared by Samba as `hdd` (see the [setup guide](../docs/SETUP.md)).

```bash
cd pi-home-server/dashboard
bash install.sh
```

The installer copies the app to `/opt/pi-dashboard`, installs `smartmontools`, optionally installs **Pi-hole**, asks for passwords and starts a systemd service on port **8080**. Update later with `git pull && bash install.sh`. Your passwords and history are kept.

## Configuration

`Environment=` lines in `/etc/systemd/system/pi-dashboard.service`:

| Variable | Default | Meaning |
|---|---|---|
| `DASH_PORT` | `8080` | Port to listen on |
| `DASH_DISK` | `/mnt/hdd` | Mount point of the data disk |
| `DASH_BACKUP_DIR` | `$DASH_DISK/iPhone Backup` | Where phone uploads go |
| `DASH_PIHOLE_API` | `http://127.0.0.1/api` | Pi-hole v6 API address |
| `DASH_DEMO` | unset | `1` = fake data, no system commands |

Change the password: `cd /opt/pi-dashboard && python3 server.py --set-password`.

## Security

- **Login:** PBKDF2-SHA256 password hash; signed `HttpOnly`, `SameSite=Strict` cookie (30 days). Changing the password logs out every device. 5 wrong tries lock that IP for a minute.
- **Least privilege:** runs as your user. `/etc/sudoers.d/pi-dashboard` allows only exact commands: start/stop/restart of named services, reboot, poweroff, start/stop of Docker and the CPU speed setting (sleep timer), read-only `smartctl`, `apt-get update` and `-y upgrade`, `smbstatus --json`.
- **Files:** every path is confined to the disk. Uploads land as `.part` and are renamed only when complete. Deletes go to `.dashboard-trash`. Only images, video, audio, PDF and text open inline; everything else downloads with `nosniff` and a sandbox CSP.
- **Requests:** state-changing calls need a custom header that cross-site pages can't send.
- **Transport:** plain HTTP. Over Tailscale it is encrypted; on home Wi-Fi it is not. **Never** forward port 8080 to the internet.

## How it works

- **`server.py`**: standard-library HTTP server. It reads `/proc`, `/sys`, `ip -j`, `tailscale status --json`, Pi-hole's REST API, `smartctl` and `smbstatus`. Slow readers run on background threads, so pages never wait.
- **`web/index.html`**: the whole UI. Plain HTML, CSS and JS, no framework and no build step.
- **`install.sh`**: service, sudoers, `smartmontools`, optional Pi-hole.

## API

All endpoints except `/api/session` and `/api/login` need the session cookie; `POST` calls need `X-Pi-Dash: 1`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/session` | `{authed, has_password}` |
| `POST` | `/api/login` · `/api/logout` | `{password}` → session cookie |
| `GET` | `/api/stats` | Everything on the dashboard in one JSON object |
| `GET` | `/api/history` | 24 h of `[time, temp °C, cpu %, disk %]` |
| `GET` | `/api/files?path=` | List a folder on the disk |
| `GET` | `/api/download?path=&inline=1` | Download or stream (supports `Range`) |
| `POST` | `/api/upload?name=&mtime=&dir=` | Raw file body; no `dir` = phone backup folders |
| `POST` | `/api/fs` | `{op: mkdir\|rename\|trash, path, name}` |
| `POST` | `/api/action` | `{action}`: `share_on/off`, `restart_<service>`, `reboot`, `shutdown`, `adblock_on/off/pause` |
| `GET` | `/api/monitoring` | Latest metrics and service status from Prometheus |
| `GET` | `/api/monitoring/history?metric=&range=` | Graph points; range `6h`, `24h` or `7d` |
| `GET` `POST` | `/api/schedule` | Sleep timer: `{enabled, off, on}` |
| `POST` | `/api/update` · `GET /api/updates` | Start apt upgrade · status and log |

## Development

```bash
python server.py --set-password
DASH_DEMO=1 DASH_DISK=./demo-data python server.py     # fake data on any OS
python -m unittest discover tests
```

Add `?static=1` to the URL to freeze animations (used for screenshots).

<details>
<summary><b>Design notes: animation principles and UX laws</b></summary>

| Principle | Where |
|---|---|
| Squash & stretch | switch knobs, folder when a file lands, buttons on press |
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
| Hick's law | six sections, one main action per card |
| Miller's law | at most seven cards per view |
| Doherty threshold | switches move instantly; the server answers after |
| Postel's law | any file name is accepted and cleaned; password spaces are trimmed |
| Jakob's law | iOS-style tab bar, switches and action sheet; Windows-style share paths |
| Frequency of use | Overview first; risky power actions last and behind a hold |
| Reduced motion | all animation turns off when the device asks for it |

</details>
