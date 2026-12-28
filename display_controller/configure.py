"""Create a private systemd environment file on first setup."""
from getpass import getpass
from pathlib import Path
import os
import tempfile

target = Path.home() / '.config/hokkusai-mqtt.env'
target.parent.mkdir(mode=0o700, exist_ok=True)
if target.exists():
    raise SystemExit(f'{target} already exists. Edit it and restart hokkusai-display.service.')
username = input('MQTT username: ')
password = getpass('MQTT password: ')
if not username or not password:
    raise SystemExit('Both fields are required.')
with tempfile.NamedTemporaryFile(mode='w', dir=target.parent, delete=False) as temp:
    for key, value in [('MQTT_USERNAME', username), ('MQTT_PASSWORD', password)]:
        escaped = value.replace('\\', '\\\\').replace('"', '\\"')
        temp.write(f'{key}="{escaped}"\n')
try:
    os.link(temp.name, target)
finally:
    Path(temp.name).unlink()
print('Credentials saved. The systemd path unit starts the controller automatically.')
