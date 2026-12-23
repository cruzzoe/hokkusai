#!/usr/bin/env python3
"""Compose an 800x480 weather display from a supplied template and JMA data."""
import argparse
import json
import yaml
import logging
import time
import os
from pathlib import Path
import tempfile
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from PIL import Image, ImageDraw, ImageFont
import moon_phase
import holidays

from weather_data import (
    JST, condition, normalize, number, read_live, retain_today_temperatures,
    solar_times, validate_forecast,
)

DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN']
KANJI = '月火水木金土日'
MONTHS = ['JAN','FEB','MAR','APR','MAY','JUN','JUL','AUG','SEP','OCT','NOV','DEC']


def atomic(path, writer):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.' + path.name, suffix='.tmp', delete=False) as f:
            name = f.name
            writer(f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


def rounded(n):
    n = number(n)
    return '—' if n is None else str(int(Decimal(str(n)).quantize(Decimal('1'), rounding=ROUND_HALF_UP)))


def temp(n):
    s = rounded(n)
    return s if s == '—' else s + '°C'


def rain(n):
    value = number(n)
    return rounded(value) + '%' if value is not None and 0 <= value <= 100 else '—'


def freshness(updated, now, stale_after_hours):
    try:
        updated_at = datetime.fromisoformat(updated).astimezone(JST)
        age = now - updated_at
        reason = 'fresh'
        if age < timedelta(0):
            reason = 'future_timestamp'
        elif age >= timedelta(hours=stale_after_hours):
            reason = 'expired'
        return updated_at.strftime('%m/%d %H:%M'), reason, age
    except (ValueError, TypeError, OverflowError):
        return '—', 'invalid_timestamp', None


def update_status(updated, now, stale_after_hours):
    stamp, reason, _ = freshness(updated, now, stale_after_hours)
    return stamp, reason != 'fresh'


def font_path(candidates, base):
    for candidate in candidates:
        p = Path(candidate).expanduser()
        if not p.is_absolute(): p = base / p
        if p.is_file(): return str(p)
    message = 'No configured font found: ' + ', '.join(candidates)
    logging.error(message)
    raise FileNotFoundError(message)


def background_for_condition(config, icon):
    return config.get('condition_backgrounds', {}).get(icon, config['background'])


def after_sunset(solar, now):
    if not solar or solar.get('date') != now.date().isoformat():
        return False
    try:
        sunset = datetime.fromisoformat(solar['sunset'])
        if sunset.tzinfo is None:
            sunset = sunset.replace(tzinfo=JST)
        sunset = sunset.astimezone(JST)
        return sunset.date() == now.date() and now >= sunset
    except (KeyError, TypeError, ValueError):
        return False


def render(config, base, data, now):
    def path(name):
        p = Path(name).expanduser()
        return p if p.is_absolute() else base / p
    days = normalize(data['forecast']) if 'forecast' in data else data.get('days', {})
    today = dict(days.get(now.date().isoformat(), {}))
    ja, en, current_icon = condition(today.get('code'))
    background = background_for_condition(config, current_icon)
    for candidate in dict.fromkeys((background, config['background'])):
        try:
            with Image.open(path(candidate)) as bg:
                image = bg.convert('RGBA').resize((800, 480), Image.Resampling.LANCZOS)
            logging.info('Background=%s', path(candidate))
            break
        except OSError as exc:
            logging.warning('Cannot open dashboard background %s: %s', path(candidate), exc)
    else:
        image = Image.new('RGBA', (800, 480), '#FFF3D7')
    overlay = Image.new('RGBA', image.size)
    draw = ImageDraw.Draw(overlay)
    fonts = {k: font_path(v, base) for k, v in config['fonts'].items()}
    sizes, boxes, colors = config['sizes'], config['layout'], config['colors']
    def text(box, content, size, lang='ja', align='center', color='primary'):
        x0, y0, x1, y1 = box
        # Shrink only when necessary to fit both width and height.
        for s in range(sizes[size], 5, -1):
            f = ImageFont.truetype(fonts[lang], s)
            l, t, r, b = draw.textbbox((0, 0), content, font=f)
            if r-l <= x1-x0 and b-t <= y1-y0: break
        else:
            logging.warning('Text cannot fit in %s: %r', box, content)
            return
        if s < 12 and s < sizes[size]:
            logging.warning('Text shrunk to %s px to fit %s: %r', s, box, content)
        x = {'left': x0, 'center': (x0+x1-(r-l))/2, 'right': x1-(r-l)}[align]-l
        y = y0+(y1-y0-(b-t))/2-t
        draw.text((round(x), round(y)), content, font=f, fill=colors[color])
    def put(name, content, size, lang='ja', align='left', color='primary'):
        text(boxes[name], content, size, lang, align, color)
    weekday = now.weekday()
    put('date_ja', f'{now.month}月{now.day}日（{KANJI[weekday]}）', 'date_ja', align='right')
    put('date_en', f'{DAYS[weekday]} {now.day:02} {MONTHS[now.month-1]}', 'date_en', 'en', 'right')
    retained = data.get('retained_today') or {}
    if retained.get('date') == now.date().isoformat():
        for key in ('high', 'low'):
            if today.get(key) is None and number(retained.get(key)) is not None:
                today[key] = retained[key]
    def draw_icon(icon, bounds, max_size=None, image_override=None):
        if not icon: return
        icon_path = path(config['icons']) / (icon+'.png')
        if image_override is None and not icon_path.exists():
            logging.warning('Dashboard icon missing: %s', icon_path)
            return
        if image_override is not None:
            im = image_override
        else:
            with Image.open(icon_path) as source:
                im = source.convert('RGBA')
        if im:
            width, height = bounds[2]-bounds[0], bounds[3]-bounds[1]
            if max_size is not None: width, height = min(width, max_size), min(height, max_size)
            scale = min(width/im.width, height/im.height)
            im = im.resize((max(1, round(im.width*scale)), max(1, round(im.height*scale))), Image.Resampling.LANCZOS)
            overlay.alpha_composite(im, (int((bounds[0]+bounds[2]-im.width)/2), int((bounds[1]+bounds[3]-im.height)/2)))
    if after_sunset(data.get('solar'), now):
        try:
            frame = path(config['icons']) / 'moon_night_frame.png'
            moon = moon_phase.phase_icon(frame, moon_phase.phase_index(now.astimezone(JST).date()))
            draw_icon('moon_night_frame', boxes['current_icon'], image_override=moon)
        except (ImportError, OSError, ValueError, ArithmeticError):
            logging.exception('Moon phase unavailable; using the default moon icon')
            draw_icon('moon_stars', boxes['current_icon'])
    else:
        draw_icon(current_icon, boxes['current_icon'])
    observed = data.get('temperature')
    if data.get('observation_at'):
        try:
            age = now - datetime.fromisoformat(data['observation_at']).astimezone(JST)
            if age < timedelta(0) or age >= timedelta(hours=2): observed = None
        except ValueError:
            observed = None
    put('temperature', temp(observed), 'temperature', 'en', 'center')
    put('condition_ja', '予報 ' + ja if ja != '—' else ja, 'condition_ja', align='center')
    put('condition_en', 'Forecast: ' + en if en != '—' else en, 'condition_en', 'en', 'center')
    solar = data.get('solar') or {}
    for key, label in [('sunrise', '日の出'), ('sunset', '日の入り')]:
        value = '—'
        if solar.get('date') == now.date().isoformat():
            try:
                solar_time = datetime.fromisoformat(solar[key])
                if solar_time.tzinfo is not None: solar_time = solar_time.astimezone(JST)
                if solar_time.date() == now.date(): value = solar_time.strftime('%H:%M')
            except (KeyError, TypeError, ValueError):
                pass
        x0, y0, x1, y1 = boxes[key]
        middle = x0 + (x1 - x0) * 0.46
        text([x0, y0, middle, y1], label, 'solar_label', align='right')
        text([middle + 3, y0, x1, y1], value, 'solar_time', 'en', 'left')
    for name, val, label, eng in [('high', temp(today.get('high')), '最高', 'High'), ('low', temp(today.get('low')), '最低', 'Low'), ('rain', rain(today.get('rain')), '降水確率', 'Rain')]:
        col = 'secondary' if name == 'rain' else 'primary'
        put('today_'+name+'_ja', f'{label} {eng} {val}', 'today_ja', color=col)
    for i, box in enumerate(boxes['forecast_columns']):
        date = now.date()+timedelta(days=i+1)
        day = days.get(date.isoformat(), {})
        def slot(key):
            top, bottom = boxes['forecast_offsets'][key]
            return [box[0], box[1]+top, box[2], min(box[1]+bottom, box[3])]
        color = 'warning' if date.weekday() == 6 else 'secondary' if date.weekday() == 5 else 'primary'
        text(slot('weekday_ja'), KANJI[date.weekday()], 'weekday_ja', color=color)
        text(slot('weekday_en'), DAYS[date.weekday()], 'weekday_en', 'en', color=color)
        if date.isoformat() in data.get('holidays', {}):
            center = (box[0] + box[2]) / 2
            seal = [round(center + 32), box[1] + 1, round(center + 67), box[1] + 21]
            draw.rounded_rectangle(seal, radius=3, fill=colors['warning'])
            text([seal[0] + 2, seal[1] + 1, seal[2] - 2, seal[3] - 1], '休日', 'holiday', color='seal_text')
        _, _, icon = condition(day.get('code'))
        draw_icon(icon, slot('icon'), sizes['icon'])
        text(slot('temperature'), f"{temp(day.get('high'))} / {temp(day.get('low'))}", 'forecast_temperature', 'en')
        text(slot('rain_ja'), rain(day.get('rain')), 'rain_ja', 'en', color='secondary')
    text(boxes['forecast_rain_label'], '降水 / Rain', 'forecast_rain_label', color='secondary')
    updated = data.get('retrieved_at')
    stamp, stale = update_status(updated, now, config.get('stale_after_hours', 3))
    put('footer_en', ('STALE ' if stale else 'Updated ') + stamp, 'footer', 'en', color='warning' if stale else 'primary')
    return Image.alpha_composite(image, overlay).convert('RGB')


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=str(Path(__file__).with_name('config.yaml')))
    parser.add_argument('--sample', help='Read normalized sample JSON instead of fetching JMA')
    parser.add_argument('--date', help='Override display date/time (ISO 8601, for offline development)')
    args = parser.parse_args()
    started = time.monotonic()
    logging.info('Refresh started')
    source = 'sample' if args.sample else 'live'
    config_path = Path(args.config).resolve()
    base = config_path.parent
    config = yaml.safe_load(config_path.read_text(encoding='utf-8'))
    now = datetime.fromisoformat(args.date) if args.date else datetime.now(JST)
    if now.tzinfo is None: now = now.replace(tzinfo=JST)
    now = now.astimezone(JST)
    cache = base / config['cache']
    if args.sample:
        data = json.loads(Path(args.sample).read_text(encoding='utf-8'))
    else:
        previous = None
        if cache.exists():
            try:
                cached = json.loads(cache.read_text(encoding='utf-8'))
                validate_forecast(cached['forecast'])
                if not isinstance(cached.get('retained_today', {}), dict):
                    cached.pop('retained_today')
                previous = cached
            except (OSError, ValueError, KeyError, TypeError) as exc:
                logging.warning('Could not read existing forecast cache: %s', exc)
        try:
            data = read_live()
            today = datetime.now(JST).date()
            validate_forecast(data['forecast'], today)
        except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
            logging.warning('JMA refresh failed: %s', exc)
            if previous is None:
                raise SystemExit('No cached forecast available; try --sample.') from exc
            data = previous
            source = 'cache'
        else:
            retain_today_temperatures(data, previous, today)
            try:
                atomic(cache, lambda f: f.write(json.dumps(data, ensure_ascii=False).encode('utf-8')))
            except OSError as exc:
                logging.warning('Could not persist fresh forecast: %s', exc)
    if not args.sample:
        data['holidays'] = holidays.get_holidays(base / config.get('holiday_cache', 'holiday-cache.json'), now, atomic)
    if not args.date:
        # Network requests can take time; compare freshness against render time.
        now = datetime.now(JST)
    if not args.sample:
        # A cached forecast can cross midnight. Always use the render date.
        data['solar'] = solar_times(now.date())
    updated = data.get('retrieved_at')
    _, reason, age = freshness(updated, now, config.get('stale_after_hours', 3))
    issued = data['forecast'][0].get('reportDatetime') if 'forecast' in data else None
    logging.log(logging.INFO if reason == 'fresh' else logging.WARNING,
                'Forecast source=%s status=%s reason=%s issued_at=%s retrieved_at=%s age=%s render_time=%s',
                source, 'Updated' if reason == 'fresh' else 'STALE', reason, issued, updated, age, now.isoformat())
    output = Path(config['output'])
    if not output.is_absolute(): output = base / output
    image = render(config, base, data, now)
    atomic(output, lambda f: image.save(f, format='PNG'))
    logging.info('PNG saved path=%s elapsed=%.2fs', output, time.monotonic() - started)
    print(output)

if __name__ == '__main__':
    main()
