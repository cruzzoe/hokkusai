#!/bin/sh
# Invoked by cron under the existing weather lock.
set -eu
weather="$HOME/hokkusai-weather/weather_dashboard"
if [ -f "$HOME/.local/state/hokkusai-display/gallery" ]; then
    exec "$HOME/.virtualenvs/pimoroni/bin/python" "$weather/dashboard.py" --config "$weather/config.yaml"
fi
exec "$weather/run.sh"
