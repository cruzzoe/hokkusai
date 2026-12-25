"""Optional Setagaya hourly rain and temperatures from Open-Meteo's JMA models."""
import json
import logging
import math
from datetime import datetime, timedelta
from http.client import HTTPException
from urllib.request import urlopen

from forecast_cache import atomic
from weather_data import JST

# Include midnight after the fifth day. Rain totals describe the preceding hour.
URL = ('https://api.open-meteo.com/v1/jma?latitude=35.6466&longitude=139.6532'
       '&hourly=rain,temperature_2m&timezone=Asia%2FTokyo&forecast_days=6')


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


def temperature_ranges(payload, now):
    """Only use complete Tokyo days, including hours already past today."""
    if payload['hourly_units']['temperature_2m'] != '°C' or payload['utc_offset_seconds'] != 32400:
        return {}
    times = payload['hourly']['time']
    values = payload['hourly']['temperature_2m']
    if not isinstance(times, list) or not isinstance(values, list) or len(times) != len(values):
        return {}
    days = {}
    for stamp, value in zip(times, values):
        if type(value) not in (int, float) or not math.isfinite(value):
            continue
        instant = datetime.fromisoformat(stamp)
        if instant.tzinfo is None:
            instant = instant.replace(tzinfo=JST)
        instant = instant.astimezone(JST)
        if 0 <= (instant.date() - now.date()).days < 5:
            days.setdefault(instant.date().isoformat(), {})[instant.hour] = value
    return {day: {'high': max(hours.values()), 'low': min(hours.values())}
            for day, hours in days.items() if len(hours) == 24}


def summarize(payload, now):
    result = {}
    for key, calculate in [('rain_peaks', peaks), ('temperature_ranges', temperature_ranges)]:
        try:
            values = calculate(payload, now)
            if values:
                result[key] = values
        except (TypeError, ValueError, KeyError, OverflowError) as exc:
            logging.warning('Invalid %s: %s', key, exc)
    if not result:
        raise ValueError('No usable hourly data')
    return result


def get_hourly(path, now):
    errors = (OSError, HTTPException, ValueError, TypeError, KeyError, OverflowError)
    try:
        with urlopen(URL, timeout=6) as response:
            payload = json.load(response)
        result = summarize(payload, now)
    except errors as exc:
        logging.warning('Hourly forecast unavailable: %s', exc)
        try:
            cache = json.loads(path.read_text())
            age = now - datetime.fromisoformat(cache['retrieved_at'])
            if timedelta(0) <= age < timedelta(hours=6):
                logging.info('Using cached hourly forecast age=%s', age)
                return summarize(cache['payload'], now)
        except errors as error:
            logging.warning('Hourly cache unavailable: %s', error)
        return {}

    try:
        body = json.dumps({'retrieved_at': now.isoformat(), 'payload': payload}).encode()
        atomic(path, lambda stream: stream.write(body))
    except OSError as exc:
        logging.warning('Could not save hourly cache: %s', exc)
    logging.info('Hourly forecast summary %s', result)
    return result
