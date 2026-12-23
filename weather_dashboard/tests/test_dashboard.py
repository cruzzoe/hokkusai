import io
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
import sys
import types
import subprocess
import yaml
from PIL import Image, ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dashboard
import freshness
import renderer
import weather_data
import display
import moon_phase
import holidays

BASE = Path(__file__).resolve().parents[1]


def forecast(day, low=None, high=None):
    stamps, temps = [], []
    for hour, value in [(0, low), (9, high)]:
        if value is not None:
            stamps.append(f'{day}T{hour:02}:00:00+09:00')
            temps.append(str(value))
    return [{'timeSeries': [
        {'timeDefines': [f'{day}T00:00:00+09:00'], 'areas': [
            {'area': {'code': '130010'}, 'weatherCodes': ['100']}]},
        {'timeDefines': stamps, 'areas': [
        {'area': {'code': '44132'}, 'temps': temps}]}]}, {'timeSeries': []}]


class DashboardTests(unittest.TestCase):
    def test_holidays_cache_refresh_and_year_boundary(self):
        now = datetime.fromisoformat('2026-12-30T07:00:00+09:00')
        def response(url):
            year = int(url.rsplit('/', 1)[-1].split('.')[0])
            return json.dumps({'year': year, 'holidays': [{'date': f'{year}-01-01', 'name': {'ja': '元日'}}]})
        with tempfile.TemporaryDirectory() as directory, patch('holidays.fetch_url', side_effect=response) as fetch:
            cache = Path(directory) / 'holidays.json'
            result = holidays.get_holidays(cache, now, dashboard.atomic)
            self.assertEqual(result['2027-01-01'], '元日')
            self.assertEqual(fetch.call_count, 2)
            holidays.get_holidays(cache, now + timedelta(days=1), dashboard.atomic)
            self.assertEqual(fetch.call_count, 2)
            fetch.side_effect = URLError('offline')
            with self.assertLogs(level='WARNING'):
                result = holidays.get_holidays(cache, now + timedelta(days=8), dashboard.atomic)
            self.assertEqual(result['2027-01-01'], '元日')

    def test_holiday_seal_appears_only_on_forecast_holiday(self):
        config = yaml.safe_load((BASE / 'config.yaml').read_text())
        data = json.loads((BASE / 'sample.json').read_text())
        now = datetime.fromisoformat('2026-12-15T07:00:00+09:00')
        plain = dashboard.render(config, BASE, data, now)
        data['holidays'] = {'2026-12-16': '祝日'}
        marked = dashboard.render(config, BASE, data, now)
        diff = ImageChops.difference(plain, marked).getbbox()
        self.assertIsNotNone(diff)
        left, top, right, _ = config["background_layouts"]["pine_fuji.png"]["forecast_columns"][0]
        self.assertGreaterEqual(diff[0], left)
        self.assertLessEqual(diff[2], right)
        self.assertGreaterEqual(diff[1], top)
        self.assertLessEqual(diff[3], top + 24)
    def test_lunar_phases_follow_known_december_2026_dates(self):
        # Primary phases agree with the US Naval Observatory December 2026 table.
        for day, expected in [(1, 6), (9, 0), (13, 1), (17, 2), (20, 3), (24, 4), (27, 5), (30, 6)]:
            with self.subTest(day=day):
                self.assertEqual(moon_phase.phase_index(date(2026, 12, day)), expected)

    def test_moon_artwork_shows_waxing_and_waning_sides(self):
        with tempfile.TemporaryDirectory() as directory:
            frame = Path(directory) / 'frame.png'
            Image.new('RGBA', (400, 400)).save(frame)
            new = moon_phase.phase_icon(frame, 0)
            waxing = moon_phase.phase_icon(frame, 2)
            full = moon_phase.phase_icon(frame, 4)
            waning = moon_phase.phase_icon(frame, 6)
            waxing_crescent = moon_phase.phase_icon(frame, 1)
            waxing_gibbous = moon_phase.phase_icon(frame, 3)
            self.assertIsNone(new.getbbox())
            self.assertEqual(waxing.getpixel((150, 156))[3], 0)
            self.assertGreater(waxing.getpixel((250, 156))[3], 0)
            self.assertGreater(full.getpixel((150, 156))[3], 0)
            self.assertGreater(full.getpixel((250, 156))[3], 0)
            self.assertGreater(waning.getpixel((150, 156))[3], 0)
            self.assertEqual(waning.getpixel((250, 156))[3], 0)
            self.assertEqual(waxing_crescent.getpixel((200, 156))[3], 0)
            self.assertGreater(waxing_gibbous.getpixel((180, 156))[3], 0)

    def test_moon_phases_are_visible_over_night_sky(self):
        frame = BASE / 'icons' / 'moon_night_frame.png'
        new = moon_phase.phase_icon(frame, 0)
        self.assertIsNone(ImageChops.difference(new, Image.open(frame).convert('RGBA')).getbbox())
        for index in range(1, 8):
            moon = moon_phase.phase_icon(frame, index)
            # RGB comparison avoids the identical alpha channels hiding changes.
            self.assertIsNotNone(ImageChops.difference(new.convert('RGB'), moon.convert('RGB')).getbbox(), index)
    def test_normalize_representative_jma_forecast(self):
        short = {'timeSeries': [
            {'timeDefines': ['2026-12-15T00:00:00+09:00', '2026-12-15T06:00:00+09:00'],
             'areas': [{'area': {'code': '130010'}, 'weatherCodes': ['101', ''], 'pops': ['20', '60']}]},
            {'timeDefines': ['2026-12-15T00:00:00+09:00', '2026-12-15T09:00:00+09:00'],
             'areas': [{'area': {'code': '44132'}, 'temps': ['5', '14']}]},
        ]}
        weekly = {'timeSeries': [{'timeDefines': ['2026-12-15T00:00:00+09:00', '2026-12-16T00:00:00+09:00'],
            'areas': [{'area': {'code': '130010'}, 'weatherCodes': ['200', '300'], 'pops': ['10', '80']},
                      {'area': {'code': '44132'}, 'tempsMax': ['13', '10'], 'tempsMin': ['4', '3']}]}]}
        days = weather_data.normalize([short, weekly])
        self.assertEqual({k: days['2026-12-15'][k] for k in ('code', 'rain', 'high', 'low')},
                         {'code': '101', 'rain': 60, 'high': 14, 'low': 5})
        self.assertEqual({k: days['2026-12-16'][k] for k in ('code', 'rain', 'high', 'low')},
                         {'code': '300', 'rain': 80, 'high': 10, 'low': 3})

    def test_full_render_switches_main_icon_at_sunset(self):
        config = yaml.safe_load((BASE / 'config.yaml').read_text())
        data = json.loads((BASE / 'sample.json').read_text())
        # Keep all displayed values and freshness fixed while crossing sunset.
        with patch('renderer.after_sunset', return_value=False):
            day = dashboard.render(config, BASE, data, datetime.fromisoformat('2026-12-15T19:00:00+09:00'))
        night = dashboard.render(config, BASE, data, datetime.fromisoformat('2026-12-15T19:00:00+09:00'))
        self.assertEqual(night.size, (800, 480))
        self.assertEqual(night.mode, 'RGB')
        self.assertIsNotNone(ImageChops.difference(day, night).getbbox())
        self.assertIsNone(ImageChops.difference(day.crop((360, 70, 800, 480)), night.crop((360, 70, 800, 480))).getbbox())

    def test_render_logs_missing_icon(self):
        config = yaml.safe_load((BASE / 'config.yaml').read_text())
        data = json.loads((BASE / 'sample.json').read_text())
        with tempfile.TemporaryDirectory() as directory:
            config['icons'] = directory
            with self.assertLogs(level='WARNING') as logs:
                dashboard.render(config, BASE, data, datetime.fromisoformat('2026-12-15T07:00:00+09:00'))
            self.assertTrue(any('Dashboard icon missing:' in line for line in logs.output))

    def test_render_logs_text_that_cannot_fit(self):
        config = yaml.safe_load((BASE / 'config.yaml').read_text())
        data = json.loads((BASE / 'sample.json').read_text())
        config['layout']['temperature'] = [360, 76, 361, 77]
        with self.assertLogs(level='WARNING') as logs:
            dashboard.render(config, BASE, data, datetime.fromisoformat('2026-12-15T07:00:00+09:00'))
        self.assertTrue(any('Text cannot fit' in line and '12°C' in line for line in logs.output))

    def test_sample_cli_writes_real_png(self):
        config = yaml.safe_load((BASE / 'config.yaml').read_text())
        for key in ('background', 'icons'):
            config[key] = str((BASE / config[key]).resolve())
        config['condition_backgrounds'] = {k: str((BASE / v).resolve()) for k, v in config['condition_backgrounds'].items()}
        with tempfile.TemporaryDirectory() as directory:
            config['output'] = str(Path(directory) / 'output.png')
            config_path = Path(directory) / 'config.yaml'
            config_path.write_text(yaml.safe_dump(config))
            subprocess.run([sys.executable, str(BASE / 'dashboard.py'), '--config', str(config_path),
                            '--sample', str(BASE / 'sample.json'), '--date', '2026-12-15T07:00:00+09:00'],
                           check=True, capture_output=True, text=True)
            with Image.open(config['output']) as image:
                self.assertEqual((image.format, image.size), ('PNG', (800, 480)))

    def test_display_passes_rendered_image_to_inky(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            Image.new('RGB', (800, 480), 'white').save(base / 'dashboard.png')
            (base / 'config.yaml').write_text('output: dashboard.png\n')
            screen = unittest.mock.MagicMock()
            screen.resolution = (800, 480)
            inky = types.ModuleType('inky')
            inky_auto = types.ModuleType('inky.auto')
            inky_auto.auto = unittest.mock.Mock(return_value=screen)
            with patch.dict(sys.modules, {'inky': inky, 'inky.auto': inky_auto}), \
                 patch.object(sys, 'argv', ['display.py', '--config', str(base / 'config.yaml')]):
                display.main()
            self.assertEqual(screen.set_image.call_args.args[0].size, (800, 480))
            screen.show.assert_called_once_with()

    def test_retains_same_day_forecast_and_prefers_new_values(self):
        day = date(2026, 12, 15)
        old = {'forecast': forecast(day, 5, 14)}
        new = {'forecast': forecast(day, high=13)}
        weather_data.retain_today_temperatures(new, old, day)
        self.assertEqual(new['retained_today'], {'date': str(day), 'low': 5.0, 'high': 13.0})
        newer = {'forecast': forecast(day)}
        weather_data.retain_today_temperatures(newer, new, day)
        self.assertEqual(newer['retained_today']['high'], 13.0)
        self.assertEqual(newer['retained_today']['low'], 5.0)

    def test_does_not_keep_yesterdays_temperatures(self):
        day = date(2026, 12, 15)
        old = {'forecast': forecast(day, 5, 14), 'retained_today': {'date': str(day), 'high': 14, 'low': 5}}
        new = {'forecast': forecast(day + timedelta(days=1))}
        weather_data.retain_today_temperatures(new, old, day + timedelta(days=1))
        self.assertEqual(new['retained_today'], {'date': '2026-12-16'})

    def test_freshness_includes_date_and_marks_old_or_invalid(self):
        now = datetime.fromisoformat('2026-12-16T01:00:00+09:00')
        self.assertEqual(freshness.update_status('2026-12-15T23:00:00+09:00', now, 3), ('12/15 23:00', False))
        self.assertEqual(freshness.update_status('2026-12-15T20:00:00+09:00', now, 3), ('12/15 20:00', True))
        self.assertEqual(freshness.update_status(None, now, 3), ('—', True))

    @patch('weather_data.time.sleep')
    @patch('weather_data.urlopen')
    def test_network_retries_and_succeeds(self, opener, sleep):
        response = unittest.mock.MagicMock()
        response.__enter__.return_value.read.return_value = b'ok'
        opener.side_effect = [URLError('offline'), response]
        self.assertEqual(weather_data.fetch_url('https://example.invalid'), 'ok')
        self.assertEqual(opener.call_count, 2)
        sleep.assert_called_once_with(2)

    @patch('weather_data.time.sleep')
    @patch('weather_data.urlopen')
    def test_network_retries_are_bounded(self, opener, sleep):
        opener.side_effect = URLError('offline')
        with self.assertRaises(URLError): weather_data.fetch_url('https://example.invalid')
        self.assertEqual(opener.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    @patch('weather_data.time.sleep')
    @patch('weather_data.urlopen')
    def test_client_errors_are_not_retried(self, opener, sleep):
        opener.side_effect = HTTPError('https://example.invalid', 404, 'missing', {}, io.BytesIO())
        with self.assertRaises(HTTPError): weather_data.fetch_url('https://example.invalid')
        self.assertEqual(opener.call_count, 1)
        sleep.assert_not_called()

    def test_jma_codes_and_unknown(self):
        self.assertEqual(weather_data.condition('400')[2], 'snow_ukiyoe')
        for code, icon in [('102', 'sun_rain_combined'), ('104', 'sun_snow_combined'), ('203', 'cloud_rain_combined'), ('204', 'cloud_snow_combined'), ('304', 'rain_snow_combined'), ('306', 'heavy_rain_ukiyoe'), ('405', 'heavy_snow_ukiyoe'), ('350', 'thunderstorm_ukiyoe'), ('999', None)]:
            self.assertEqual(weather_data.condition(code)[2], icon)

    def test_all_forecast_icons_exist(self):
        for code in weather_data.JMA_CODES:
            icon = weather_data.condition(code)[2]
            if icon:
                self.assertTrue((BASE / 'icons' / (icon + '.png')).is_file(), (code, icon))

    def test_background_follows_forecast_condition(self):
        config = {'background': 'default.png', 'condition_backgrounds': {
            'sunny': 'red-fuji.png', 'partly_cloudy': 'red-fuji.png'}}
        for code in ('100', '101'):
            self.assertEqual(renderer.background_for_condition(config, weather_data.condition(code)[2]), 'red-fuji.png')
        for code in ('300', '999'):
            self.assertEqual(renderer.background_for_condition(config, weather_data.condition(code)[2]), 'default.png')

    def test_setagaya_solar_times_in_tokyo(self):
        for month, dawn, dusk in [(6, 4, 19), (12, 6, 16)]:
            day = date(2026, month, 21)
            solar = weather_data.solar_times(day)
            self.assertEqual(solar['date'], day.isoformat())
            for key, hour in [('sunrise', dawn), ('sunset', dusk)]:
                event = datetime.fromisoformat(solar[key])
                self.assertEqual(event.utcoffset(), timedelta(hours=9))
                self.assertEqual(event.date(), day)
                self.assertEqual(event.hour, hour)
            sunset = datetime.fromisoformat(solar['sunset'])
            self.assertTrue(renderer.after_sunset(solar, sunset))
            self.assertFalse(renderer.after_sunset(solar, sunset - timedelta(minutes=1)))

    def test_solar_failure_leaves_weather_icon_available(self):
        with patch('astral.sun.sunrise', side_effect=ValueError('unavailable')), self.assertLogs():
            solar = weather_data.solar_times(date(2026, 12, 15))
        self.assertEqual(solar, {})
        self.assertFalse(renderer.after_sunset(solar, datetime.now(weather_data.JST)))

    def test_after_sunset_requires_valid_todays_sunset(self):
        solar = {'date': '2026-12-15', 'sunset': '2026-12-15T16:30'}
        self.assertFalse(renderer.after_sunset(solar, datetime.fromisoformat('2026-12-15T16:29:00+09:00')))
        self.assertTrue(renderer.after_sunset(solar, datetime.fromisoformat('2026-12-15T16:30:00+09:00')))
        self.assertFalse(renderer.after_sunset(solar, datetime.fromisoformat('2026-12-16T01:00:00+09:00')))
        self.assertFalse(renderer.after_sunset({'date': '2026-12-15', 'sunset': 'bad'}, datetime.fromisoformat('2026-12-15T19:00:00+09:00')))

    def test_invalid_refresh_preserves_cache_and_logs_stale(self):
        today = datetime.now(weather_data.JST).date()
        wrong_area = forecast(today)
        wrong_area[0]['timeSeries'][0]['areas'][0]['area']['code'] = '999999'
        cached = {'forecast': forecast(today), 'retrieved_at': '2026-12-15T07:00:00+09:00'}
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            cache = base / 'cache.json'
            cache.write_text(json.dumps(cached))
            config = base / 'config.yaml'
            config.write_text('cache: cache.json\noutput: output.png\n')
            for payload in ([{}, {}], [None, {}], wrong_area, forecast(today - timedelta(days=1))):
                with self.subTest(payload=payload), patch.object(sys, 'argv', [
                        'dashboard.py', '--config', str(config), '--date', '2026-12-15T10:00:00+09:00']), \
                     patch('dashboard.read_live', return_value={'forecast': payload}), \
                     patch('dashboard.holidays.get_holidays', return_value={}), \
                     patch('dashboard.render', return_value=Image.new('RGB', (800, 480))) as render, \
                     self.assertLogs(level='INFO') as logs:
                    dashboard.main()
                    self.assertEqual(cache.read_text(), json.dumps(cached))
                    self.assertEqual(render.call_args.args[2]['forecast'], cached['forecast'])
                    self.assertIn('source=cache status=STALE reason=expired', ' '.join(logs.output))

    def test_bad_cache_and_network_failure_preserve_png(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            config = base / 'config.yaml'
            config.write_text('cache: cache.json\noutput: output.png\n')
            (base / 'cache.json').write_text('{"forecast": [null, {}]}')
            output = base / 'output.png'
            output.write_bytes(b'previous')
            with patch.object(sys, 'argv', ['dashboard.py', '--config', str(config)]), \
                 patch('dashboard.read_live', side_effect=URLError('offline')), \
                 self.assertRaisesRegex(SystemExit, 'No cached forecast'):
                dashboard.main()
            self.assertEqual(output.read_bytes(), b'previous')

    def test_optional_bad_responses_do_not_lose_forecast(self):
        payload = forecast(date(2026, 12, 15))
        with patch('weather_data.fetch', side_effect=[payload, '2026-12-15T07:00:00+09:00', None]), \
             patch('weather_data.fetch_url') as request:
            result = weather_data.read_live()
            request.assert_not_called()
        self.assertEqual(result['forecast'], payload)
        self.assertIsNone(result['temperature'])
        self.assertNotIn('solar', result)

    def test_cache_write_error_keeps_live_data(self):
        now = datetime.now(weather_data.JST)
        data = {'retrieved_at': now.isoformat(), 'forecast': forecast(now.date())}
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'config.yaml'
            config.write_text('cache: cache.json\noutput: output.png\n')
            with patch.object(sys, 'argv', ['dashboard.py', '--config', str(config)]), \
                 patch('dashboard.read_live', return_value=data), \
                 patch('dashboard.holidays.get_holidays', return_value={}), \
                 patch('forecast_cache.atomic', side_effect=OSError('disk full')), \
                 patch('dashboard.render') as render, self.assertLogs(level='INFO') as logs:
                dashboard.main()
            self.assertIs(render.call_args.args[2], data)
            self.assertIn('source=live status=Updated', ' '.join(logs.output))
            self.assertIn('disk full', ' '.join(logs.output))

    def test_failed_refresh_uses_cached_data(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            cached = {'forecast': forecast(date(2026, 12, 15)), 'retrieved_at': '2026-12-15T07:00:00+09:00'}
            (base / 'cache.json').write_text(json.dumps(cached))
            (base / 'config.yaml').write_text('cache: cache.json\noutput: output.png\n')
            with patch.object(sys, 'argv', ['dashboard.py', '--config', str(base / 'config.yaml')]), \
                 patch('dashboard.read_live', side_effect=URLError('offline')), \
                 patch('dashboard.holidays.get_holidays', return_value={}), \
                 patch('dashboard.render') as render, patch('dashboard.atomic'):
                dashboard.main()
            rendered = render.call_args.args[2]
            day = render.call_args.args[3].date()
            self.assertEqual(rendered, {**cached, 'holidays': {}, 'solar': weather_data.solar_times(day)})

    def test_live_render_time_is_after_forecast_retrieval(self):
        start = datetime.fromisoformat('2026-12-15T07:00:00+09:00')
        retrieved = start + timedelta(seconds=5)
        finished = start + timedelta(seconds=10)
        data = {'forecast': forecast(start.date()), 'retrieved_at': retrieved.isoformat()}
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'config.yaml'
            config.write_text('cache: cache.json\noutput: output.png\n')
            with patch.object(sys, 'argv', ['dashboard.py', '--config', str(config)]), \
                 patch('dashboard.datetime', wraps=datetime) as clock, \
                 patch('dashboard.read_live', return_value=data), \
                 patch('dashboard.holidays.get_holidays', return_value={}), \
                 patch('dashboard.render') as render, patch('dashboard.atomic'):
                clock.now.side_effect = [start, retrieved, finished]
                dashboard.main()
            render_time = render.call_args.args[3]
            self.assertEqual(render_time, finished)
            self.assertFalse(freshness.update_status(data['retrieved_at'], render_time, 3)[1])


if __name__ == '__main__':
    unittest.main()
