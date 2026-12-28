"""Single writer for slideshow commands and weather restoration."""
import fcntl
import logging
from pathlib import Path
import queue
import random
import subprocess
import sys
import time

from discovery import connect

HOME = Path.home()
WEATHER = HOME / 'hokkusai-weather/weather_dashboard'
STATE = HOME / '.local/state/hokkusai-display'
LOCK = Path('/tmp/hokkusai-weather.lock')


class Screen:
    def __init__(self):
        self.paths = []
        self.current = None

    def slide(self, refresh=False):
        from PIL import Image, ImageOps
        from inky.auto import auto
        if refresh and self.current:
            self.paths.append(self.current)
        if not self.paths:
            self.paths = [p for p in (HOME / 'hokkusai').iterdir()
                          if p.suffix.lower() in {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}]
            random.shuffle(self.paths)
            if len(self.paths) > 1 and self.paths[-1] == self.current:
                self.paths.reverse()
        while self.paths:
            path = self.paths.pop()
            try:
                with Image.open(path) as source:
                    image = ImageOps.exif_transpose(source).convert('RGB')
            except (OSError, ValueError):
                logging.exception('Skipping %s', path)
                continue
            display = auto(ask_user=False, verbose=False)
            display.set_image(ImageOps.pad(image, display.resolution, color='white'))
            display.show()
            self.current = path
            return path.stem.replace('_', ' ')
        raise RuntimeError('No readable artwork')

    def render(self, mode, refresh):
        with LOCK.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            marker = STATE / 'gallery'
            if mode != 'weather':
                marker.touch()
                return self.slide(refresh)
            marker.unlink(missing_ok=True)
            config = ['--config', str(WEATHER / 'config.yaml')]
            def run(script):
                subprocess.run([sys.executable, str(WEATHER / script), *config],
                               cwd=WEATHER, check=True, timeout=120)
            try:
                run('dashboard.py')
            except subprocess.SubprocessError:
                logging.exception('Weather refresh failed, trying cached PNG')
            run('display.py')
            return ''


class Controller:
    def __init__(self, screen, state, clock=time.monotonic):
        self.screen, self.state, self.clock = screen, state, clock
        self.mode, self.artwork = 'weather', ''
        self.deadline = self.next_slide = float('inf')
        self.interval_file = state / 'interval'
        self.interval = int(self.interval_file.read_text()) if self.interval_file.exists() else 300
        self.pending = (state / 'gallery').exists()
        self.refresh = False
        self.retry = 0

    def command(self, action, value):
        now = self.clock()
        if action == 'interval/set':
            value = value.removesuffix('.0')
            if value.isascii() and value.isdecimal() and len(value) <= 4 and 30 <= int(value) <= 3600:
                self.interval = int(value)
                temp = self.state / 'interval.tmp'
                temp.write_text(value)
                temp.replace(self.interval_file)
                self.next_slide = now + self.interval
            return
        if action == 'mode/set' and value in ('weather', 'slideshow', 'sleep'):
            self.deadline = now + 3600 if value == 'sleep' else float('inf')
            if (value == 'weather') == (self.mode == 'weather') and not self.retry:
                self.mode = value
                return
            self.mode = value
        elif action == 'next' and value == 'PRESS' and self.mode != 'weather':
            pass
        elif action != 'refresh' or value != 'PRESS':
            return
        self.pending, self.refresh, self.retry = True, action == 'refresh', 0

    def tick(self, publish=None):
        now = self.clock()
        if now >= self.deadline:
            self.command('mode/set', 'weather')
        if now < self.retry or not (self.pending or
                                    (self.mode != 'weather' and now >= self.next_slide)):
            return
        if publish:
            publish({**self.snapshot(), 'status': 'updating'})
        try:
            self.artwork = self.screen.render(self.mode, self.refresh)
        except Exception:
            logging.exception('Display update failed, retrying in 60 seconds')
            self.pending, self.retry = True, self.clock() + 60
            return
        logging.info('Displayed %s', self.artwork or self.mode)
        self.pending, self.refresh, self.retry = False, False, 0
        self.next_slide = now + self.interval

    def snapshot(self):
        remaining = max(0, int(self.deadline - self.clock() + .999)) if self.mode == 'sleep' else 0
        return {'mode/state': self.mode, 'remaining': remaining, 'artwork': self.artwork or '—',
                'interval/state': self.interval, 'status': 'error' if self.retry else 'ready'}


def main():
    logging.basicConfig(level=logging.INFO)
    STATE.mkdir(parents=True, exist_ok=True)
    controller = Controller(Screen(), STATE)
    commands = queue.Queue()
    publish = connect(commands)
    while True:
        try:
            action, value = commands.get(timeout=1)
            controller.command(action, value)
        except queue.Empty:
            pass
        controller.tick(publish)
        publish(controller.snapshot())


if __name__ == '__main__':
    main()
