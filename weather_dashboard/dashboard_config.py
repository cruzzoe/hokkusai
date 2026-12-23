"""Configuration and paths shared by rendering and hardware display."""
from pathlib import Path

import yaml


def resolve_path(base, name):
    return base / Path(name).expanduser()


def load_config(filename):
    path = Path(filename).expanduser().resolve()
    config = yaml.safe_load(path.read_text(encoding='utf-8'))
    if not isinstance(config, dict) or not config.get('output'):
        raise ValueError(f'{path} must define an output path')
    return path.parent, config
