import io
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dashboard


def forecast(day, low=None, high=None):
    stamps, temps = [], []
    for hour, value in [(0, low), (9, high)]:
        if value is not None:
            stamps.append(f'{day}T{hour:02}:00:00+09:00')
            temps.append(str(value))
    return [{'timeSeries': [{'timeDefines': stamps, 'areas': [
        {'area': {'code': '44132'}, 'temps': temps}]}]}, {'timeSeries': []}]


class DashboardTests(unittest.TestCase):
    def test_retains_same_day_forecast_and_prefers_new_values(self):
        day = date(2026, 12, 15)
        old = {'forecast': forecast(day, 5, 14)}
        new = {'forecast': forecast(day, high=13)}
        dashboard.retain_today_temperatures(new, old, day)
        self.assertEqual(new['retained_today'], {'date': str(day), 'low': 5.0, 'high': 13.0})
        newer = {'forecast': forecast(day)}
        dashboard.retain_today_temperatures(newer, new, day)
        self.assertEqual(newer['retained_today']['high'], 13.0)
        self.assertEqual(newer['retained_today']['low'], 5.0)

    def test_does_not_keep_yesterdays_temperatures(self):
        day = date(2026, 12, 15)
        old = {'forecast': forecast(day, 5, 14), 'retained_today': {'date': str(day), 'high': 14, 'low': 5}}
        new = {'forecast': forecast(day + timedelta(days=1))}
        dashboard.retain_today_temperatures(new, old, day + timedelta(days=1))
        self.assertEqual(new['retained_today'], {'date': '2026-12-16'})

    def test_freshness_includes_date_and_marks_old_or_invalid(self):
        now = datetime.fromisoformat('2026-12-16T01:00:00+09:00')
        self.assertEqual(dashboard.update_status('2026-12-15T23:00:00+09:00', now, 3), ('12/15 23:00', False))
        self.assertEqual(dashboard.update_status('2026-12-15T20:00:00+09:00', now, 3), ('12/15 20:00', True))
        self.assertEqual(dashboard.update_status(None, now, 3), ('—', True))

    @patch('dashboard.time.sleep')
    @patch('dashboard.urlopen')
    def test_network_retries_and_succeeds(self, opener, sleep):
        response = unittest.mock.MagicMock()
        response.__enter__.return_value.read.return_value = b'ok'
        opener.side_effect = [URLError('offline'), response]
        self.assertEqual(dashboard.fetch_url('https://example.invalid'), 'ok')
        self.assertEqual(opener.call_count, 2)
        sleep.assert_called_once_with(2)

    @patch('dashboard.time.sleep')
    @patch('dashboard.urlopen')
    def test_network_retries_are_bounded(self, opener, sleep):
        opener.side_effect = URLError('offline')
        with self.assertRaises(URLError): dashboard.fetch_url('https://example.invalid')
        self.assertEqual(opener.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    @patch('dashboard.time.sleep')
    @patch('dashboard.urlopen')
    def test_client_errors_are_not_retried(self, opener, sleep):
        opener.side_effect = HTTPError('https://example.invalid', 404, 'missing', {}, io.BytesIO())
        with self.assertRaises(HTTPError): dashboard.fetch_url('https://example.invalid')
        self.assertEqual(opener.call_count, 1)
        sleep.assert_not_called()

    def test_jma_codes_and_unknown(self):
        for code, icon in [('102', 'sun_rain'), ('203', 'cloud_rain'), ('304', 'rain_snow'), ('306', 'heavy_rain'), ('405', 'heavy_snow'), ('350', 'thunderstorm'), ('999', None)]:
            self.assertEqual(dashboard.condition(code)[2], icon)

    def test_background_follows_forecast_condition(self):
        config = {'background': 'default.png', 'condition_backgrounds': {
            'sunny': 'red-fuji.png', 'partly_cloudy': 'red-fuji.png'}}
        for code in ('100', '101'):
            self.assertEqual(dashboard.background_for_condition(config, dashboard.condition(code)[2]), 'red-fuji.png')
        for code in ('300', '999'):
            self.assertEqual(dashboard.background_for_condition(config, dashboard.condition(code)[2]), 'default.png')

    def test_after_sunset_requires_valid_todays_sunset(self):
        solar = {'date': '2026-12-15', 'sunset': '2026-12-15T16:30'}
        self.assertFalse(dashboard.after_sunset(solar, datetime.fromisoformat('2026-12-15T16:29:00+09:00')))
        self.assertTrue(dashboard.after_sunset(solar, datetime.fromisoformat('2026-12-15T16:30:00+09:00')))
        self.assertFalse(dashboard.after_sunset(solar, datetime.fromisoformat('2026-12-16T01:00:00+09:00')))
        self.assertFalse(dashboard.after_sunset({'date': '2026-12-15', 'sunset': 'bad'}, datetime.fromisoformat('2026-12-15T19:00:00+09:00')))

    def test_failed_refresh_uses_cached_data(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            cached = {'forecast': forecast(date(2026, 12, 15)), 'retrieved_at': '2026-12-15T07:00:00+09:00'}
            (base / 'cache.json').write_text(json.dumps(cached))
            (base / 'config.yaml').write_text('cache: cache.json\noutput: output.png\n')
            with patch.object(sys, 'argv', ['dashboard.py', '--config', str(base / 'config.yaml')]), \
                 patch('dashboard.read_live', side_effect=URLError('offline')), \
                 patch('dashboard.render') as render, patch('dashboard.atomic'):
                dashboard.main()
            self.assertEqual(render.call_args.args[2], cached)


if __name__ == '__main__':
    unittest.main()
