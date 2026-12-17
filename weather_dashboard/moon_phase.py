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
    """Draw a phase-appropriate moon behind the transparent woodblock frame."""
    with Image.open(frame_path) as source:
        frame = source.convert('RGBA')
    width, height = frame.size
    icon = Image.new('RGBA', frame.size)
    draw = ImageDraw.Draw(icon)
    cx, cy = width * 0.5, height * 0.39
    radius = min(width, height) * 0.21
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
        draw.polygon(points, fill='#e9b84f')
        draw.line(points + [points[0]], fill='#173a51', width=max(1, round(width / 400)))
    icon.alpha_composite(frame)
    return icon
