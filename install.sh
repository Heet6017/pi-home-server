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

echo "==> Allowing the dashboard to switch the file share and restart/shut down (nothing else)"
SUDOERS=/etc/sudoers.d/pi-dashboard
TMP="$(mktemp)"
cat > "$TMP" <<EOF
$APP_USER ALL=(root) NOPASSWD: /usr/bin/systemctl start smbd, /usr/bin/systemctl stop smbd, /usr/bin/systemctl reboot, /usr/bin/systemctl poweroff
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

sudo systemctl daemon-reload
sudo systemctl enable --now pi-dashboard
sudo systemctl restart pi-dashboard

echo
echo "Done. Open the dashboard:"
for ip in $(hostname -I); do
  case "$ip" in *:*) ;; *) echo "  http://$ip:$PORT" ;; esac
done
