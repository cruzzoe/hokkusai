"""Download and cache Japanese public holiday dates by year."""
import json
import logging
from datetime import date, datetime, timedelta

from weather_data import fetch_url

URL = 'https://marubox.jp/holidays/jp/{}.json'
REFRESH_INTERVAL = timedelta(days=7)


def get_holidays(cache_path, now, atomic_write):
    try:
        cache = json.loads(cache_path.read_text(encoding='utf-8'))
        if not isinstance(cache, dict):
            raise ValueError('invalid cache')
    except (OSError, ValueError):
        cache = {}
    years = {now.year, (now.date() + timedelta(days=4)).year}
    result = {}
    changed = False
    for year in sorted(years):
        key = str(year)
        entry = cache.get(key, {})
        if not isinstance(entry, dict):
            entry = {}
        try:
            fetched = datetime.fromisoformat(entry['fetched_at'])
            age = now - fetched
            fresh = timedelta(0) <= age < REFRESH_INTERVAL and isinstance(entry.get('dates'), dict)
        except (KeyError, TypeError, ValueError):
            fresh = False
        if not fresh:
            try:
                payload = json.loads(fetch_url(URL.format(year)))
                if payload['year'] != year or not isinstance(payload['holidays'], list):
                    raise ValueError('unexpected holiday response')
                dates = {}
                for item in payload['holidays']:
                    day = date.fromisoformat(item['date'])
                    if day.year != year or not isinstance(item['name']['ja'], str):
                        raise ValueError('invalid holiday entry')
                    dates[day.isoformat()] = item['name']['ja']
                if not dates:
                    raise ValueError('empty holiday response')
                entry = {'fetched_at': now.isoformat(), 'dates': dates}
                cache[key] = entry
                changed = True
            except (OSError, ValueError, KeyError, TypeError) as exc:
                logging.warning('Holiday data unavailable for %s: %s', year, exc)
        if isinstance(entry.get('dates'), dict):
            result.update(entry['dates'])
    if changed:
        try:
            atomic_write(cache_path, lambda f: f.write(json.dumps(cache, ensure_ascii=False).encode('utf-8')))
        except OSError as exc:
            logging.warning('Could not save holiday cache: %s', exc)
    return result
