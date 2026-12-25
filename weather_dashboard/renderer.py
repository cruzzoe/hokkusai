"""Compose a dashboard image from forecast data without network or display I/O."""
import logging
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from functools import partial

from PIL import Image, ImageDraw

import moon_phase
from rain_icons import intensity, rain_icon
from dashboard_config import resolve_path
from freshness import update_status
from typography import Typography
from weather_data import JST, condition, normalize, number

DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN']
KANJI = '月火水木金土日'
MONTHS = ['JAN','FEB','MAR','APR','MAY','JUN','JUL','AUG','SEP','OCT','NOV','DEC']


def rounded(n):
    n = number(n)
    return '—' if n is None else str(int(Decimal(str(n)).quantize(Decimal('1'), rounding=ROUND_HALF_UP)))


def temp(n):
    s = rounded(n)
    return s if s == '—' else s + '°C'


def rain(n):
    value = number(n)
    return rounded(value) + '%' if value is not None and 0 <= value <= 100 else '—'


def background_for_condition(config, icon, description=''):
    # Thunderstorms can accompany either rain or snow in JMA reports.
    if '雨' in description and config.get('rain_background'):
        return config['rain_background']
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


def load_background(config, base, current_icon, description):
    background = background_for_condition(config, current_icon, description)
    for candidate in dict.fromkeys((background, config['background'])):
        try:
            with Image.open(resolve_path(base, candidate)) as bg:
                image = bg.convert('RGBA').resize((800, 480), Image.Resampling.LANCZOS)
            logging.info('Background=%s', resolve_path(base, candidate))
            name = resolve_path(base, candidate).name
            return image, config.get('background_layouts', {}).get(name, {})
        except OSError as exc:
            logging.warning('Cannot open dashboard background %s: %s', resolve_path(base, candidate), exc)
    return Image.new('RGBA', (800, 480), '#FFF3D7'), {}


def draw_icon(overlay, icons, icon, bounds, max_size=None, image_override=None):
    if not icon:
        return
    icon_path = icons / (icon+'.png')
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
        if max_size is not None:
            width, height = min(width, max_size), min(height, max_size)
        scale = min(width/im.width, height/im.height)
        im = im.resize((max(1, round(im.width*scale)), max(1, round(im.height*scale))), Image.Resampling.LANCZOS)
        overlay.alpha_composite(im, (int((bounds[0]+bounds[2]-im.width)/2), int((bounds[1]+bounds[3]-im.height)/2)))


def english_forecast(icon, description, peak):
    # Keep thunder, snow and explicit JMA heavy rain in the forecast.
    if icon == 'heavy_rain_ukiyoe':
        return 'Heavy Rain'
    level = intensity(peak)
    if level and icon in ('rain', 'cloud_rain_combined', 'sun_rain_combined'):
        return level.title() + ' Rain'
    return description


def draw_current_icon(draw_icon, icons, boxes, current_icon, data, now, description, peak):
    if after_sunset(data.get('solar'), now):
        try:
            frame = icons / 'moon_night_frame.png'
            moon = moon_phase.phase_icon(frame, moon_phase.phase_index(now.astimezone(JST).date()))
            draw_icon('moon_night_frame', boxes['current_icon'], image_override=moon)
        except (ImportError, OSError, ValueError, ArithmeticError):
            logging.exception('Moon phase unavailable; using the default moon icon')
            draw_icon('moon_stars', boxes['current_icon'])
    else:
        variant = rain_icon(icons, current_icon, description, peak)
        draw_icon(current_icon, boxes['current_icon'], image_override=variant)


def draw_solar_times(text, boxes, data, now):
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


