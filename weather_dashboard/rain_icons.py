"""Compose six woodblock cloud designs with three weights of rain."""
from functools import lru_cache
import logging

from PIL import Image, ImageDraw

# Sprite row order, with vertical bounds excluding transparent padding.
SPRITES = {
    'rain': (0, 140, 390),
    'cloud_rain_combined': (1, 125, 408),
    'sun_rain_combined': (2, 70, 425),
    'rain_snow_combined': (0, 635, 904),
    'heavy_rain_ukiyoe': (1, 608, 905),
    'thunderstorm_ukiyoe': (2, 612, 977),
}


def intensity(mm):
    if not mm or mm <= 0:
        return None
    if mm < 2.5:
        return 'light'
    return 'moderate' if mm < 10 else 'heavy'


@lru_cache(maxsize=1)
def atlas(path):
    with Image.open(path) as source:
        return source.convert('RGBA')


def rain_icon(icons, icon, description, mm):
    level = intensity(mm)
    if not level or icon not in SPRITES or '雨' not in description:
        return None
    try:
        sheet = atlas(icons / 'rain_atlas.png')
    except OSError as exc:
        logging.warning('Rain artwork unavailable: %s', exc)
        return None
    column, top, bottom = SPRITES[icon]
    cloud = sheet.crop((512 * column, top, 512 * (column + 1), bottom))
    # Align the cloud base above the rain, leaving the lightning bolt visible.
    baseline = 250 if icon == 'thunderstorm_ukiyoe' else cloud.height - 18
    result = Image.new('RGBA', (512, baseline + 188))
    draw = ImageDraw.Draw(result)
    count, length, width = {'light': (3, 95, 16), 'moderate': (6, 123, 17),
                            'heavy': (10, 177, 21)}[level]
    right = 315 if icon == 'thunderstorm_ukiyoe' else 424
    for i in range(count):
        x = 120 + i * (right - 120) // (count - 1)
        y = baseline + (i % 3) * 10 - 12
        dy = length - (i % 2) * 18
        dx = dy // 2
        draw.polygon([(x, y), (x + width, y), (x - dx + width, y + dy - 14),
                      (x - dx, y + dy)], fill='#103D60')
    result.alpha_composite(cloud)
    return result
