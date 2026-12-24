#!/usr/bin/env bash
# Install Pi Dashboard as a service on Raspberry Pi OS.
# Run as your normal user (not root):  bash install.sh
set -euo pipefail

if [ "$(id -u)" -eq 0 ]; then
  echo "Run as your normal user, not root: bash install.sh" >&2
  exit 1
fi

APP_USER="$(id -un)"
DEST=/opt/pi-dashboard
SRC="$(cd "$(dirname "$0")" && pwd)"
PORT="${DASH_PORT:-8080}"

echo "==> Copying files to $DEST"
sudo mkdir -p "$DEST/web"
sudo cp "$SRC/server.py" "$DEST/"
sudo cp "$SRC"/web/* "$DEST/web/"
sudo chown -R "$APP_USER:$APP_USER" "$DEST"

echo "==> Installing the disk health tool"
sudo apt-get install -y smartmontools >/dev/null

echo "==> Keeping your config files when the dashboard installs updates (no questions asked)"
echo 'Dpkg::Options { "--force-confdef"; "--force-confold"; };' | sudo tee /etc/apt/apt.conf.d/90pi-dashboard >/dev/null

echo "==> Allowing the dashboard to run only these commands as root"
SUDOERS=/etc/sudoers.d/pi-dashboard
TMP="$(mktemp)"
cat > "$TMP" <<EOF
Cmnd_Alias PIDASH_POWER = /usr/bin/systemctl start smbd, /usr/bin/systemctl stop smbd, /usr/bin/systemctl reboot, /usr/bin/systemctl poweroff
Cmnd_Alias PIDASH_SVC = /usr/bin/systemctl restart smbd, /usr/bin/systemctl restart tailscaled, /usr/bin/systemctl restart ssh, /usr/bin/systemctl restart pi-dashboard
Cmnd_Alias PIDASH_DISK = /usr/sbin/smartctl -j -H -A -d sat /dev/sd[a-z], /usr/sbin/smartctl -j -H -A /dev/sd[a-z]
Cmnd_Alias PIDASH_APT = /usr/bin/apt-get update, /usr/bin/apt-get -y upgrade
Cmnd_Alias PIDASH_SMB = /usr/bin/smbstatus --json
Cmnd_Alias PIDASH_SLEEP = /usr/bin/systemctl stop docker.socket docker containerd, /usr/bin/systemctl start containerd docker, /usr/bin/tee /sys/devices/system/cpu/cpufreq/policy0/scaling_governor
$APP_USER ALL=(root) NOPASSWD: PIDASH_POWER, PIDASH_SVC, PIDASH_DISK, PIDASH_APT, PIDASH_SMB, PIDASH_SLEEP
EOF
sudo visudo -cf "$TMP" >/dev/null   # refuse a broken sudoers file
sudo install -m 0440 -o root -g root "$TMP" "$SUDOERS"
rm -f "$TMP"

echo "==> Creating the service"
sudo tee /etc/systemd/system/pi-dashboard.service >/dev/null <<EOF
[Unit]
Description=Pi Dashboard
After=network-online.target
Wants=network-online.target

[Service]
User=$APP_USER
WorkingDirectory=$DEST
Environment=DASH_PORT=$PORT
ExecStart=/usr/bin/python3 $DEST/server.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

if [ ! -f "$DEST/password.hash" ]; then
  echo "==> Choose a password for the dashboard"
  (cd "$DEST" && python3 server.py --set-password)
fi

if ! command -v pihole >/dev/null 2>&1; then
  read -rp "Install the Pi-hole ad blocker too? [y/N] " ADS
  if [ "${ADS,,}" = "y" ]; then
    echo "==> Installing Pi-hole. On each blue screen press Enter to keep the default."
    # Download fully over HTTPS first, so a dropped connection cannot run half a script.
    PH="$(mktemp)"
    curl -fsSL https://install.pi-hole.net -o "$PH"
    sudo bash "$PH"
    rm -f "$PH"
  fi
fi
if command -v pihole >/dev/null 2>&1 && [ ! -f "$DEST/pihole.key" ]; then
  echo "==> Choose a password for the ad blocker's own web page (Pi-hole)"
  read -rsp "Ad blocker password: " PHPW; echo
  # printf is a shell builtin and pihole reads its prompt from stdin: the password never shows in `ps`
  printf '%s\n%s\n' "$PHPW" "$PHPW" | sudo pihole setpassword >/dev/null
  printf '%s' "$PHPW" | (cd "$DEST" && python3 server.py --link-pihole)  # via stdin, not argv
  unset PHPW
fi

sudo systemctl daemon-reload
sudo systemctl enable --now pi-dashboard
sudo systemctl restart pi-dashboard

echo
echo "Done. Open the dashboard:"
for ip in $(hostname -I); do
  case "$ip" in *:*) ;; *) echo "  http://$ip:$PORT" ;; esac
done
