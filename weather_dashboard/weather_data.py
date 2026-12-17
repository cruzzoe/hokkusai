"""Fetch and interpret JMA forecasts and related weather observations."""
import json
import logging
from pathlib import Path
import time
from datetime import datetime, timedelta
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

JST = ZoneInfo('Asia/Tokyo')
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
        en, icon = 'Thunderstorms possible', 'thunderstorm_ukiyoe'
    elif '霧' in ja:
        en, icon = 'Fog', 'fog'
    elif '大雨' in ja:
        en, icon = 'Heavy rain', 'heavy_rain_ukiyoe'
    elif '大雪' in ja or '風雪強' in ja:
        en, icon = 'Heavy snow', 'heavy_snow_ukiyoe'
    elif rain and snow:
        en, icon = 'Rain and snow', 'rain_snow_combined'
    elif rain and sun:
        en, icon = 'Sun and rain', 'sun_rain_combined'
    elif rain and cloud:
        en, icon = 'Cloud and rain', 'cloud_rain_combined'
    elif snow and sun:
        en, icon = 'Sun and snow', 'sun_snow_combined'
    elif snow and cloud:
        en, icon = 'Cloud and snow', 'cloud_snow_combined'
    elif rain:
        en, icon = 'Rain', 'rain'
    elif snow:
        en, icon = 'Snow', 'snow_ukiyoe'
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


