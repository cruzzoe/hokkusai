import io
import json
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, MagicMock, patch
from urllib.error import HTTPError, URLError
import sys
import types
import subprocess
import yaml
from PIL import Image, ImageChops

import dashboard
import freshness
import renderer
import weather_data
import display
import moon_phase
import holidays
import pytest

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


class TestDashboard:
    def test_holidays_cache_refresh_and_year_boundary(self, caplog):
        now = datetime.fromisoformat('2026-12-30T07:00:00+09:00')
        def response(url):
            year = int(url.rsplit('/', 1)[-1].split('.')[0])
            return json.dumps({'year': year, 'holidays': [{'date': f'{year}-01-01', 'name': {'ja': '元日'}}]})
        with tempfile.TemporaryDirectory() as directory, patch('holidays.fetch_url', side_effect=response) as fetch:
            cache = Path(directory) / 'holidays.json'
            result = holidays.get_holidays(cache, now, dashboard.atomic)
            assert result['2027-01-01'] == '元日'
            assert fetch.call_count == 2
            holidays.get_holidays(cache, now + timedelta(days=1), dashboard.atomic)
            assert fetch.call_count == 2
            fetch.side_effect = URLError('offline')
            result = holidays.get_holidays(cache, now + timedelta(days=8), dashboard.atomic)
            assert 'Holiday data unavailable' in caplog.text
            assert result['2027-01-01'] == '元日'

    def test_holiday_seal_appears_only_on_forecast_holiday(self):
        config = yaml.safe_load((BASE / 'config.yaml').read_text())
        data = json.loads((BASE / 'sample.json').read_text())
        now = datetime.fromisoformat('2026-12-15T07:00:00+09:00')
        plain = dashboard.render(config, BASE, data, now)
        data['holidays'] = {'2026-12-16': '祝日'}
        marked = dashboard.render(config, BASE, data, now)
        diff = ImageChops.difference(plain, marked).getbbox()
        assert diff is not None
        left, top, right, _ = config["background_layouts"]["pine_fuji.png"]["forecast_columns"][0]
        assert diff[0] >= left
        assert diff[2] <= right
        assert diff[1] >= top
        assert diff[3] <= top + 24
        # Primary phases agree with the US Naval Observatory December 2026 table.
    @pytest.mark.parametrize("day,expected", [(1, 6), (9, 0), (13, 1), (17, 2), (20, 3), (24, 4), (27, 5), (30, 6)])
    def test_lunar_phases_follow_known_december_2026_dates(self, day, expected):
        assert moon_phase.phase_index(date(2026, 12, day)) == expected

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
            assert new.getbbox() is None
            assert waxing.getpixel((150, 156))[3] == 0
            assert waxing.getpixel((250, 156))[3] > 0
            assert full.getpixel((150, 156))[3] > 0
            assert full.getpixel((250, 156))[3] > 0
            assert waning.getpixel((150, 156))[3] > 0
            assert waning.getpixel((250, 156))[3] == 0
            assert waxing_crescent.getpixel((200, 156))[3] == 0
            assert waxing_gibbous.getpixel((180, 156))[3] > 0

    def test_moon_phases_are_visible_over_night_sky(self):
        frame = BASE / 'icons' / 'moon_night_frame.png'
        new = moon_phase.phase_icon(frame, 0)
        assert ImageChops.difference(new, Image.open(frame).convert('RGBA')).getbbox() is None
        for index in range(1, 8):
            moon = moon_phase.phase_icon(frame, index)
            # RGB comparison avoids the identical alpha channels hiding changes.
            assert ImageChops.difference(new.convert('RGB'), moon.convert('RGB')).getbbox() is not None, index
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
        assert {k: days['2026-12-15'][k] for k in ('code', 'rain', 'high', 'low')} == {'code': '101', 'rain': 60, 'high': 14, 'low': 5}
        assert {k: days['2026-12-16'][k] for k in ('code', 'rain', 'high', 'low')} == {'code': '300', 'rain': 80, 'high': 10, 'low': 3}

    def test_full_render_switches_main_icon_at_sunset(self):
        config = yaml.safe_load((BASE / 'config.yaml').read_text())
        data = json.loads((BASE / 'sample.json').read_text())
        # Keep all displayed values and freshness fixed while crossing sunset.
        with patch('renderer.after_sunset', return_value=False):
            day = dashboard.render(config, BASE, data, datetime.fromisoformat('2026-12-15T19:00:00+09:00'))
        night = dashboard.render(config, BASE, data, datetime.fromisoformat('2026-12-15T19:00:00+09:00'))
        assert night.size == (800, 480)
        assert night.mode == 'RGB'
        assert ImageChops.difference(day, night).getbbox() is not None
        assert ImageChops.difference(day.crop((360, 70, 800, 480)), night.crop((360, 70, 800, 480))).getbbox() is None

    def test_render_logs_missing_icon(self, caplog):
        config = yaml.safe_load((BASE / 'config.yaml').read_text())
        data = json.loads((BASE / 'sample.json').read_text())
        with tempfile.TemporaryDirectory() as directory:
            config['icons'] = directory
            with caplog.at_level('WARNING'):
                dashboard.render(config, BASE, data, datetime.fromisoformat('2026-12-15T07:00:00+09:00'))
            assert any('Dashboard icon missing:' in line for line in caplog.messages)

    def test_render_logs_text_that_cannot_fit(self, caplog):
        config = yaml.safe_load((BASE / 'config.yaml').read_text())
        data = json.loads((BASE / 'sample.json').read_text())
        config['layout']['temperature'] = [360, 76, 361, 77]
        with caplog.at_level('WARNING'):
            dashboard.render(config, BASE, data, datetime.fromisoformat('2026-12-15T07:00:00+09:00'))
        assert any('Text cannot fit' in line and '12°C' in line for line in caplog.messages)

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
                assert (image.format, image.size) == ('PNG', (800, 480))

    def test_display_passes_rendered_image_to_inky(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            Image.new('RGB', (800, 480), 'white').save(base / 'dashboard.png')
            (base / 'config.yaml').write_text('output: dashboard.png\n')
            screen = MagicMock()
            screen.resolution = (800, 480)
            inky = types.ModuleType('inky')
            inky_auto = types.ModuleType('inky.auto')
            inky_auto.auto = Mock(return_value=screen)
            with patch.dict(sys.modules, {'inky': inky, 'inky.auto': inky_auto}), \
                 patch.object(sys, 'argv', ['display.py', '--config', str(base / 'config.yaml')]):
                display.main()
            assert screen.set_image.call_args.args[0].size == (800, 480)
            screen.show.assert_called_once_with()

    def test_retains_same_day_forecast_and_prefers_new_values(self):
        day = date(2026, 12, 15)
        old = {'forecast': forecast(day, 5, 14)}
        new = {'forecast': forecast(day, high=13)}
        weather_data.retain_today_temperatures(new, old, day)
        assert new['retained_today'] == {'date': str(day), 'low': 5.0, 'high': 13.0}
        newer = {'forecast': forecast(day)}
        weather_data.retain_today_temperatures(newer, new, day)
        assert newer['retained_today']['high'] == 13.0
        assert newer['retained_today']['low'] == 5.0

    def test_does_not_keep_yesterdays_temperatures(self):
        day = date(2026, 12, 15)
        old = {'forecast': forecast(day, 5, 14), 'retained_today': {'date': str(day), 'high': 14, 'low': 5}}
        new = {'forecast': forecast(day + timedelta(days=1))}
        weather_data.retain_today_temperatures(new, old, day + timedelta(days=1))
        assert new['retained_today'] == {'date': '2026-12-16'}

    def test_freshness_includes_date_and_marks_old_or_invalid(self):
        now = datetime.fromisoformat('2026-12-16T01:00:00+09:00')
        assert freshness.update_status('2026-12-15T23:00:00+09:00', now, 3) == ('12/15 23:00', False)
        assert freshness.update_status('2026-12-15T20:00:00+09:00', now, 3) == ('12/15 20:00', True)
        assert freshness.update_status(None, now, 3) == ('—', True)

    @patch('weather_data.time.sleep')
    @patch('weather_data.urlopen')
    def test_network_retries_and_succeeds(self, opener, sleep):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'ok'
        opener.side_effect = [URLError('offline'), response]
        assert weather_data.fetch_url('https://example.invalid') == 'ok'
        assert opener.call_count == 2
        sleep.assert_called_once_with(2)

    @patch('weather_data.time.sleep')
    @patch('weather_data.urlopen')
    def test_network_retries_are_bounded(self, opener, sleep):
        opener.side_effect = URLError('offline')
        with pytest.raises(URLError): weather_data.fetch_url('https://example.invalid')
        assert opener.call_count == 3
        assert sleep.call_count == 2

    @patch('weather_data.time.sleep')
    @patch('weather_data.urlopen')
    def test_client_errors_are_not_retried(self, opener, sleep):
        opener.side_effect = HTTPError('https://example.invalid', 404, 'missing', {}, io.BytesIO())
        with pytest.raises(HTTPError): weather_data.fetch_url('https://example.invalid')
        assert opener.call_count == 1
        sleep.assert_not_called()

    def test_jma_codes_and_unknown(self):
        assert weather_data.condition('400')[2] == 'snow_ukiyoe'
        for code, icon in [('102', 'sun_rain_combined'), ('104', 'sun_snow_combined'), ('203', 'cloud_rain_combined'), ('204', 'cloud_snow_combined'), ('304', 'rain_snow_combined'), ('306', 'heavy_rain_ukiyoe'), ('405', 'heavy_snow_ukiyoe'), ('350', 'thunderstorm_ukiyoe'), ('999', None)]:
            assert weather_data.condition(code)[2] == icon

    def test_all_forecast_icons_exist(self):
        for code in weather_data.JMA_CODES:
            icon = weather_data.condition(code)[2]
            if icon:
                assert (BASE / 'icons' / (icon + '.png')).is_file(), (code, icon)

    def test_background_follows_forecast_condition(self):
        config = {'background': 'default.png', 'condition_backgrounds': {
            'sunny': 'red-fuji.png', 'partly_cloudy': 'red-fuji.png'}}
        for code in ('100', '101'):
            assert renderer.background_for_condition(config, weather_data.condition(code)[2]) == 'red-fuji.png'
        for code in ('300', '999'):
            assert renderer.background_for_condition(config, weather_data.condition(code)[2]) == 'default.png'

    def test_setagaya_solar_times_in_tokyo(self):
        for month, dawn, dusk in [(6, 4, 19), (12, 6, 16)]:
            day = date(2026, month, 21)
            solar = weather_data.solar_times(day)
            assert solar['date'] == day.isoformat()
            for key, hour in [('sunrise', dawn), ('sunset', dusk)]:
                event = datetime.fromisoformat(solar[key])
                assert event.utcoffset() == timedelta(hours=9)
                assert event.date() == day
                assert event.hour == hour
            sunset = datetime.fromisoformat(solar['sunset'])
            assert renderer.after_sunset(solar, sunset)
            assert not renderer.after_sunset(solar, sunset - timedelta(minutes=1))

    def test_solar_failure_leaves_weather_icon_available(self, caplog):
        with patch('astral.sun.sunrise', side_effect=ValueError('unavailable')), caplog.at_level("WARNING"):
            solar = weather_data.solar_times(date(2026, 12, 15))
        assert 'Sunrise and sunset unavailable' in caplog.text
        assert solar == {}
        assert not renderer.after_sunset(solar, datetime.now(weather_data.JST))

    def test_after_sunset_requires_valid_todays_sunset(self):
        solar = {'date': '2026-12-15', 'sunset': '2026-12-15T16:30'}
        assert not renderer.after_sunset(solar, datetime.fromisoformat('2026-12-15T16:29:00+09:00'))
        assert renderer.after_sunset(solar, datetime.fromisoformat('2026-12-15T16:30:00+09:00'))
        assert not renderer.after_sunset(solar, datetime.fromisoformat('2026-12-16T01:00:00+09:00'))
        assert not renderer.after_sunset({'date': '2026-12-15', 'sunset': 'bad'}, datetime.fromisoformat('2026-12-15T19:00:00+09:00'))

    @pytest.mark.parametrize("case", ["empty", "malformed", "wrong_area", "expired"])
    def test_invalid_refresh_preserves_cache_and_logs_stale(self, caplog, case):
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
            payload = {
                'empty': [{}, {}],
                'malformed': [None, {}],
                'wrong_area': wrong_area,
                'expired': forecast(today - timedelta(days=1)),
            }[case]
            with patch.object(sys, 'argv', [
                    'dashboard.py', '--config', str(config), '--date', '2026-12-15T10:00:00+09:00']), \
                 patch('dashboard.read_live', return_value={'forecast': payload}), \
                 patch('dashboard.holidays.get_holidays', return_value={}), \
                 patch('dashboard.render', return_value=Image.new('RGB', (800, 480))) as render, \
                 caplog.at_level('INFO'):
                dashboard.main()
                assert cache.read_text() == json.dumps(cached)
                assert render.call_args.args[2]['forecast'] == cached['forecast']
                assert 'source=cache status=STALE reason=expired' in ' '.join(caplog.messages)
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
                 pytest.raises(SystemExit, match='No cached forecast'):
                dashboard.main()
            assert output.read_bytes() == b'previous'

    def test_optional_bad_responses_do_not_lose_forecast(self):
        payload = forecast(date(2026, 12, 15))
        with patch('weather_data.fetch', side_effect=[payload, '2026-12-15T07:00:00+09:00', None]), \
             patch('weather_data.fetch_url') as request:
            result = weather_data.read_live()
            request.assert_not_called()
        assert result['forecast'] == payload
        assert result['temperature'] is None
        assert 'solar' not in result

    def test_cache_write_error_keeps_live_data(self, caplog):
        now = datetime.now(weather_data.JST)
        data = {'retrieved_at': now.isoformat(), 'forecast': forecast(now.date())}
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'config.yaml'
            config.write_text('cache: cache.json\noutput: output.png\n')
            with patch.object(sys, 'argv', ['dashboard.py', '--config', str(config)]), \
                 patch('dashboard.read_live', return_value=data), \
                 patch('dashboard.holidays.get_holidays', return_value={}), \
                 patch('forecast_cache.atomic', side_effect=OSError('disk full')), \
                 patch('dashboard.render') as render, caplog.at_level('INFO'):
                dashboard.main()
            assert render.call_args.args[2] is data
            assert 'source=live status=Updated' in ' '.join(caplog.messages)
            assert 'disk full' in ' '.join(caplog.messages)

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
            assert rendered == {**cached, 'holidays': {}, 'solar': weather_data.solar_times(day)}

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
            assert render_time == finished
            assert not freshness.update_status(data['retrieved_at'], render_time, 3)[1]
