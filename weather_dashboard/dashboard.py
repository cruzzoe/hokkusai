#!/usr/bin/env python3
"""Compose an 800x480 weather display from a supplied template and JMA data."""
import argparse
import json
import yaml
import logging
import os
from pathlib import Path
import tempfile
import time
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

JST = ZoneInfo('Asia/Tokyo')
DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN']
KANJI = '月火水木金土日'
MONTHS = ['JAN','FEB','MAR','APR','MAY','JUN','JUL','AUG','SEP','OCT','NOV','DEC']
URL = 'https://www.jma.go.jp/bosai/'
JMA_CODES = json.loads(Path(__file__).with_name('jma_codes.json').read_text(encoding='utf-8'))


def fetch_url(url):
    """Retry transient network failures, without retrying ordinary HTTP errors."""
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={'User-Agent': 'HokusaiWeatherDashboard/1.0'}), timeout=20) as response:
                return response.read().decode('utf-8')
        except HTTPError as exc:
            if (exc.code != 429 and exc.code < 500) or attempt == 2: raise
        except (URLError, TimeoutError, OSError):
            if attempt == 2: raise
        delay = 2 ** (attempt + 1)
        logging.warning('Weather request failed; retrying in %s seconds', delay)
        time.sleep(delay)


def fetch(path, raw=False):
    body = fetch_url(URL + path)
    return body if raw else json.loads(body)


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


def area(series, code):
    return next((a for a in series.get('areas', []) if a.get('area', {}).get('code') == code), {})


def number(value):
    try:
        return float(value) if value is not None and value != '' else None
    except (ValueError, TypeError):
        return None


def normalize(data):
    """Normalize JMA time series; don't interpret missing values as zero."""
    days = {}
    short, weekly = data[0], data[1]
    for report, is_weekly in [(weekly, True), (short, False)]:
        for series in report.get('timeSeries', []):
            regional = area(series, '130010')
            station = area(series, '44132')
            for i, time in enumerate(series.get('timeDefines', [])):
                dt = datetime.fromisoformat(time).astimezone(JST)
                day = days.setdefault(dt.date().isoformat(), {})
                def value(src, key):
                    vals = src.get(key, [])
                    return vals[i] if i < len(vals) else None
                code = value(regional, 'weatherCodes')
                if code: day['code'] = str(code)
                pop = number(value(regional, 'pops'))
                if pop is not None:
                    # Short-range probabilities cover six-hour periods; display the maximum.
                    if is_weekly: day['rain'] = pop
                    else: day['rain'] = max(pop, day.get('_short_rain', pop)); day['_short_rain'] = day['rain']
                for field, key in [('high', 'tempsMax'), ('low', 'tempsMin')]:
                    val = number(value(station, key))
                    if val is not None: day[field] = val
                temp = number(value(station, 'temps'))
                if temp is not None:
                    # Short-range temperature timestamps distinguish minimum (00) and maximum (09).
                    if dt.hour == 0: day['low'] = temp
                    elif dt.hour == 9: day['high'] = temp
    return days


def retain_today_temperatures(data, previous, today):
    """Preserve the last forecast high/low for today, never across dates."""
    date = today.isoformat()
    retained = {'date': date}
    if previous:
        old = previous.get('retained_today') or {}
        if old.get('date') == date:
            for key in ('high', 'low'):
                if number(old.get(key)) is not None: retained[key] = old[key]
        if 'forecast' in previous:
            try: previous_day = normalize(previous['forecast']).get(date, {})
            except (TypeError, ValueError, KeyError, IndexError): previous_day = {}
            for key, value in previous_day.items():
                if key in ('high', 'low') and number(value) is not None: retained[key] = value
    for key, value in normalize(data['forecast']).get(date, {}).items():
        if key in ('high', 'low') and number(value) is not None: retained[key] = value
    data['retained_today'] = retained


def condition(code):
    # JMA's full descriptions retain transitions and occasional precipitation.
    ja = JMA_CODES.get(str(code))
    if not ja: return ('—', '—', None)
    sun, cloud, rain, snow = (word in ja for word in ('晴', '曇', '雨', '雪'))
    if '雷' in ja:
        en, icon = 'Thunderstorms possible', 'thunderstorm'
    elif '霧' in ja:
        en, icon = 'Fog', 'fog'
    elif '大雨' in ja:
        en, icon = 'Heavy rain', 'heavy_rain'
    elif '大雪' in ja or '風雪強' in ja:
        en, icon = 'Heavy snow', 'heavy_snow'
    elif rain and snow:
        en, icon = 'Rain and snow', 'rain_snow'
    elif rain and sun:
        en, icon = 'Sun and rain', 'sun_rain'
    elif rain and cloud:
        en, icon = 'Cloud and rain', 'cloud_rain'
    elif snow and sun:
        en, icon = 'Sun and snow', 'sun_snow'
    elif snow and cloud:
        en, icon = 'Cloud and snow', 'cloud_snow'
    elif rain:
        en, icon = 'Rain', 'rain'
    elif snow:
        en, icon = 'Snow', 'snow'
    elif sun and cloud:
        en, icon = 'Sun and cloud', 'partly_cloudy'
    elif cloud:
        en, icon = 'Cloudy', 'cloudy'
    elif sun:
        en, icon = 'Sunny', 'sunny'
    else:
        return ('—', '—', None)
    return (ja, en, icon)


