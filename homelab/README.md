# Homelab add-ons

Optional apps that run in Docker next to the main server: phone photo backup and monitoring.
Do the [main setup guide](../docs/SETUP.md) first (disk at `/mnt/hdd`, Tailscale, dashboard).

| Folder / file | What it sets up | Open it at |
|---|---|---|
| `immich/` | [Immich](https://immich.app) v3.4.2: automatic iPhone photo and video backup | `http://<tailscale-ip>:2283` |
| `monitoring/` | Prometheus, Node Exporter and Grafana, plus a disk health check every 5 minutes | `http://<tailscale-ip>:3000` (Grafana) |
| `move-docker-to-hdd.sh` | Moves Docker's data from the SD card to the hard disk | – |

Immich and Grafana listen only on the Tailscale address. Prometheus and Node Exporter listen only on the Pi itself.
The dashboard's **Metrics** tab reads Prometheus once it is running.

## 1. Docker, with its data on the hard disk

Install [Docker Engine](https://docs.docker.com/engine/install/debian/) or [Coolify](https://coolify.io), which brings Docker with it.

The data disk is NTFS, and neither Docker's storage nor Immich's database can live on NTFS. The script makes a 150 GB ext4 image file on the disk, mounts it at `/mnt/docker-data`, and moves Docker, containerd and Coolify there. Needs 150 GB free. The old copies stay on the SD card as `*.old-sd` until you delete them. **Read the script first:** it stops Docker and edits `/etc/fstab`; the rollback steps are at the top.

**Hide the image from the file share first.** It holds databases and passwords, and it sits on the disk that Samba shares. Add this line under `[hdd]` in `/etc/samba/smb.conf`, then run `sudo systemctl restart smbd`:

```ini
veto files = /docker-data.img/
```

The dashboard (1.3.1 and later) refuses to list, download, rename or delete it. NTFS may not enforce file permissions, so other users on the Pi itself may still be able to read it. A separate ext4 partition avoids that.

```bash
sudo bash move-docker-to-hdd.sh
```

## 2. Copy the files

```bash
sudo mkdir -p /opt/pi-homelab
sudo cp -r immich monitoring /opt/pi-homelab/
sudo chown -R "$USER:$USER" /opt/pi-homelab/immich /opt/pi-homelab/monitoring
sudo mkdir -p /mnt/docker-data/homelab
```

## 3. Immich

```bash
sudo -v && sh /opt/pi-homelab/immich/bootstrap.sh
```

This downloads Immich's official compose file, creates a random database password in `.env`, and starts it. Photos go to `/mnt/hdd/Immich`. Open the address above, create your account, then sign in from the Immich app on the phone (Tailscale on) and turn on backup.

## 4. Monitoring

```bash
sudo -v && sh /opt/pi-homelab/monitoring/monitoring-bootstrap.sh
```

Log in to Grafana as `admin`; the generated password is in `/opt/pi-homelab/monitoring/secrets/grafana-admin-password`.

Disk health timer (find the disk's UUID with `lsblk -f`):

```bash
cd /opt/pi-homelab/monitoring
sed -i "s/^User=.*/User=$USER/; s/<disk-uuid>/YOUR-DISK-UUID/" pi-homelab-smart.service
sudo cp pi-homelab-smart.service pi-homelab-smart.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now pi-homelab-smart.timer
```

Check it all: `python3 /opt/pi-homelab/monitoring/verify_monitoring.py`

## Never commit

`.env` and `monitoring/secrets/` hold passwords. They are created on the Pi and are in `.gitignore`.
