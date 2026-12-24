# Changelog

## 1.3.1 (2026-12-24)

- Security: the dashboard no longer lists or serves Docker's disk image, and the homelab guide hides it from Samba

## 1.3.0 (2026-12-24)

- Dashboard: Metrics tab with live readings, service status and 6-hour to 7-day graphs
- Dashboard: sleep timer that stops Docker and the file share and slows the CPU at set hours
- New `homelab/` folder: setup files for Immich, Prometheus, Grafana, Node Exporter and the disk health timer
- Script to move Docker's data from the SD card to the hard disk

## 1.2.1 (2026-12-24)

- New 3D-printed wall enclosure: sliding lid, vents over the fans, strapped-in disk. Photos added to the README

## 1.2.0 (2026-12-12)

- New [homelab report](docs/HOMELAB-REPORT-2026-12.md) for the 11–12 December setup session
- Immich added for iPhone photo and video backup, with its library on `/mnt/hdd/Immich`
- Prometheus, Node Exporter and Grafana added; the dashboard gets a Metrics tab with live readings and history
- Scheduled SMART check for drive health and temperature
- Coolify confirmed running for future website deployments (publishing on hold)

## 1.1.0 (2026-11-30)

- Project renamed to **Pi Home Server**: the server build comes first, the dashboard second
- New step-by-step setup guide in `docs/SETUP.md`, including the problems hit during the real build
- Dashboard code moved to `dashboard/` with its own README

## 1.0.0 (2026-11-29)

First public release.

- Live health: temperature gauge, CPU, memory, SD card, network speed, power and throttle warnings
- Hard disk free space, SMART health and a 24-hour history graph
- Network tab with copy-ready addresses for Windows Explorer, iPhone Files and the dashboard
- Pi-hole ad blocker: stats, top blocked domains, ON/OFF switch and 5-minute pause
- Connected devices: Samba sessions, ad blocker clients, Tailscale devices online
- iPhone photo and video backup sorted by year and month, with duplicate skipping
- File browser: stream, download, upload, new folder, rename, delete to trash
- System: file-server switch, service restarts, software updates with a live log, hold-to-confirm restart and shutdown
- Password login, least-privilege sudoers rules, one-command installer
