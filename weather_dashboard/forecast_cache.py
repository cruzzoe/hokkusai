"""Atomic file writes and last-known-good forecast storage."""
import json
import logging
import os
from pathlib import Path
import tempfile

from weather_data import validate_forecast


def atomic(path, writer):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.' + path.name, suffix='.tmp', delete=False) as f:
            name = f.name
            writer(f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


def load_forecast(path):
    try:
        cached = json.loads(path.read_text(encoding='utf-8'))
        validate_forecast(cached['forecast'])
        if not isinstance(cached.get('retained_today', {}), dict):
            cached.pop('retained_today')
        return cached
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logging.warning('Could not read existing forecast cache: %s', exc)
        return None


def save_forecast(path, data):
    try:
        payload = json.dumps(data, ensure_ascii=False).encode('utf-8')
        atomic(path, lambda stream: stream.write(payload))
    except OSError as exc:
        logging.warning('Could not persist fresh forecast: %s', exc)