def draw_forecast(draw, typography, draw_icon, days, data, now, icons):
    holidays = data.get("holidays", {})
    boxes = typography.boxes
    colors = typography.colors
    text = typography.text
    for i, box in enumerate(boxes['forecast_columns']):
        date = now.date()+timedelta(days=i+1)
        day = days.get(date.isoformat(), {})
        def slot(key):
            top, bottom = boxes['forecast_offsets'][key]
            return [box[0], box[1]+top, box[2], min(box[1]+bottom, box[3])]
        color = 'warning' if date.weekday() == 6 else 'secondary' if date.weekday() == 5 else 'primary'
        text(slot('weekday_ja'), KANJI[date.weekday()], 'weekday_ja', color=color)
        text(slot('weekday_en'), DAYS[date.weekday()], 'weekday_en', 'en', color=color)
        if date.isoformat() in holidays:
            center = (box[0] + box[2]) / 2
            seal = [round(center + 32), box[1] + 1, round(center + 67), box[1] + 21]
            draw.rounded_rectangle(seal, radius=3, fill=colors['warning'])
            text([seal[0] + 2, seal[1] + 1, seal[2] - 2, seal[3] - 1], '休日', 'holiday', color='seal_text')
        description, _, icon = condition(day.get('code'))
        peak = data.get('rain_peaks', {}).get(date.isoformat())
        variant = rain_icon(icons, icon, description, peak)
        draw_icon(icon, slot('icon'), typography.sizes['icon'], image_override=variant)
        text(slot('temperature'), f"{temp(day.get('high'))} / {temp(day.get('low'))}", 'forecast_temperature', 'en')
        text(slot('rain_ja'), rain(day.get('rain')), 'rain_ja', 'en', color='secondary')
    text(boxes['forecast_rain_label'], '降水 / Rain', 'forecast_rain_label', color='secondary')


def display_days(data, now):
    source = normalize(data['forecast']) if 'forecast' in data else data.get('days', {})
    days = {key: dict(day) for key, day in source.items()}
    today = days.setdefault(now.date().isoformat(), {})
    retained = data.get('retained_today') or {}
    if retained.get('date') == now.date().isoformat():
        for key in ('high', 'low'):
            if today.get(key) is None and number(retained.get(key)) is not None:
                today[key] = retained[key]
    for key, day in days.items():
        day.update(data.get('temperature_ranges', {}).get(key, {}))
        high, low = number(day.get('high')), number(day.get('low'))
        if high is not None and low is not None and high < low:
            logging.warning('Inconsistent temperature range for %s, hiding both values', key)
            day['high'] = day['low'] = None
    return days


def render(config, base, data, now):
    days = display_days(data, now)
    today = days[now.date().isoformat()]
    ja, en, current_icon = condition(today.get('code'))
    image, overrides = load_background(config, base, current_icon, ja)
    if overrides:
        config = {**config, 'layout': {**config['layout'], **overrides}}
    overlay = Image.new('RGBA', image.size)
    draw = ImageDraw.Draw(overlay)
    typography = Typography(draw, config, base)
    put = typography.put
    icons = resolve_path(base, config['icons'])
    paint_icon = partial(draw_icon, overlay, icons)

    weekday = now.weekday()
    put('date_ja', f'{now.month}月{now.day}日（{KANJI[weekday]}）', 'date_ja', align='right')
    put('date_en', f'{DAYS[weekday]} {now.day:02} {MONTHS[now.month-1]}', 'date_en', 'en', 'right')
    peak = data.get('rain_peaks', {}).get(now.date().isoformat())
    en = english_forecast(current_icon, en, peak)
    draw_current_icon(paint_icon, icons, typography.boxes, current_icon, data, now, ja, peak)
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
    draw_solar_times(typography.text, typography.boxes, data, now)
    for name, val, label, eng in [('high', temp(today.get('high')), '最高', 'High'), ('low', temp(today.get('low')), '最低', 'Low'), ('rain', rain(today.get('rain')), '降水確率', 'Rain')]:
        col = 'secondary' if name == 'rain' else 'primary'
        put('today_'+name+'_ja', f'{label} {eng} {val}', 'today_ja', color=col)
    draw_forecast(draw, typography, paint_icon, days, data, now, icons)
    updated = data.get('retrieved_at')
    stamp, stale = update_status(updated, now, config.get('stale_after_hours', 3))
    put('footer_en', ('STALE ' if stale else 'Updated ') + stamp, 'footer', 'en', color='warning' if stale else 'primary')
    return Image.alpha_composite(image, overlay).convert('RGB')