def read_live():
    forecast = fetch('forecast/data/forecast/130000.json')
    result = {'retrieved_at': datetime.now(JST).isoformat(), 'forecast': forecast, 'temperature': None}
    try:
        latest = datetime.fromisoformat(fetch('amedas/data/latest_time.txt', True)).astimezone(JST)
        obs = fetch('amedas/data/map/' + latest.strftime('%Y%m%d%H%M%S') + '.json')
        entry = obs.get('44132', {}).get('temp')
        if entry and len(entry) > 1 and entry[1] == 0 and datetime.now(JST) - latest < timedelta(hours=2):
            result['temperature'] = entry[0]
            result['observation_at'] = latest.isoformat()
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        logging.warning('AMeDAS observation unavailable: %s', exc)
    try:
        url = ('https://api.open-meteo.com/v1/forecast?latitude=35.6466&longitude=139.6532'
               '&daily=sunrise%2Csunset&forecast_days=1&timezone=Asia%2FTokyo')
        daily = json.loads(fetch_url(url))['daily']
        result['solar'] = {'date': daily['time'][0], 'sunrise': daily['sunrise'][0],
                           'sunset': daily['sunset'][0]}
    except (OSError, ValueError, KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        logging.warning('Sunrise and sunset unavailable: %s', exc)
    return result


def rounded(n):
    n = number(n)
    return '—' if n is None else str(int(Decimal(str(n)).quantize(Decimal('1'), rounding=ROUND_HALF_UP)))


def temp(n):
    s = rounded(n)
    return s if s == '—' else s + '°C'


def rain(n):
    s = rounded(n)
    return s if s == '—' else s + '%'


def update_status(updated, now, stale_after_hours):
    try:
        updated_at = datetime.fromisoformat(updated).astimezone(JST)
        age = now - updated_at
        return updated_at.strftime('%m/%d %H:%M'), age < timedelta(0) or age >= timedelta(hours=stale_after_hours)
    except (ValueError, TypeError):
        return '—', True


def font_path(candidates, base):
    for candidate in candidates:
        p = Path(candidate).expanduser()
        if not p.is_absolute(): p = base / p
        if p.is_file(): return str(p)
    raise FileNotFoundError('No configured font found: ' + ', '.join(candidates))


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
    bg = Image.open(path(background))
    # Keep the original file untouched; resample a working copy to the display size.
    image = bg.convert('RGBA').resize((800, 480), Image.Resampling.LANCZOS)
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
            return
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
    def draw_icon(icon, bounds, max_size=None):
        if not icon: return
        icon_path = path(config['icons']) / (icon+'.png')
        if not icon_path.exists(): return
        with Image.open(icon_path) as source:
            im = source.convert('RGBA')
            width, height = bounds[2]-bounds[0], bounds[3]-bounds[1]
            if max_size is not None: width, height = min(width, max_size), min(height, max_size)
            scale = min(width/im.width, height/im.height)
            im = im.resize((max(1, round(im.width*scale)), max(1, round(im.height*scale))), Image.Resampling.LANCZOS)
            overlay.alpha_composite(im, (int((bounds[0]+bounds[2]-im.width)/2), int((bounds[1]+bounds[3]-im.height)/2)))
    main_icon = 'moon_stars' if after_sunset(data.get('solar'), now) else current_icon
    draw_icon(main_icon, boxes['current_icon'])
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
    logging.basicConfig(level=logging.WARNING, format='%(asctime)s %(levelname)s %(message)s')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=str(Path(__file__).with_name('config.yaml')))
    parser.add_argument('--sample', help='Read normalized sample JSON instead of fetching JMA')
    parser.add_argument('--date', help='Override display date/time (ISO 8601, for offline development)')
    args = parser.parse_args()
    config_path = Path(args.config).resolve()
    base = config_path.parent
    config = yaml.safe_load(config_path.read_text(encoding='utf-8'))
    cache = base / config['cache']
    if args.sample:
        data = json.loads(Path(args.sample).read_text(encoding='utf-8'))
    else:
        previous = None
        if cache.exists():
            try: previous = json.loads(cache.read_text(encoding='utf-8'))
            except (OSError, ValueError): logging.warning('Could not read existing forecast cache')
        try:
            data = read_live()
            # Validate the forecast before replacing the last successful cache.
            normalize(data['forecast'])
            retain_today_temperatures(data, previous, datetime.now(JST).date())
            atomic(cache, lambda f: f.write(json.dumps(data, ensure_ascii=False).encode('utf-8')))
        except (OSError, ValueError, KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            logging.warning('JMA refresh failed: %s', exc)
            if previous is None: raise SystemExit('No cached forecast available; try --sample.') from exc
            data = previous
    now = datetime.fromisoformat(args.date) if args.date else datetime.now(JST)
    if now.tzinfo is None: now = now.replace(tzinfo=JST)
    now = now.astimezone(JST)
    output = Path(config['output'])
    if not output.is_absolute(): output = base / output
    image = render(config, base, data, now)
    atomic(output, lambda f: image.save(f, format='PNG'))
    print(output)

if __name__ == '__main__':
    main()
