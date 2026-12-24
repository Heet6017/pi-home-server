#!/bin/sh
set -eu
cd /opt/pi-homelab/immich
umask 077
mountpoint -q /mnt/hdd
mountpoint -q /mnt/docker-data
tailnet_ipv4="$(tailscale ip -4)"
test -n "$tailnet_ipv4"
if [ ! -f .env ]; then
    db_password="$(openssl rand -hex 32)"
    cat > .env <<EOF
IMMICH_VERSION=v3.4.2
UPLOAD_LOCATION=/mnt/hdd/Immich
DB_DATA_LOCATION=/mnt/docker-data/homelab/immich-postgres
DB_USERNAME=postgres
DB_DATABASE_NAME=immich
DB_PASSWORD=$db_password
TAILSCALE_IP=$tailnet_ipv4
TZ=Asia/Kolkata
EOF
fi
if [ ! -f compose.yml ]; then
    curl -fsSL https://github.com/immich-app/immich/releases/download/v3.4.2/docker-compose.yml -o compose.yml
fi
sudo -n docker compose config -q
sudo -n docker compose up -d --wait --wait-timeout 240
sudo -n docker compose ps
