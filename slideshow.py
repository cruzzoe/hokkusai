#!/usr/bin/env python3
"""Cycle through images on an auto-detected Pimoroni Inky display."""

import logging
import time
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from inky.auto import auto


IMAGE_DIR = Path.home() / "hokkusai"
INTERVAL_SECONDS = 30
EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    display = auto(ask_user=False, verbose=True)
    if display is None:
        raise RuntimeError("No Inky display detected")

    while True:
        images = sorted(p for p in IMAGE_DIR.iterdir()
                        if p.is_file() and p.suffix.lower() in EXTENSIONS)
        if not images:
            logging.warning("No images found in %s; retrying", IMAGE_DIR)
            time.sleep(INTERVAL_SECONDS)
            continue
        displayed = False
        for path in images:
            try:
                with Image.open(path) as source:
                    image = ImageOps.exif_transpose(source).convert("RGB")
                    image = ImageOps.pad(image, display.resolution, color="white")
            except (OSError, UnidentifiedImageError) as exc:
                logging.warning("Could not read %s: %s", path, exc)
                continue
            logging.info("Displaying %s", path.name)
            display.set_image(image)
            display.show()
            displayed = True
            time.sleep(INTERVAL_SECONDS)
        if not displayed:
            time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
