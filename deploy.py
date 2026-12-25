#!/usr/bin/env python3
"""Check or install a committed dashboard release on the display Pi."""
import argparse
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
FILES = [':(glob)weather_dashboard/*.py', ':(exclude)weather_dashboard/make_icons.py', ':(exclude)weather_dashboard/prepare_icons.py', 'weather_dashboard/run.sh',
         'weather_dashboard/config.yaml', 'weather_dashboard/sample.json',
         'weather_dashboard/jma_codes.json', 'weather_dashboard/icons/*.png',
         'static/pine_fuji.png', 'static/template.png', 'static/red_fuji_template_v3.png']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('host', nargs='?', default=os.getenv('HOKKUSAI_HOST', 'cruz@einky.local'))
    parser.add_argument('--apply', action='store_true', help='install after validation (default only checks)')
    parser.add_argument('--host-key-alias', help='existing known_hosts entry for this same Pi')
    parser.add_argument('--replace-config-from', help='update config only if it matches this Git revision')
    args = parser.parse_args()
    if not args.host or args.host.startswith('-'):
        parser.error('Expected an SSH host')
    ssh = ['ssh', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10']
    if args.host_key_alias:
        ssh.extend(['-o', 'HostKeyAlias=' + args.host_key_alias])
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    if subprocess.check_output(['git', 'status', '--porcelain', '--', *FILES], cwd=ROOT):
        parser.error('Dashboard files have local changes. Commit them before deploying HEAD.')
    mode = 'apply' if args.apply else 'check'
    print(f'{mode}: {revision} on {args.host}', flush=True)
    code = (ROOT / 'deployment' / 'install.py').read_text()
    config_hash = ''
    if args.replace_config_from:
        import hashlib
        old = subprocess.check_output(['git', 'show', '--end-of-options', args.replace_config_from + ':weather_dashboard/config.yaml'], cwd=ROOT)
        config_hash = hashlib.sha256(old).hexdigest()
    command = shlex.join(['python3', '-I', '-c', code, revision, mode, config_hash])
    with tempfile.TemporaryFile() as archive:
        subprocess.run(['git', 'archive', '--format=tar', revision, '--', *FILES],
                       cwd=ROOT, stdout=archive, check=True)
        archive.seek(0)
        return subprocess.run([*ssh, args.host, command], stdin=archive).returncode


if __name__ == '__main__':
    raise SystemExit(main())
