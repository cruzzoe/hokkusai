#!/bin/sh
# Run on the Raspberry Pi attached to the Inky display.
set -eu
script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
config=${WEATHER_CONFIG:-"$script_dir/config.yaml"}
if [ -n "${WEATHER_PYTHON:-}" ]; then
    python=$WEATHER_PYTHON
elif [ -x "$HOME/.virtualenvs/pimoroni/bin/python" ]; then
    python="$HOME/.virtualenvs/pimoroni/bin/python"
else
    python=python3
fi
"$python" "$script_dir/dashboard.py" --config "$config" "$@"
"$python" "$script_dir/display.py" --config "$config"
