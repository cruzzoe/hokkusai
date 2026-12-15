"""Create small transparent, limited-palette weather symbols."""
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).parent / 'icons'
OUT.mkdir(exist_ok=True)
INK = '#142C3C'
BLUE = '#174D70'
RED = '#B83A25'

def make(name, sun=False, cloud=False, rain=0, snow=0, fog=False, thunder=False):
    im = Image.new('RGBA', (128, 128))
    d = ImageDraw.Draw(im)
    if sun:
        cx, cy, radius = (43, 43, 18) if cloud else (64, 60, 25)
        import math
        for k in range(8):
            a = math.pi*k/4
            d.line((cx+math.cos(a)*(radius+7), cy+math.sin(a)*(radius+7), cx+math.cos(a)*(radius+14), cy+math.sin(a)*(radius+14)), fill=RED, width=4)
        d.ellipse((cx-radius, cy-radius, cx+radius, cy+radius), outline=RED, width=5)
    if cloud:
        # Opaque paper-coloured cloud interior, surrounded by transparent pixels.
        paper = '#eee5ce'
        d.rounded_rectangle((21, 56, 109, 89), radius=16, fill=paper, outline=INK, width=4)
        d.ellipse((35, 41, 74, 79), fill=paper, outline=INK, width=4)
        d.ellipse((58, 48, 94, 80), fill=paper, outline=INK, width=4)
        d.rectangle((26, 63, 103, 84), fill=paper)
        d.line((27, 88, 103, 88), fill=INK, width=4)
    for k in range(rain):
        x = 34+k*18
        d.line((x+5, 96, x, 109), fill=BLUE, width=4)
    for k in range(snow):
        x = 34+k*18
        d.line((x-5, 103, x+5, 103), fill=BLUE, width=3)
        d.line((x, 98, x, 108), fill=BLUE, width=3)
    if fog:
        for y in (98, 106, 114): d.line((28, y, 101, y), fill=BLUE, width=3)
    if thunder: d.polygon([(67, 91), (56, 107), (65, 107), (59, 120), (80, 101), (70, 101), (75, 91)], fill=RED)
    im.resize((64,64), Image.Resampling.LANCZOS).save(OUT / (name+'.png'))

make('sunny', sun=True)
make('partly_cloudy', sun=True, cloud=True)
make('cloudy', cloud=True)
make('fog', cloud=True, fog=True)
make('drizzle', cloud=True, rain=2)
make('rain', cloud=True, rain=3)
make('heavy_rain', cloud=True, rain=4)
make('snow', cloud=True, snow=3)
make('heavy_snow', cloud=True, snow=4)
make('thunderstorm', cloud=True, thunder=True)
