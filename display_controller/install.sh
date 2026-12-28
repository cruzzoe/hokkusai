#!/bin/sh
# Run as cruz on einky after copying this directory to ~/display_controller.
set -eu
cd "$HOME/display_controller"
state="$HOME/.local/state/hokkusai-display"
mkdir -p "$state"
umask 077
old=/home/cruz/hokkusai-weather/weather_dashboard/run.sh
new=/home/cruz/display_controller/weather.sh
crontab -l > "$state/cron.before"
if [ "${1:-}" = rollback ]; then
    sudo systemctl disable --now hokkusai-display.path
    sudo systemctl stop hokkusai-display.service
    sed "s|$new|$old|g" "$state/cron.before" | crontab -
    /usr/bin/flock /tmp/hokkusai-weather.lock "$old"
    exit
fi
test -x "$old"
test -x "$new"
if systemctl is-active --quiet hokkusai-slideshow.service; then
    echo 'Stop standalone slideshow before installing' >&2
    exit 1
fi
"$HOME/.virtualenvs/pimoroni/bin/python" -m pip install -r requirements.txt
sudo install -m 644 hokkusai-display.service hokkusai-display.path /etc/systemd/system/
sudo systemctl daemon-reload
sed "s|$old|$new|g" "$state/cron.before" > "$state/cron.after"
test "$(grep -Fc "$new" "$state/cron.after")" -eq 2
crontab "$state/cron.after"
sudo systemctl enable --now hokkusai-display.path
if test -s "$HOME/.config/hokkusai-mqtt.env"; then
    sudo systemctl restart hokkusai-display.service
fi
