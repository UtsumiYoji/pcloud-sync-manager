#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$HOME/.local/opt/pcloud-sync-manager"
CONFIG_DIR="$HOME/.config/pcloud-sync-manager"
SYSTEMD_USER_DIR="$HOME/.config/systemd/user"

mkdir -p "$APP_DIR" "$CONFIG_DIR" "$SYSTEMD_USER_DIR"

cp "$SCRIPT_DIR/pcloud_sync_manager.py" "$APP_DIR/"
chmod +x "$APP_DIR/pcloud_sync_manager.py"

cp "$SCRIPT_DIR/pcloud-sync-manager.service" "$SYSTEMD_USER_DIR/"

if [[ ! -f "$CONFIG_DIR/config.json" ]]; then
  cp "$SCRIPT_DIR/config.example.json" "$CONFIG_DIR/config.json"
  echo "Created config: $CONFIG_DIR/config.json"
else
  echo "Config already exists, leaving it untouched: $CONFIG_DIR/config.json"
fi

systemctl --user daemon-reload

echo
echo "Installed pcloud-sync-manager."
echo
echo "Next steps:"
echo "  1. Edit: nano $CONFIG_DIR/config.json"
echo "  2. Test once: systemctl --user start pcloud-sync-manager.service"
echo "  3. Watch logs: journalctl --user -u pcloud-sync-manager.service -f"
echo "  4. Enable auto start: systemctl --user enable --now pcloud-sync-manager.service"
echo
echo "For boot without login, run once:"
echo "  sudo loginctl enable-linger $USER"
