import io
import json
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest

import rainfall
from rain_icons import SPRITES, intensity, rain_icon

NOW = datetime(2026, 12, 25, 15, 30, tzinfo=rainfall.JST)
ICONS = Path(__file__).resolve().parents[1] / 'icons'
PAYLOAD = {
    'hourly_units': {'rain': 'mm'}, 'utc_offset_seconds': 32400,
    'hourly': {
        'time': ['2026-12-25T15:00', '2026-12-25T16:00', '2026-12-26T00:00',
                 '2026-12-26T01:00', '2026-12-26T02:00'],
        'rain': [40, 6.7, 4, None, 0.2],
    },
}


@pytest.mark.parametrize('amount,level', [
    (None, None), (0, None), (0.1, 'light'), (2.49, 'light'),
    (2.5, 'moderate'), (9.99, 'moderate'), (10, 'heavy'), (60, 'heavy'),
])
def test_thresholds(amount, level):
    assert intensity(amount) == level


def test_remaining_hours_and_midnight():
    assert rainfall.peaks(PAYLOAD, NOW) == {'2026-12-25': 6.7, '2026-12-26': 0.2}
    assert rainfall.peaks(PAYLOAD, NOW.replace(hour=16))['2026-12-25'] == 4
    assert rainfall.peaks(PAYLOAD, NOW.replace(hour=0))['2026-12-25'] == 40


def test_cache_recalculates_then_expires(tmp_path):
    path = tmp_path / 'rain.json'
    with patch('rainfall.urlopen', return_value=io.BytesIO(json.dumps(PAYLOAD).encode())):
        assert rainfall.get_hourly(path, NOW)['rain_peaks']['2026-12-25'] == 6.7
    with patch('rainfall.urlopen', side_effect=TimeoutError):
        assert rainfall.get_hourly(path, NOW + timedelta(hours=1))['rain_peaks']['2026-12-25'] == 4
        assert rainfall.get_hourly(path, NOW + timedelta(hours=6)) == {}
        assert rainfall.get_hourly(path, NOW - timedelta(hours=1)) == {}


@pytest.mark.parametrize('bad', [None, '1.5', -1, float('nan'), float('inf')])
def test_unusable_data_preserves_cache(tmp_path, bad):
    path = tmp_path / 'rain.json'
    path.write_text('original')
    payload = dict(PAYLOAD, hourly={'time': ['2026-12-25T16:00'], 'rain': [bad]})
    with patch('rainfall.urlopen', return_value=io.BytesIO(json.dumps(payload).encode())):
        assert rainfall.get_hourly(path, NOW) == {}
    assert path.read_text() == 'original'


@pytest.mark.parametrize('icon', SPRITES)
def test_rain_density_increases_at_forecast_size(icon):
    counts = []
    for amount in (1, 5, 15):
        image = rain_icon(ICONS, icon, '雨', amount)
        image.thumbnail((64, 50))
        counts.append(sum(image.getchannel('A').histogram()[128:]))
    assert counts[0] < counts[1] < counts[2]


def test_original_icon_fallback(tmp_path):
    assert rain_icon(ICONS, 'thunderstorm_ukiyoe', '雪で雷を伴う', 17) is None
    assert rain_icon(ICONS, 'rain', '雨', None) is None
    assert rain_icon(tmp_path, 'rain', '雨', 17) is None


@pytest.mark.parametrize('icon,description,peak,expected', [
    ('rain', 'Rain', 0.5, 'Light Rain'),
    ('cloud_rain_combined', 'Cloud and rain', 2.5, 'Moderate Rain'),
    ('sun_rain_combined', 'Sun and rain', 10, 'Heavy Rain'),
    ('rain', 'Rain', None, 'Rain'),
    ('cloud_rain_combined', 'Cloud and rain', 0, 'Cloud and rain'),
    ('heavy_rain_ukiyoe', 'Heavy rain', 1, 'Heavy Rain'),
    ('thunderstorm_ukiyoe', 'Thunderstorms possible', 5, 'Thunderstorms possible'),
    ('rain_snow_combined', 'Rain and snow', 5, 'Rain and snow'),
    ('sunny', 'Sunny', 2, 'Sunny'),
])
def test_english_forecast(icon, description, peak, expected):
    from renderer import english_forecast
    assert english_forecast(icon, description, peak) == expected


def test_full_day_temperatures_and_remaining_rain_share_one_request(tmp_path):
    start = NOW.replace(hour=0, minute=0)
    payload = {
        'utc_offset_seconds': 32400,
        'hourly_units': {'temperature_2m': '°C', 'rain': 'mm'},
        'hourly': {
            'time': [(start + timedelta(hours=i)).isoformat() for i in range(48)],
            'temperature_2m': [7.2] + [6] * 22 + [4.4] + [-2] + [8] * 23,
            'rain': [30] + [0] * 22 + [2] + [5] + [0] * 23,
        },
    }
    path = tmp_path / 'hourly.json'
    with patch('rainfall.urlopen', return_value=io.BytesIO(json.dumps(payload).encode())) as fetch:
        result = rainfall.get_hourly(path, NOW)
        fetch.assert_called_once()
    assert result['temperature_ranges'] == {
        '2026-12-25': {'high': 7.2, 'low': 4.4},
        '2026-12-26': {'high': 8, 'low': -2},
    }
    assert result['rain_peaks']['2026-12-25'] == 5
    with patch('rainfall.urlopen', side_effect=TimeoutError):
        assert rainfall.get_hourly(path, NOW) == result
    payload['hourly']['temperature_2m'][2] = None
    assert '2026-12-25' not in rainfall.temperature_ranges(payload, NOW)
    assert '2026-12-26' in rainfall.temperature_ranges(payload, NOW)


def test_temperature_source_and_inverted_fallback():
    from renderer import display_days
    key = NOW.date().isoformat()
    data = {'days': {key: {'high': 6, 'low': 9}, '2026-12-26': {'low': 3, 'high': 8}}}
    fallback = display_days(data, NOW)
    assert fallback[key] == {'high': None, 'low': None}
    assert fallback['2026-12-26'] == {'low': 3, 'high': 8}
    data['temperature_ranges'] = {key: {'high': 7, 'low': 4}}
    assert display_days(data, NOW)[key] == {'high': 7, 'low': 4}
    assert data['days'][key] == {'high': 6, 'low': 9}
