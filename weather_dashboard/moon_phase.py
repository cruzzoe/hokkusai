"""Calculate and illustrate the Moon's phase for the dashboard."""
import math

from PIL import Image, ImageDraw

PHASES = ('new', 'waxing_crescent', 'first_quarter', 'waxing_gibbous',
          'full', 'waning_gibbous', 'last_quarter', 'waning_crescent')


def phase_index(local_date):
    """Return one of eight approximate phases for the given Tokyo calendar date."""
    from astral.moon import phase
    return int((phase(local_date) + 1.75) // 3.5) % 8


def phase_icon(frame_path, index):
    """Draw a phase-appropriate moon over the woodblock night sky."""
    with Image.open(frame_path) as source:
        frame = source.convert('RGBA')
    width, height = frame.size
    icon = frame.copy()
    cx, cy = width * 0.5, height * 0.40
    radius = min(width, height) * 0.205
    if index:
        # The lunar terminator is an ellipse; its width changes with phase.
        angle = index * math.pi / 4
        points = []
        for step in range(101):
            y = -1 + step * 0.02
            extent = math.sqrt(max(0, 1 - y * y))
            x = extent if index < 4 else -extent
            points.append((cx + radius * x, cy + radius * y))
        for step in range(100, -1, -1):
            y = -1 + step * 0.02
            extent = math.sqrt(max(0, 1 - y * y))
            x = (math.cos(angle) if index < 4 else -math.cos(angle)) * extent
            points.append((cx + radius * x, cy + radius * y))
        mask = Image.new('L', frame.size)
        ImageDraw.Draw(mask).polygon(points, fill=255)
        moon = Image.new('RGBA', frame.size)
        draw = ImageDraw.Draw(moon)
        draw.polygon(points, fill='#efe7cd')
        for x, y, size in [(-.30, -.30, .11), (.28, -.18, .075), (-.13, .24, .09), (.36, .30, .045)]:
            draw.ellipse((cx + radius * (x - size), cy + radius * (y - size),
                          cx + radius * (x + size), cy + radius * (y + size)),
                         outline='#c6c9bc', width=max(1, round(width / 260)))
        moon.putalpha(mask)
        icon.alpha_composite(moon)
    return icon
