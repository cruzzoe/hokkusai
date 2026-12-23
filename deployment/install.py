"""Pi-side installer. Receive a Git archive on stdin from deploy.py."""
import fcntl
import filecmp
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

HOME = Path.home()
LIVE = HOME / 'hokkusai-weather'
PYTHON = HOME / '.virtualenvs/pimoroni/bin/python'
LOCK = Path('/tmp/hokkusai-weather.lock')
CONFIG = Path('weather_dashboard/config.yaml')


def validate(stage):
    app = stage / 'weather_dashboard'
    if not os.access(app / 'run.sh', os.X_OK):
        raise SystemExit('Missing executable run.sh')
    subprocess.run(['sh', '-n', app / 'run.sh'], check=True)
    subprocess.run([PYTHON, '-B', '-c', """
import inky.auto, yaml
from pathlib import Path
from PIL import Image
config = yaml.safe_load(Path('config.yaml').read_text())
config['output'] = 'preview.png'
Path('preview.yaml').write_text(yaml.safe_dump(config))
for name in {config['background'], config.get('rain_background', config['background']), *config.get('condition_backgrounds', {}).values()}:
    with Image.open(Path(name).expanduser()) as image:
        image.verify()
"""], cwd=app, check=True)
    subprocess.run([PYTHON, '-B', 'dashboard.py', '--config', 'preview.yaml',
                    '--sample', 'sample.json', '--date', '2026-12-15T17:00:00+09:00'],
                   cwd=app, check=True)
    subprocess.run([PYTHON, '-B', '-c', """
from PIL import Image
with Image.open('preview.png') as image:
    if image.format != 'PNG' or image.size != (800, 480):
        raise SystemExit('Unexpected preview format')
    image.verify()
"""], cwd=app, check=True)
    print('Offline preview passed. No hardware refresh.')


def install(stage, files, previous_config=None):
    with LOCK.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('Dashboard refresh in progress. Retry after it finishes.')
        expected = previous_config if previous_config is not None else (stage / CONFIG).read_bytes() if (stage / CONFIG).exists() else None
        if (LIVE / CONFIG).exists() and (LIVE / CONFIG).read_bytes() != expected:
            raise SystemExit('Pi configuration changed during validation. Retry.')
        files = [name for name in files if not (LIVE / name).is_file()
                 or not filecmp.cmp(stage / name, LIVE / name, shallow=False)
                 or ((stage / name).stat().st_mode ^ (LIVE / name).stat().st_mode) & 0o111]
        if not files:
            print('Already up to date.')
            return
        backup = Path(tempfile.mkdtemp(prefix='release-', dir=backup_root()))
        print(f'Backup: {backup}', flush=True)
        changed = []
        added = [str(name) for name in files if not (LIVE / name).exists()]
        (backup / 'new-files.txt').write_text('\n'.join(added))
        for name in files:
            target = LIVE / name
            if target.exists():
                (backup / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, backup / name)
        try:
            for name in files:
                target = LIVE / name
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(stage / name, target)
                changed.append(name)
        except BaseException:
            for name in reversed(changed):
                if (backup / name).exists():
                    shutil.copy2(backup / name, LIVE / name)
                else:
                    (LIVE / name).unlink()
            raise


def backup_root():
    root = HOME / '.hokkusai-backups'
    root.mkdir(mode=0o700, exist_ok=True)
    return root


def main(revision, mode, config_hash=''):
    with tempfile.TemporaryDirectory(dir=HOME, prefix='.hokkusai-check-') as folder:
        stage = Path(folder)
        with tarfile.open(fileobj=sys.stdin.buffer, mode='r|') as archive:
            archive.extractall(stage, filter='data')
        # Freeze the manifest before creating any preview or temporary files.
        files = sorted(p.relative_to(stage) for p in stage.rglob('*') if p.is_file())
        previous = None
        if config_hash:
            import hashlib
            previous = (LIVE / CONFIG).read_bytes()
            if hashlib.sha256(previous).hexdigest() != config_hash:
                raise SystemExit('Live config differs from expected version')
        elif (LIVE / CONFIG).is_file():
            shutil.copyfile(LIVE / CONFIG, stage / CONFIG)
            files.remove(CONFIG)
        validate(stage)
        if mode == 'apply':
            marker = Path('weather_dashboard/REVISION')
            (stage / marker).write_text(revision + '\n')
            install(stage, files + [marker], previous)
            print(f'Installed {revision}. Next scheduled run will refresh the display.')


if __name__ == '__main__':
    main(*sys.argv[1:])
