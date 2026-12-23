"""Forecast age and footer status shared by logs and rendering."""
from datetime import datetime, timedelta

from weather_data import JST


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
