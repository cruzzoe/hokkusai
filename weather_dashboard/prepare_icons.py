"""Extract coloured woodblock ink from the supplied weather artwork."""
from pathlib import Path
from PIL import Image

root = Path(__file__).resolve().parent
sources = {
    'sunny': 'Hokusai-Inspired Radiant Sun and Clouds.png',
    'partly_cloudy': 'Hokusai-Inspired Radiant Sun and Clouds.png',
    'cloudy': 'Hokusai-Inspired Indigo Cloud Icon.png',
    'rain': 'Japanese Woodblock Raincloud Icon.png',
    'snow': 'Hokusai-Style Snowfall Over Mount Fuji.png',
}
for name, filename in sources.items():
    image = Image.open(root.parent / 'static' / filename).convert('RGBA')
    image.thumbnail((320, 320), Image.Resampling.LANCZOS)
    pixels = []
    for r, g, b, a in image.getdata():
        # Keep indigo and vermilion ink; discard paper and the translucent halos.
        blue = max(0, min(255, int((b-r-8)*5)))
        red = max(0, min(255, int((r-g-35)*3))) if name in ('sunny', 'partly_cloudy') else 0
        alpha = min(a, max(blue, red))
        pixels.append((r, g, b, alpha))
    image.putdata(pixels)
    bbox = image.getchannel('A').point(lambda x: 255 if x > 35 else 0).getbbox()
    if bbox:
        image = image.crop(bbox)
    image.thumbnail((256, 256), Image.Resampling.LANCZOS)
    image.save(root / 'icons' / (name + '.png'))

# Reuse the extracted woodblock marks for a clear sun and mixed conditions.
sunny = Image.open(root / 'icons' / 'sunny.png').convert('RGBA')
sunny.putdata([(r, g, b, a if r > g + 35 and r > b + 55 else 0)
               for r, g, b, a in sunny.getdata()])
bbox = sunny.getchannel('A').getbbox()
if bbox:
    sunny.crop(bbox).save(root / 'icons' / 'sunny.png')

for output, left, right in [
    ('sun_rain', 'sunny', 'rain'),
    ('cloud_rain', 'cloudy', 'rain'),
    ('rain_snow', 'rain', 'snow'),
    ('sun_snow', 'sunny', 'snow'),
    ('cloud_snow', 'cloudy', 'snow'),
]:
    canvas = Image.new('RGBA', (256, 160))
    for filename, x in [(left, 0), (right, 126)]:
        with Image.open(root / 'icons' / (filename + '.png')) as source:
            icon = source.convert('RGBA')
            icon.thumbnail((130, 150), Image.Resampling.LANCZOS)
            canvas.alpha_composite(icon, (x + (130 - icon.width)//2, (160 - icon.height)//2))
    canvas.save(root / 'icons' / (output + '.png'))
