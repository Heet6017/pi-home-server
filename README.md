<div align="center">

<img src="dashboard/web/apple-touch-icon.png" width="112" alt="Pi Home Server logo">

# Pi Home Server

**A Raspberry Pi 4 and a spare 1 TB hard disk, turned into a home server for the whole family.**

Network drive · iPhone photo backup · ad blocking for every device · secure access from anywhere · live dashboard

[![CI](https://github.com/Heet6017/pi-home-server/actions/workflows/ci.yml/badge.svg)](https://github.com/Heet6017/pi-home-server/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-2EE6C5.svg)](LICENSE)
![Raspberry Pi 4/5](https://img.shields.io/badge/Raspberry%20Pi-4%20%7C%205-C51A4A.svg)
![Samba](https://img.shields.io/badge/Samba-file%20sharing-6E8BFF.svg)
![Pi-hole](https://img.shields.io/badge/Pi--hole-ad%20blocking-B57CFF.svg)
![Tailscale](https://img.shields.io/badge/Tailscale-remote%20access-4A5268.svg)

<img src="docs/images/enclosure-printed-front.webp" alt="The finished server: a 3D-printed white and grey enclosure on the wall, labelled Home Pi-Server" width="70%">

</div>

---

## Contents

1. [What it does](#what-it-does)
2. [The hardware](#the-hardware)
3. [How it fits together](#how-it-fits-together)
4. [Setup in 9 steps](#setup-in-9-steps)
5. [Applications on the Pi](#applications-on-the-pi)
6. [Use cases](#use-cases)
7. [Monitoring dashboard](#monitoring-dashboard)
8. [Repository layout](#repository-layout)
9. [Contributing](#contributing) · [License](#license)

## What it does

| Use case | How |
|---|---|
| 💽 **One shared drive for every device** | The 1 TB disk shows up as a network drive on Windows, Mac, iPhone and Android |
| 📸 **Back up iPhone photos and videos** | From the Files app, or straight from Safari through the dashboard, sorted by year and month |
| 🌍 **Your files from anywhere** | Tailscale gives an encrypted path home, even behind Jio's CGNAT, with no port forwarding |
| 🛡️ **Fewer ads on every device** | Pi-hole blocks ad and tracker domains for the TV, phones and laptops |
| 🎬 **Watch your own videos** | Stream from the disk to a phone or laptop, with seeking |
| 📊 **See everything at a glance** | A live dashboard for temperature, disk health, network, ad stats and power controls |

All of it runs on a Pi that draws about 5 W.

## The hardware

<table>
<tr>
<td width="50%"><img src="docs/images/enclosure-printed-open.webp" alt="Inside the 3D-printed enclosure: red 1 TB disk strapped on the left, Raspberry Pi 4 with a dual-fan heatsink on the right"><br><sub>Lid off: disk held by two elastic straps, Pi 4 with a dual-fan heatsink held by a zip tie</sub></td>
<td width="50%"><img src="docs/images/enclosure-printed-side.webp" alt="The closed 3D-printed enclosure hanging on the wall, seen from an angle"><br><sub>Lid on: vents over the fans, Ethernet and USB out the top, power in from the right</sub></td>
</tr>
<tr>
<td><img src="docs/images/hardware-pi4-and-disk.jpg" alt="Raspberry Pi 4 in its case next to a red 1 TB USB hard disk"><br><sub>Raspberry Pi 4 Model B and the 1 TB 2.5" disk</sub></td>
<td><img src="docs/images/install-wall.webp" alt="The first version: a plastic box with drilled holes on the wall next to the router"><br><sub>Where it started: a plastic box with drilled holes</sub></td>
</tr>
</table>

| Part | Notes |
|---|---|
| Raspberry Pi 4 Model B (2 GB+) or Pi 5 | Disk goes in a **blue USB 3** port |
| Official USB-C power supply, 5V 3A | Weak chargers cause disk disconnects |
| 2.5" USB hard disk, 1 TB | Powered by the Pi; existing data kept (NTFS) |
| microSD card, 16 GB | OS only. Data lives on the disk |
| Ethernet cable to the router | 3–8× faster than Pi 4 Wi-Fi |
| 3D-printed enclosure with a sliding lid | Holds the disk and Pi together with airflow. A plastic box with drilled holes also works |

## How it fits together

```mermaid
flowchart LR
  subgraph Home[Your devices]
    PC[💻 Laptop]
    PH[📱 iPhone]
    TV[📺 TV]
  end
  subgraph Pi[Raspberry Pi 4]
    SMB[Samba<br/>network drive]
    PH2[Pi-hole<br/>ad blocker]
    TS[Tailscale<br/>remote access]
    DB[Dashboard<br/>:8080]
    HDD[(1 TB disk<br/>/mnt/hdd)]
  end
  PC -- files --> SMB
  PH -- files / backup --> SMB
  TV -- DNS --> PH2
  PC -- DNS --> PH2
  PH -- DNS --> PH2
  SMB --- HDD
  DB --- HDD
  DB -. watches .- SMB & PH2 & TS
  PH -. from anywhere .- TS
  PC -. from anywhere .- TS
```

## Setup in 9 steps

The full guide, with every command, a check after each step, and the problems we actually hit, is in **[docs/SETUP.md](docs/SETUP.md)**.

| # | Step | Result |
|---|---|---|
| 1 | [Flash Raspberry Pi OS](docs/SETUP.md#1-put-the-os-on-the-sd-card-on-your-pc) with SSH turned on | Pi boots on its own |
| 2 | [Connect over SSH](docs/SETUP.md#2-connect-from-your-pc-over-ssh) | You can type commands on the Pi |
| 3 | [Ethernet with a fixed IP](docs/SETUP.md#3-ethernet-with-a-fixed-address) | The address never changes |
| 4 | [Mount the hard disk](docs/SETUP.md#4-mount-the-hard-disk-keeping-your-data) without formatting | Disk at `/mnt/hdd` on every boot |
| 5 | [Share it with Samba](docs/SETUP.md#5-share-it-on-the-network-samba) | `\\<pi-ip>\hdd` works on Windows |
| 6 | [Open it on every device](docs/SETUP.md#6-open-your-files-on-every-device) | Windows, iPhone, Android, Mac |
| 7 | [Tailscale](docs/SETUP.md#7-reach-it-from-anywhere-tailscale) | Files from anywhere |
| 8 | [Dashboard + Pi-hole](docs/SETUP.md#8-install-the-dashboard-and-the-ad-blocker) | One-command install |
| 9 | [Point devices at Pi-hole](docs/SETUP.md#9-turn-on-ad-blocking-for-your-devices) | Ads blocked on TV and phones |

## Applications on the Pi

| App | What it does here | Port |
|---|---|---|
| [Samba](https://www.samba.org) | Shares `/mnt/hdd` as `hdd` to Windows, macOS, iOS and Android | 445 |
| [Tailscale](https://tailscale.com) | Private encrypted network to reach the Pi from anywhere | – |
| [Pi-hole](https://pi-hole.net) | Network-wide DNS ad and tracker blocking | 53, 80 |
| [Pi Server Dashboard](dashboard/) | Monitoring and control for all of the above | 8080 |

## Use cases

**Family network drive.** Map `\\<pi-ip>\hdd` as `Z:` on every Windows PC, and add `smb://<pi-ip>` in the iPhone Files app. Everyone drops files in one place.

**iPhone photo backup.** Open the dashboard in Safari → **Backup** → pick photos and videos. They land in `iPhone Backup/2026/11/…`, originals kept and duplicates skipped. Free up phone storage once they're safe.

**Files on the go.** With Tailscale on, the same addresses work from college, office or mobile data, using the Pi's Tailscale IP.

**Ad-free TV home screen.** Set the TV's DNS to the Pi and the launcher ads and tracking go away. (No DNS blocker can remove YouTube or OTT video ads.)

**Your own streaming shelf.** Put videos in `Movies/` and play them from the dashboard's **Files** tab, or from VLC on any device over SMB.

**Now running too:** [Immich](https://immich.app) for automatic iPhone photo and video backup, Prometheus and Grafana for monitoring (Metrics tab in the dashboard), and Coolify for future website deployments. Setup files and steps are in [homelab/](homelab/README.md); the story is in the [December 2026 homelab report](docs/HOMELAB-REPORT-2026-12.md).

**What's next on this Pi:** [Jellyfin](https://jellyfin.org) for a Netflix-style media library, [Home Assistant](https://www.home-assistant.io) for smart-home control.

## Monitoring dashboard

<img src="docs/images/screenshot-overview.png" alt="Dashboard overview" width="100%">

<img src="docs/images/screenshot-mobile.png" alt="Dashboard on a phone" width="100%">

A single-page dashboard that watches and controls the server: health and temperature, disk SMART status and a 24-hour history, every network address with copy buttons, Pi-hole stats with an ON/OFF switch, connected devices, iPhone backup, a file browser, service restarts, software updates and safe shutdown.

**→ [Dashboard features, install, API and security](dashboard/README.md)**

## Repository layout

```
docs/
  SETUP.md          step-by-step server build guide
  images/           build photos and dashboard screenshots
dashboard/
  server.py         the dashboard backend (Python standard library only)
  web/              the dashboard page and icons
  install.sh        installs the dashboard, sudoers rules and optional Pi-hole
  tests/            unit tests
homelab/
  immich/           iPhone photo backup (Docker)
  monitoring/       Prometheus, Grafana, Node Exporter and disk health check
  move-docker-to-hdd.sh
```

## Contributing

Improvements to the guide and the dashboard are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md). Found a security issue? See [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
