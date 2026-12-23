# Wi-Fi watchdog for einky

The systemd timer runs a separate Python health check three minutes after
boot and two minutes after each completed check. It needs NetworkManager,
Python 3, ping, getent and ss. It does not depend on the dashboard.

After [installing the development dependencies](../README.md#run-the-tests), run the tests from the repository root with
`python3 -m pytest watchdog`. To check the units on the Pi,
use `systemd-analyze verify ./hokkusai-wifi.service ./hokkusai-wifi.timer`
from the watchdog directory.

## Installation

Copy this directory to the Pi. While connected to the intended Wi-Fi
network, run one of these commands from this directory. The installer
saves the active wlan0 profile UUID in /etc/default/hokkusai-wifi,
runs a check immediately and enables the timer across reboots.

- `sudo sh install.sh --monitor` records health without changing Wi-Fi.
- `sudo sh install.sh --recover` also allows profile reactivation.

Use a router that answers pings from wlan0. If it blocks ICMP, use
monitor mode to avoid unnecessary reconnections. Three consecutive
disconnected, missing IPv4 gateway or unreachable gateway observations
trigger a second probe before activation. An established inbound SSH
connection on port 22 defers recovery, including stale sessions until
they expire. A different active profile or a connecting interface is
left alone. Recovery requests are at least 15 minutes apart within a boot.
Activation may briefly disrupt network traffic. The watchdog never reboots
the Pi, disables the radio or restarts NetworkManager.

When the gateway responds, the probe checks name resolution for
www.jma.go.jp. A resolver failure is logged without reactivating Wi-Fi.
Successful resolution does not guarantee JMA availability.

## Inspection and rollback

```sh
systemctl list-timers hokkusai-wifi.timer
journalctl -u hokkusai-wifi.service -n 30
sudo cat /run/hokkusai-wifi/state.json
sudo tail -n 30 /var/log/hokkusai-wifi/events.log
```

The state file resets at boot. Events survive reboots in a rotating log
with two backups of approximately 128 KiB each. Healthy checks log only
when status changes. Stop future checks with
`sudo systemctl disable --now hokkusai-wifi.timer`.
