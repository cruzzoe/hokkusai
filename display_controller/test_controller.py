import json
from unittest.mock import Mock

import pytest
from controller import Controller
from discovery import discovery


@pytest.fixture
def panel(tmp_path):
    screen = Mock()
    screen.render.return_value = 'Fuji'
    return Controller(screen, tmp_path, Mock(return_value=0))


def test_sleep_restart_and_expiry(panel):
    panel.command('mode/set', 'sleep')
    panel.tick()
    assert panel.snapshot()['remaining'] == 3600
    panel.clock.return_value = 120
    panel.command('mode/set', 'sleep')
    panel.clock.return_value = 3600
    panel.tick()
    assert panel.snapshot()['remaining'] == 120
    panel.clock.return_value = 3720
    panel.tick()
    panel.screen.render.assert_called_with('weather', False)
    assert panel.mode == 'weather'


def test_cancel(panel):
    panel.command('mode/set', 'sleep')
    panel.tick()
    panel.command('mode/set', 'weather')
    panel.tick()
    assert panel.snapshot()['remaining'] == 0
    panel.command('next', 'PRESS')
    panel.tick()
    assert panel.screen.render.call_count == 2


def test_continuous(panel):
    panel.command('mode/set', 'slideshow')
    panel.tick()
    panel.clock.return_value = 299
    panel.tick()
    assert panel.screen.render.call_count == 1
    panel.clock.return_value = 300
    panel.tick()
    assert panel.screen.render.call_count == 2
    panel.command('next', 'PRESS')
    panel.tick()
    assert panel.screen.render.call_count == 3
    panel.clock.return_value = 7200
    panel.tick()
    assert panel.mode == 'slideshow'
    panel.command('refresh', 'PRESS')
    panel.tick()
    panel.screen.render.assert_called_with('slideshow', True)


def test_interval(panel):
    panel.command('interval/set', '90.0')
    for value in ('0', '-1', '3601', 'oops'):
        panel.command('interval/set', value)
    assert Controller(panel.screen, panel.state).interval == 90


def test_retry_and_reboot(panel):
    (panel.state / 'gallery').touch()
    restored = Controller(panel.screen, panel.state, panel.clock)
    panel.screen.render.side_effect = [RuntimeError(), '']
    restored.tick()
    assert restored.snapshot()['status'] == 'error'
    panel.clock.return_value = 60
    restored.tick()
    panel.screen.render.assert_called_with('weather', False)
    assert restored.snapshot()['status'] == 'ready'


def test_discovery():
    configs = [json.loads(payload) for _, payload in discovery()]
    assert len({c['unique_id'] for c in configs}) == 9
    assert all(c['device']['identifiers'] == ['hokkusai_einky'] for c in configs)
    assert "sleep" in configs[0]['value_template']


def test_cron_respects_gallery_marker(tmp_path):
    from pathlib import Path
    import subprocess

    weather = tmp_path / 'hokkusai-weather/weather_dashboard'
    weather.mkdir(parents=True)
    python = tmp_path / '.virtualenvs/pimoroni/bin/python'
    python.parent.mkdir(parents=True)
    marker = tmp_path / '.local/state/hokkusai-display/gallery'
    marker.parent.mkdir(parents=True)
    for path, output in [(weather / 'run.sh', 'display'), (python, 'cache')]:
        path.write_text(f'#!/bin/sh\necho {output}\n')
        path.chmod(0o755)

    def cron():
        return subprocess.check_output([str(Path(__file__).with_name('weather.sh'))],
                                       env={'HOME': str(tmp_path)}, text=True).strip()

    assert cron() == 'display'
    marker.touch()
    assert cron() == 'cache'
    marker.unlink()
    assert cron() == 'display'


def test_refresh_feedback(panel):
    updates = []
    panel.command('mode/set', 'sleep')
    panel.tick(updates.append)
    assert updates[0]['status'] == 'updating'
    assert updates[0]['mode/state'] == 'sleep'
    assert panel.snapshot()['status'] == 'ready'
