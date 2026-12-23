import json
from unittest.mock import Mock, patch

import wifi_watchdog as wifi
import pytest


class TestWatchdog:
    @pytest.fixture(autouse=True)
    def setup_paths(self, tmp_path, monkeypatch):
        self.path = tmp_path / 'state.json'
        for name, value in [('probe', 'disconnected'), ('query', ''), ('run', Mock(returncode=0))]:
            replacement = Mock(return_value=value)
            monkeypatch.setattr(wifi, name, replacement)
            setattr(self, name, replacement)

    def ticks(self, n, recover=True):
        for _ in range(n):
            wifi.check('wlan0', 'profile', self.path, recover)

    def test_threshold_and_cooldown(self):
        with patch('wifi_watchdog.time.monotonic', return_value=100) as clock:
            self.ticks(2)
            self.run.assert_not_called()
            self.ticks(4)
            self.run.assert_called_once_with('nmcli', '--wait', '30', 'connection', 'up',
                                             'uuid', 'profile', 'ifname', 'wlan0', timeout=35)
            clock.return_value += wifi.COOLDOWN
            self.ticks(1)
            assert self.run.call_count == 2

    def test_dns_and_transient_failure_reset_counter(self):
        for status in ('dns-failed', 'healthy', 'other-profile', 'waiting-state-50'):
            self.probe.return_value = 'gateway-unreachable'
            self.ticks(2)
            self.probe.return_value = status
            self.ticks(4)
            assert json.loads(self.path.read_text())['failures'] == 0
        self.run.assert_not_called()

    def test_monitor_only(self):
        self.ticks(5, False)
        self.run.assert_not_called()

    def test_ssh_defers_activation(self):
        self.query.return_value = 'active session'
        self.ticks(4)
        self.run.assert_not_called()

    def test_link_returns_before_activation(self):
        self.probe.side_effect = ['no-gateway'] * 3 + ['healthy']
        self.ticks(3)
        self.run.assert_not_called()

    def test_failed_activation_still_has_cooldown(self):
        self.run.return_value = Mock(returncode=1, stderr='not found')
        self.ticks(7)
        self.run.assert_called_once()


class TestProbe:
    def test_gateway_and_dns_are_distinct(self):
        for ping, dns, expected in [(1, 0, 'gateway-unreachable'), (0, 2, 'dns-failed'),
                                    (0, 0, 'healthy')]:
            with patch.object(wifi, 'query', side_effect=['100 (connected)', 'profile', '192.168.1.1']), \
                 patch.object(wifi, 'run', side_effect=[Mock(returncode=ping), Mock(returncode=dns)]):
                assert wifi.probe('wlan0', 'profile') == expected

    def test_command_error_is_not_link_loss(self):
        with patch.object(wifi, 'query', side_effect=['100', 'profile', '192.168.1.1']), \
             patch.object(wifi, 'run', return_value=Mock(returncode=2, stderr='permission denied')), \
             pytest.raises(RuntimeError):
            wifi.probe('wlan0', 'profile')
