"""Font selection, text fitting and alignment in dashboard layout boxes."""
import logging

from PIL import ImageFont

from dashboard_config import resolve_path


def font_path(candidates, base):
    for candidate in candidates:
        p = resolve_path(base, candidate)
        if p.is_file():
            return str(p)
    message = 'No configured font found: ' + ', '.join(candidates)
    logging.error(message)
    raise FileNotFoundError(message)


class Typography:
    def __init__(self, draw, config, base):
        self.draw = draw
        self.fonts = {k: font_path(v, base) for k, v in config['fonts'].items()}
        self.sizes = config['sizes']
        self.colors = config['colors']
        self.boxes = config['layout']

    def text(self, box, content, size, lang='ja', align='center', color='primary'):
        x0, y0, x1, y1 = box
        # Shrink only when necessary to fit both width and height.
        for s in range(self.sizes[size], 5, -1):
            f = ImageFont.truetype(self.fonts[lang], s)
            l, t, r, b = self.draw.textbbox((0, 0), content, font=f)
            if r-l <= x1-x0 and b-t <= y1-y0:
                break
        else:
            logging.warning('Text cannot fit in %s: %r', box, content)
            return
        if s < 12 and s < self.sizes[size]:
            logging.warning('Text shrunk to %s px to fit %s: %r', s, box, content)
        x = {'left': x0, 'center': (x0+x1-(r-l))/2, 'right': x1-(r-l)}[align]-l
        y = y0+(y1-y0-(b-t))/2-t
        self.draw.text((round(x), round(y)), content, font=f, fill=self.colors[color])

    def put(self, name, content, size, lang='ja', align='left', color='primary'):
        self.text(self.boxes[name], content, size, lang, align, color)
