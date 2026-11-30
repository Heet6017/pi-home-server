<p align="center"><img src="web/apple-touch-icon.png" width="96" alt="Pi Server icon"></p>

# Pi Server Dashboard

A home-server dashboard for a Raspberry Pi with a USB hard disk shared over Samba.
One Python file, no dependencies, works on phone, tablet and desktop.

- **Overview**: health orb, temperature gauge, hard-disk space, CPU, memory, SD card, live network speed, power-supply warnings.
- **Network**: Ethernet, Wi-Fi and Tailscale addresses with one-tap copy of the share path (`\\IP\hdd`, `smb://IP`), Wi-Fi signal, your Tailscale devices.
- **Backup**: upload iPhone photos and videos from Safari to `/mnt/hdd/iPhone Backup/<year>/<month>/`. Files already saved are skipped. Partial uploads never leave half files.
- **Files**: browse the hard disk, open photos and videos (with seeking), download, upload into any folder, new folder, rename, delete. Delete moves items to a hidden `.dashboard-trash` folder on the disk.
- **Health and history**: hard-disk health (SMART: verdict, bad sectors, hours, temperature) and 24-hour graphs of temperature, CPU and disk use.
- **System**: switch the file server (Samba) ON/OFF, restart Samba, Tailscale, SSH or the dashboard, install software updates with a live log, and press-and-hold to restart or shut down the Pi.
- **Ad blocker**: optional Pi-hole install; the dashboard shows ads blocked, devices protected, top blocked domains, and has an ON/OFF switch and a 5-minute pause.
- **Connected devices**: who has the hard disk open (Samba), how many devices use the ad blocker, and Tailscale devices online.
- Password login, 30-day session, 5 wrong tries lock that device out for a minute.

## Install on the Pi

```bash
git clone https://github.com/<you>/pi-server-dashboard.git
cd pi-server-dashboard
bash install.sh
```

The script copies the app to `/opt/pi-dashboard`, installs `smartmontools`, asks for a dashboard password, and starts a systemd service on port **8080**.
It adds one sudoers file that lets the dashboard run only these exact commands as root:
start/stop `smbd`, reboot, poweroff, restart `smbd`/`tailscaled`/`ssh`/`pi-dashboard`, `smartctl -j -H -A [-d sat] /dev/sdX`, `apt-get update` and `apt-get -y upgrade`.
It also adds `/etc/apt/apt.conf.d/90pi-dashboard` so updates keep your existing config files instead of stopping to ask.

Open `http://<pi-ip>:8080` at home, or `http://<tailscale-ip>:8080` from anywhere with Tailscale on.
On iPhone: Safari → Share → **Add to Home Screen** for an app icon.

Settings (environment variables in the service): `DASH_PORT` (8080), `DASH_DISK` (`/mnt/hdd`), `DASH_BACKUP_DIR`.
Change the password: `cd /opt/pi-dashboard && python3 server.py --set-password && sudo systemctl restart pi-dashboard`.

## Try it on any computer

```bash
python server.py --set-password            # once
DASH_DEMO=1 DASH_DISK=./demo-data python server.py
```
Demo mode shows fake stats and never runs system commands.

## Tests

```bash
python -m unittest discover tests
```

## Notes

- **OFF** stops only file sharing. The Pi and the dashboard keep running. After **Shut down**, the Pi can only be started again by unplugging and replugging power.
- The dashboard uses plain HTTP. Over Tailscale the traffic is encrypted. On home Wi-Fi it is not, so only use it on a network you trust.

## Design notes

| Principle | Where |
|---|---|
| Squash & stretch | power-switch knob, folder when a file lands, buttons on press |
| Anticipation | knob pulls back before switching; restart/shutdown fill a ring while you hold |
| Staging | the screen dims and blurs so only the power moment is in focus |
| Pose to pose | cards enter in keyframed poses, staggered |
| Follow-through | temperature needle and tab pill overshoot, then settle |
| Slow in / slow out | ease-in-out on rings, bars and the background |
| Arcs | saved files fly into the folder on a curve; ignite particles spiral out |
| Secondary action | fan icon spins faster as the Pi gets hotter; status dots pulse |
| Snappy timing | 140 ms feedback on every press |
| Exaggerated feedback | wrong password shakes; confetti when a backup finishes |
| Solid drawing | shaded 3D status orb with a cast shadow |
| Fitts's law / big hit areas | bottom tab bar in thumb reach, 52 px+ targets, invisible padding on main buttons |
| Hick's law | four sections, one main action per section |
| Miller's law | stats grouped into at most seven cards |
| Doherty threshold | switches move instantly, the server answers after |
| Postel's law | any file name is accepted and cleaned; password spaces are trimmed |
| Jakob's law | iOS-style tab bar and switch, Windows-style share paths |
| Frequency of use | Overview first, risky power actions last and behind a hold |
| Reduced motion | all animation is turned off when the device asks for it |
