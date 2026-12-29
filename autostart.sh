#!/bin/sh
# Linux: starts the server and opens the window at every login. Run it again if this folder moves.
# `sh autostart.sh --remove` undoes it.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
config=${XDG_CONFIG_HOME:-$HOME/.config}
data=${XDG_DATA_HOME:-$HOME/.local/share}
service=$config/systemd/user/project-log.service
login=$config/autostart/project-log.desktop
menu=$data/applications/project-log.desktop

if [ "${1:-}" = --remove ]; then
  # Fails when the unit is already gone, and the files below still have to be removed.
  systemctl --user disable --now project-log.service || true
  rm -f "$service" "$login" "$menu"
  systemctl --user daemon-reload || true
  echo Removed.
  exit
fi

uv=$(command -v uv) || { echo "uv is needed: https://docs.astral.sh/uv/" >&2; exit 1; }
# The first run asks for the settings, which the server at login can't do.
[ -f "$here/config.toml" ] || (cd "$here" && "$uv" run --locked project-log)
mkdir -p "$(dirname "$service")" "$(dirname "$login")" "$(dirname "$menu")"
cat >"$service" <<UNIT
[Unit]
Description=Project log server

[Service]
WorkingDirectory=$here
ExecStart="$uv" run --locked project-log --serve
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
UNIT
cat >"$login" <<ENTRY
[Desktop Entry]
Type=Application
Name=Project log
Exec=sh "$here/window.sh"
Icon=$here/assets/star.ico
Terminal=false
ENTRY
cp "$login" "$menu"
systemctl --user daemon-reload
systemctl --user enable project-log.service
systemctl --user restart project-log.service
echo "Installed. The window opens at your next login, or from 'Project log' in your apps."
