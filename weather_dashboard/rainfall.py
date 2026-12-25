"""Optional Setagaya hourly rain from Open-Meteo's JMA models."""
import json
import logging
import math
from datetime import datetime, timedelta
from http.client import HTTPException
from urllib.request import urlopen

from forecast_cache import atomic
from weather_data import JST

# Include midnight after the fifth day. Values describe the preceding hour.
URL = ('https://api.open-meteo.com/v1/jma?latitude=35.6466&longitude=139.6532'
       '&hourly=rain&timezone=Asia%2FTokyo&forecast_days=6')


def hourly_rain(payload):
    if payload['hourly_units']['rain'] != 'mm' or payload['utc_offset_seconds'] != 32400:
        raise ValueError('unexpected rain units or timezone')
    times = payload['hourly']['time']
    values = payload['hourly']['rain']
    if not isinstance(times, list) or not isinstance(values, list) or len(times) != len(values):
        raise ValueError('invalid hourly arrays')
    hours = {}
    for stamp, amount in zip(times, values):
        end = datetime.fromisoformat(stamp)
        if end.tzinfo is None:
            end = end.replace(tzinfo=JST)
        if amount is None:
            continue
        if type(amount) not in (float, int) or not math.isfinite(amount) or amount < 0:
            raise ValueError('invalid rainfall')
        hours[end.astimezone(JST)] = amount
    return hours


def peaks(payload, now):
    result = {}
    for end, amount in hourly_rain(payload).items():
        if end <= now:
            continue
        day = (end - timedelta(hours=1)).date()
        if 0 <= (day - now.date()).days < 5:
            key = day.isoformat()
            result[key] = max(result.get(key, 0), amount)
    if not result:
        raise ValueError('no remaining hourly forecasts')
    return result


def get_peaks(path, now):
    errors = (OSError, HTTPException, ValueError, TypeError, KeyError, OverflowError)
    try:
        with urlopen(URL, timeout=6) as response:
            payload = json.load(response)
        result = peaks(payload, now)
    except errors as exc:
        logging.warning('Hourly rain unavailable: %s', exc)
        try:
            cache = json.loads(path.read_text())
            age = now - datetime.fromisoformat(cache['retrieved_at'])
            if timedelta(0) <= age < timedelta(hours=6):
                logging.info('Using cached rainfall age=%s', age)
                return peaks(cache['payload'], now)
        except errors as error:
            logging.warning('Rain cache unavailable: %s', error)
        return {}

    try:
        body = json.dumps({'retrieved_at': now.isoformat(), 'payload': payload}).encode()
        atomic(path, lambda stream: stream.write(body))
    except OSError as exc:
        logging.warning('Could not save rainfall cache: %s', exc)
    logging.info('Peak hourly rain (mm) %s', result)
    return result
