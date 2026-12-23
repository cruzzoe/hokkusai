#!/usr/bin/env python3
"""Display the PNG written by dashboard.py on an attached Inky Impression."""
import argparse
import logging
import time
from dashboard_config import load_config, resolve_path
from pathlib import Path

from PIL import Image


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=str(Path(__file__).with_name('config.yaml')))
    args = parser.parse_args()
    base, config = load_config(args.config)
    image_path = resolve_path(base, config['output'])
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
