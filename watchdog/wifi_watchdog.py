"""One NetworkManager health check per systemd timer tick."""
import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import subprocess
import time
from uuid import UUID

FAILURES = 3
COOLDOWN = 15 * 60
LOG = logging.getLogger('wifi-watchdog')


def run(*args, timeout=10):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


def query(*args):
    result = run(*args)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f'{args[0]} failed')
    return result.stdout.strip()


def probe(interface, profile):
    state = int(query('nmcli', '-g', 'GENERAL.STATE', 'dev', 'show', interface).split()[0])
    if state == 30:
        return 'disconnected'
    if state != 100:
        return f'waiting-state-{state}'
    active = query('nmcli', '-g', 'GENERAL.CON-UUID', 'dev', 'show', interface)
    if active != profile:
        return 'other-profile'
    gateway = query('nmcli', '-g', 'IP4.GATEWAY', 'dev', 'show', interface)
    if not gateway or gateway == '--':
        return 'no-gateway'
    ping = run('ping', '-I', interface, '-c', '2', '-W', '2', gateway)
    if ping.returncode == 1:
        return 'gateway-unreachable'
    if ping.returncode:
        raise RuntimeError(ping.stderr.strip() or 'ping failed')
    try:
        if run('getent', 'ahosts', 'www.jma.go.jp', timeout=8).returncode:
            return 'dns-failed'
    except subprocess.TimeoutExpired:
        return 'dns-failed'
    return 'healthy'


def save(path, state):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(state))
    temporary.replace(path)


def check(interface, profile, path, recover=False):
    state = json.loads(path.read_text()) if path.exists() else {}
    status = probe(interface, profile)
    failed = status in ('disconnected', 'no-gateway', 'gateway-unreachable')
    count = state.get('failures', 0) + 1 if failed else 0
    if status != state.get('status') or failed:
        LOG.info('interface=%s status=%s consecutive_failures=%d', interface, status, count)
    state.update(status=status, failures=count)
    save(path, state)
    if not recover or count < FAILURES:
        return
    now = time.monotonic()
    if 'attempt' in state and now - state['attempt'] < COOLDOWN:
        return
    # Avoid cycling a usable link when the router simply ignores ICMP.
    if query('ss', '-Htn', 'state', 'established', 'sport = :22'):
        LOG.warning('Recovery deferred while SSH is connected')
        return
    if probe(interface, profile) != status:
        LOG.info('Network state changed during confirmation, deferring recovery')
        return
    state.update(attempt=now, failures=0)
    save(path, state)
    LOG.warning('Requesting NetworkManager profile activation on %s', interface)
    result = run('nmcli', '--wait', '30', 'connection', 'up', 'uuid', profile,
                 'ifname', interface, timeout=35)
    if result.returncode:
        LOG.error('Activation failed: %s', result.stderr.strip())
    else:
        LOG.info('Activation completed, next check will verify connectivity')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', type=UUID, required=True)
    parser.add_argument('--interface', default='wlan0')
    parser.add_argument('--recover', action='store_true')
    args = parser.parse_args()
    handler = RotatingFileHandler('/var/log/hokkusai-wifi/events.log',
                                  maxBytes=128 * 1024, backupCount=2)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s',
                        handlers=[handler, logging.StreamHandler()])
    try:
        check(args.interface, str(args.profile), Path('/run/hokkusai-wifi/state.json'), args.recover)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
        LOG.exception('Check failed, leaving network unchanged')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
