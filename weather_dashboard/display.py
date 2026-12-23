#!/usr/bin/env python3
"""Display the PNG written by dashboard.py on an attached Inky Impression."""
import argparse
import logging
import time
import yaml
from pathlib import Path

from PIL import Image


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=str(Path(__file__).with_name('config.yaml')))
    args = parser.parse_args()
    config_path = Path(args.config).resolve()
    config = yaml.safe_load(config_path.read_text(encoding='utf-8'))
    image_path = Path(config['output']).expanduser()
    if not image_path.is_absolute():
        image_path = config_path.parent / image_path
    with Image.open(image_path) as source:
        if source.format != 'PNG' or source.size != (800, 480):
            raise ValueError(f'{image_path} must be an 800 × 480 PNG')
        image = source.convert('RGB')

    try:
        from inky.auto import auto
    except ImportError as exc:
        raise SystemExit('Pimoroni Inky library not found. Run on the Raspberry Pi with its Pimoroni Python environment.') from exc
    display = auto(ask_user=False, verbose=True)
    if display is None:
        raise RuntimeError('No Inky display detected')
    if tuple(display.resolution) != image.size:
        raise ValueError(f'Display resolution {display.resolution} does not match image size {image.size}')
    started = time.monotonic()
    logging.info("Displaying %s", image_path)
    display.set_image(image)
    display.show()
    logging.info("Display refresh complete. elapsed=%.2fs", time.monotonic() - started)


if __name__ == '__main__':
    main()
