#!/bin/sh
set -eu
cd /opt/pi-homelab/monitoring
umask 077
mountpoint -q /mnt/docker-data
tailnet_ipv4="$(tailscale ip -4)"
test -n "$tailnet_ipv4"
if [ ! -f .env ]; then
    cat > .env <<EOF
TAILSCALE_IP=$tailnet_ipv4
GRAFANA_TAG=13.4.0
PROMETHEUS_TAG=v3.17.0
NODE_EXPORTER_TAG=v1.13.1
EOF
fi
mkdir -p secrets textfile
chmod 0755 textfile
chmod 0755 grafana grafana/dashboards
chmod 0644 grafana/datasource.yml grafana/provider.yml grafana/dashboards/raspberry-pi.json
if [ ! -f secrets/grafana-admin-password ]; then
    openssl rand -hex 24 > secrets/grafana-admin-password
    chmod 0444 secrets/grafana-admin-password
fi
sudo -n docker compose config -q
sudo -n docker compose up -d --wait --wait-timeout 180
sudo -n docker compose ps
