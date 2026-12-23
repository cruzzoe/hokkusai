#!/bin/sh
# Install on the display Pi while its intended Wi-Fi profile is active.
set -eu
cd "$(dirname "$0")"
case "${1:-}" in
    --recover) options=--recover ;;
    --monitor) options= ;;
    *) echo 'Usage: sudo sh install.sh --monitor|--recover' >&2; exit 2 ;;
esac
if [ "$(id -u)" -ne 0 ]; then
    echo "Run this installer with sudo on the Pi" >&2
    exit 1
fi
for tool in nmcli ping getent ss python3 systemctl systemd-analyze; do
    command -v "$tool" >/dev/null || { echo "Missing command: $tool" >&2; exit 1; }
done
python3 -I -c 'import ast, pathlib; ast.parse(pathlib.Path("wifi_watchdog.py").read_text())'
profile=$(nmcli -g GENERAL.CON-UUID device show wlan0)
python3 -I -c 'import sys, uuid; uuid.UUID(sys.argv[1])' "$profile"
systemd-analyze verify ./hokkusai-wifi.service ./hokkusai-wifi.timer
install -m 0755 wifi_watchdog.py /usr/local/sbin/hokkusai-wifi.py
install -m 0644 hokkusai-wifi.service hokkusai-wifi.timer /etc/systemd/system/
printf 'PROFILE=%s\nOPTIONS=%s\n' "$profile" "$options" > /etc/default/hokkusai-wifi
systemctl daemon-reload
systemctl start hokkusai-wifi.service
systemctl enable --now hokkusai-wifi.timer
systemctl list-timers hokkusai-wifi.timer
