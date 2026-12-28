# Hokusai Display on einky

The Pi controls the Inky locally. Home Assistant uses MQTT discovery under
`homeassistant` on the same broker. The default broker is 192.168.50.153
port 1883 (plain MQTT on the LAN). Use a dedicated account that can read
`homeassistant/status`, subscribe to the command topics below, and publish
`hokkusai/display/#` state and the nine discovery configs under
`homeassistant/<component>/hokkusai_einky_<key>/config`.

## Install

With the existing weather cron jobs and Pimoroni virtual environment in place,
copy this directory to /home/cruz/display_controller. Run as cruz on the Pi.

```sh
cd ~/display_controller
./install.sh
python3 configure.py
systemctl status hokkusai-display.service
journalctl -u hokkusai-display.service -n 30
```

The helper prompts privately and creates ~/.config/hokkusai-mqtt.env (0600).
The path unit waits for this file. For manual setup use MQTT_USERNAME and
MQTT_PASSWORD in systemd EnvironmentFile format. MQTT_HOST and MQTT_PORT are
optional. Restart the service after edits. Keep the legacy slideshow disabled.
Check Home Assistant's MQTT integration for the Hokusai Display device.
Entity IDs depend on HA naming settings.

## Commands

Publish without retain under `hokkusai/display/`.

| Topic suffix | Values |
| --- | --- |
| mode/set | weather, slideshow, sleep |
| interval/set | seconds from 30 to 3600, default 300 |
| next | PRESS |
| refresh | PRESS |

Sleep starts or renews a local 3600-second timer. The switch stays on during
sleep. Off cancels sleep. Remaining time is reported every 15 seconds during
sleep, except while rendering. Allow an in-progress e-ink refresh to finish.
Status reports controller render errors. State and discovery are retained.
The interval survives restarts. Controller restarts restore weather after art.

Cron uses the same lock as deployment and the controller. At boot and :50
it renders weather, skipping the physical update during art. Returning to
weather fetches fresh data and falls back to the cached PNG on failure.
The controller retries failed updates after a minute. Check cron.log in
the deployed weather directory for scheduled job failures.

## Rollback

Run `~/display_controller/install.sh rollback` as cruz. This disables the
path watcher, stops the service, restores the weather commands in the current
crontab and refreshes weather. Credentials and retained MQTT discovery remain.
