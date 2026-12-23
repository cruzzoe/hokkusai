"""Offline regression tests for weather data and dashboard failure paths."""
import json
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import URLError

import yaml
from PIL import Image, ImageChops

BASE = Path(__file__).resolve().parents[1]
import dashboard
from dashboard_config import load_config, resolve_path
import freshness
import typography
import renderer
import display
import weather_data
import pytest

NOW = datetime.fromisoformat('2026-12-15T07:00:00+09:00')


class TestReliability:
    @pytest.fixture(autouse=True)
    def setup_paths(self, tmp_path, monkeypatch):
        self.root = tmp_path
        self.config = self.root / 'config.yaml'
        self.config.write_text('cache: cache.json\noutput: output.png\n')

    def test_shared_output_paths(self):
        base, config = load_config(self.config)
        assert resolve_path(base, config['output']) == self.root.resolve() / 'output.png'
        assert resolve_path(base, '~/preview.png') == Path.home() / 'preview.png'
        assert resolve_path(base, self.config) == self.config

    def test_config_requires_output(self):
        self.config.write_text('cache: cache.json')
        with pytest.raises(ValueError, match='output path'):
            load_config(self.config)

    def test_interrupted_atomic_write(self):
        target = self.root / 'cache.json'
        target.write_bytes(b'original')

        def interrupt(stream):
            stream.write(b'partial')
            raise OSError('disk full')

        with pytest.raises(OSError):
            dashboard.atomic(target, interrupt)
        assert target.read_bytes() == b'original'
        assert set(self.root.iterdir()) == {target, self.config}

    def test_truncated_cache_offline(self):
        (self.root / 'cache.json').write_text('{"forecast":')
        with patch.object(sys, 'argv', ['dashboard', '--config', str(self.config)]), \
             patch('dashboard.read_live', side_effect=URLError('offline')), \
             pytest.raises(SystemExit, match='No cached forecast'):
            dashboard.main()
        assert not (self.root / 'output.png').exists()

    def test_publication_and_clock_rollback_logged_separately(self, caplog):
        issued = (NOW - timedelta(days=2)).isoformat()
        report = {'reportDatetime': issued, 'timeSeries': [{
            'timeDefines': [NOW.isoformat()],
            'areas': [{'area': {'code': '130010'}, 'weatherCodes': ['100']}]}]}
        data = {'forecast': [report, {}], 'retrieved_at': NOW.isoformat()}
        with patch.object(sys, 'argv', ['dashboard', '--config', str(self.config)]), \
             patch('dashboard.datetime', wraps=datetime) as clock, \
             patch('dashboard.read_live', return_value=data), \
             patch('dashboard.holidays.get_holidays', return_value={}), \
             patch('dashboard.render', return_value=Image.new('RGB', (800, 480))), \
             caplog.at_level('INFO'):
            clock.now.side_effect = [NOW, NOW, NOW - timedelta(seconds=10)]
            dashboard.main()
        log = ' '.join(caplog.messages)
        assert 'issued_at=' + issued in log
        assert 'retrieved_at=' + NOW.isoformat() in log
        assert 'status=STALE reason=future_timestamp' in log

    def test_freshness_boundaries(self):
        for seconds, threshold, stale in [(10799, 3, False), (10800, 3, True),
                                          (10800, 4, False), (-1, 4, True)]:
            stamp = (NOW - timedelta(seconds=seconds)).isoformat()
            assert freshness.update_status(stamp, NOW, threshold)[1] == stale

    @pytest.mark.parametrize('seconds,quality,expected', [
        (7199, 0, 12), (7200, 0, None), (-1, 0, None), (0, 1, None),
    ])
    def test_observation_age_and_quality(self, seconds, quality, expected):
        stamp = (NOW - timedelta(seconds=seconds)).isoformat()
        responses = [[], stamp, {'44132': {'temp': [12, quality]}}]
        with patch('weather_data.datetime', wraps=datetime) as clock, \
             patch('weather_data.fetch', side_effect=responses):
            clock.now.return_value = NOW
            assert weather_data.read_live()['temperature'] == expected
    def test_invalid_numbers(self):
        for value in ('NaN', 'inf', '-inf'):
            assert renderer.temp(value) == '—'
        for value in ('NaN', 'inf', -1, 101):
            assert renderer.rain(value) == '—'
        assert renderer.rain(0) == '0%'
        assert renderer.rain(100) == '100%'

    def test_invalid_period_does_not_hide_valid_rain(self):
        series = {'timeDefines': [NOW.isoformat(), (NOW + timedelta(hours=6)).isoformat()],
                  'areas': [{'area': {'code': '130010'}, 'pops': ['40', '101']}]}
        days = weather_data.normalize([{'timeSeries': [series]}, {}])
        assert days['2026-12-15']['rain'] == 40

    def test_solar_rollover(self):
        solar = weather_data.solar_times(NOW.date())
        assert renderer.after_sunset(solar, NOW.replace(hour=23))
        assert not renderer.after_sunset(solar, NOW.replace(hour=23) + timedelta(hours=1))
        for value in (None, {}, {'date': solar['date'], 'sunset': 'invalid'}):
            assert not renderer.after_sunset(value, NOW)

    def test_background_fallbacks(self, caplog):
        config = yaml.safe_load((BASE / 'config.yaml').read_text())
        data = json.loads((BASE / 'sample.json').read_text())
        config['condition_backgrounds'] = {}
        expected = dashboard.render(config, BASE, data, NOW)
        config['condition_backgrounds'] = {'partly_cloudy': str(self.root / 'missing.png')}
        caplog.clear()
        actual = dashboard.render(config, BASE, data, NOW)
        assert 'Cannot open dashboard background' in caplog.text
        assert ImageChops.difference(expected, actual).getbbox() is None
        damaged = self.root / 'damaged.png'
        damaged.write_bytes(b'broken')
        config['background'] = str(damaged)
        caplog.clear()
        plain = dashboard.render(config, BASE, data, NOW)
        assert 'Cannot open dashboard background' in caplog.text
        assert plain.getpixel((0, 0)) == (255, 243, 215)
        assert ImageChops.difference(plain, Image.new('RGB', plain.size, '#FFF3D7')).getbbox() is not None

    def test_unavailable_font(self, caplog):
        with pytest.raises(FileNotFoundError, match='missing.ttf'):
            typography.font_path(['missing.ttf'], self.root)
        assert 'No configured font' in caplog.text

    def test_display_errors_propagate(self):
        Image.new('RGB', (800, 480)).save(self.root / 'output.png')
        screen = Mock(resolution=(600, 400))
        with patch.dict(sys.modules, {'inky.auto': Mock(auto=Mock(return_value=screen))}), \
             patch.object(sys, 'argv', ['display', '--config', str(self.config)]):
            with pytest.raises(ValueError, match='resolution'):
                display.main()
            screen.set_image.assert_not_called()
            screen.resolution = (800, 480)
            screen.show.side_effect = OSError('hardware error')
            with pytest.raises(OSError, match='hardware error'):
                display.main()

    @pytest.mark.skipif(not shutil.which('flock'), reason='Pi scheduling requires the flock command')
    def test_documented_scheduler_skips_overlapping_run(self):
        import fcntl
        lock = self.root / '.weather.lock'
        command = ['flock', '-n', str(lock), 'touch', str(self.root / 'ran')]
        with lock.open('w') as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            assert subprocess.run(command, timeout=3).returncode != 0
            assert not (self.root / 'ran').exists()
        subprocess.run(command, check=True, timeout=3)
        assert (self.root / 'ran').exists()

    @pytest.mark.parametrize('code', ['100', '200', '405', '304'])
    def test_weather_icons_and_labels_render_in_layout(self, caplog, code):
        config = yaml.safe_load((BASE / 'config.yaml').read_text())
        data = json.loads((BASE / 'sample.json').read_text())
        data['temperature'] = -12
        box = config['layout']['current_icon']
        with caplog.at_level('INFO'):
            data['days']['2026-12-15']['code'] = code
            image = dashboard.render(config, BASE, data, NOW)
            assert 'Text cannot fit' not in ' '.join(caplog.messages)
            icon = weather_data.condition(code)[2]
            background = renderer.background_for_condition(config, icon, weather_data.condition(code)[0])
            with Image.open(BASE / background) as source:
                reference = source.convert('RGBA').resize(image.size).convert('RGB')
            diff = ImageChops.difference(image, reference)
            for region in (box, config['layout']['temperature']):
                assert diff.crop(region).getbbox() is not None
    def test_stale_missing_data_footer_uses_warning_color(self):
        config = yaml.safe_load((BASE / 'config.yaml').read_text())
        image = dashboard.render(config, BASE, {}, NOW)
        footer = image.crop(config['background_layouts']['pine_fuji.png']['footer_en'])
        warning = bytes.fromhex(config['colors']['warning'].lstrip('#'))
        assert tuple(warning) in [color for count, color in footer.getcolors(footer.width * footer.height)]

    def test_wave_only_for_forecasts_with_rain(self):
        config = yaml.safe_load((BASE / 'config.yaml').read_text())
        for code, description in weather_data.JMA_CODES.items():
            icon = weather_data.condition(code)[2]
            selected = renderer.background_for_condition(config, icon, description)
            assert (selected == '../static/template.png') == ('雨' in description), code
        for code in ('200', '101', '201', '450', '999'):
            ja, _, icon = weather_data.condition(code)
            assert renderer.background_for_condition(config, icon, ja) == '../static/pine_fuji.png'
        assert renderer.background_for_condition(config, 'sunny') == '../static/red_fuji_template_v3.png'
