# Raspberry Pi homelab report

**Setup session:** 11–12 December 2026 IST
**Server:** Raspberry Pi 4 Model B, 8 GB RAM, 64-bit Debian 13, 1 TB hard drive

> **Status:** The private homelab is running. iPhone uploads are reaching the Pi, and server monitoring is available in the original dashboard. Website publishing is on hold.

## What we set up

| Area | Work completed |
|---|---|
| Server and hosting | Confirmed Docker and the existing Coolify installation are running. Coolify is available for future website deployments. |
| iPhone photos and videos | Installed [Immich](https://immich.app) with PostgreSQL, configured `/mnt/hdd/Immich` for the photo library, and fixed a maintenance-mode issue that blocked registration. Signed in on the iPhone and started the first upload. |
| Private access | Verified that Immich, Grafana and Coolify respond over Tailscale. |
| Monitoring | Installed Prometheus, Node Exporter and Grafana. Added a Metrics tab to the original Pi dashboard, with live readings and historical charts behind the existing dashboard login. |
| Disk health | Enabled a scheduled SMART check for drive health and temperature. The drive passed its SMART check, and the reported temperature matched the drive's sensor. |

## What we verified

- The first upload check found 56 photos and 3 videos on the hard drive, with zero missing originals. A sample photo and video both matched their stored checksums.
- A later check found 131 files in Immich's media folders.
- The dashboard displays CPU usage and temperature, RAM, free space, disk activity, network traffic, SMART status and live service status.

## Still open

- Confirm the full iPhone upload finished.
- Confirm Immich keeps uploading automatically while the app is in the background.
- Update, 24 December: the Immich and Prometheus/Grafana setup and the dashboard Metrics tab are now in this repository, under [homelab/](../homelab/README.md) and `dashboard/`.
- Website publishing through Coolify is on hold.
