#!/usr/bin/env python3
"""Compose an 800x480 weather display from a supplied template and JMA data."""
import argparse
import json
import logging
import time
from pathlib import Path
from datetime import datetime

import holidays
import rainfall
from dashboard_config import load_config, resolve_path
from forecast_cache import atomic, load_forecast, save_forecast
from freshness import freshness
from renderer import render
from weather_data import JST, read_live, retain_today_temperatures, solar_times, validate_forecast


def refresh(cache):
    previous = load_forecast(cache)
    try:
        data = read_live()
        today = datetime.now(JST).date()
        validate_forecast(data['forecast'], today)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        logging.warning('JMA refresh failed: %s', exc)
        if previous is None:
            raise SystemExit('No cached forecast available; try --sample.') from exc
        return previous, 'cache'

    retain_today_temperatures(data, previous, today)
    save_forecast(cache, data)
    return data, 'live'


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=str(Path(__file__).with_name('config.yaml')))
    parser.add_argument('--sample', help='Read normalized sample JSON instead of fetching JMA')
    parser.add_argument('--date', help='Override display date/time (ISO 8601, for offline development)')
    args = parser.parse_args()
    started = time.monotonic()
    logging.info('Refresh started')
    base, config = load_config(args.config)
    now = datetime.fromisoformat(args.date) if args.date else datetime.now(JST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=JST)
    now = now.astimezone(JST)
    if args.sample:
        source = 'sample'
        data = json.loads(Path(args.sample).read_text(encoding='utf-8'))
    else:
        data, source = refresh(resolve_path(base, config['cache']))
        holiday_path = resolve_path(base, config.get('holiday_cache', 'holiday-cache.json'))
        data['holidays'] = holidays.get_holidays(holiday_path, now, atomic)
        if config.get('rain_cache'):
            rain_path = resolve_path(base, config['rain_cache'])
            data['rain_peaks'] = rainfall.get_peaks(rain_path, datetime.now(JST))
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
    output = resolve_path(base, config['output'])
    image = render(config, base, data, now)
    atomic(output, lambda f: image.save(f, format='PNG'))
    logging.info('PNG saved path=%s elapsed=%.2fs', output, time.monotonic() - started)
    print(output)


if __name__ == '__main__':
    main()
