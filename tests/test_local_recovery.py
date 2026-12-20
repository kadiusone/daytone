import itertools
import runpy
import subprocess
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from kadius_clock.core import load_config
from kadius_clock.player import Player

ROOT = Path(__file__).resolve().parents[1]
ACTIVE = '11111111-2222-3333-4444-555555555555'
SAVED = '55555555-4444-3333-2222-111111111111'


class RecoveryHelperTests(unittest.TestCase):
    def setUp(self):
        self.helper = runpy.run_path(str(ROOT / 'deploy/daytone-local-recovery.py'))
        self.globals = self.helper['reconnect'].__globals__

    def test_preflight_then_disconnect_and_activate_only_active_wlan0_uuid(self):
        events = []
        with patch.dict(self.globals, active_profiles=lambda: {ACTIVE: 'wlan0', SAVED: 'wlan1'},
                        probe=lambda reason, *_: events.append(reason),
                        validate_profile=events.append, wifi_change=lambda *args, **kw: events.append(args) or True):
            self.helper['reconnect']()
        self.assertEqual(events, [ACTIVE, 'pre-reconnect',
                                  ('device', 'disconnect', 'wlan0'),
                                  ('connection', 'up', 'uuid', ACTIVE, 'ifname', 'wlan0')])

    def test_offline_activates_saved_profile_without_disconnect(self):
        commands = []
        with patch.dict(self.globals, active_profiles=lambda: {},
                        configured_profile=lambda: SAVED, probe=lambda *_: None,
                        validate_profile=lambda _: None,
                        wifi_change=lambda *args, **kw: commands.append(args) or True):
            self.helper['reconnect']()
        self.assertEqual(commands, [('connection', 'up', 'uuid', SAVED, 'ifname', 'wlan0')])

    def test_failed_inventory_is_not_treated_as_offline(self):
        def unavailable(*_args, **_kw):
            return None
        with patch.dict(self.globals, nm=unavailable, probe=lambda *_: None):
            with self.assertRaises(RuntimeError):
                self.helper['reconnect']()

    def test_profile_active_on_other_interface_is_not_moved(self):
        with patch.dict(self.globals, active_profiles=lambda: {SAVED: 'wlan1'},
                        configured_profile=lambda: SAVED, probe=lambda *_: None):
            with self.assertRaises(RuntimeError):
                self.helper['reconnect']()

    def test_profile_change_while_sampling_does_not_disconnect_new_profile(self):
        profiles = iter([{ACTIVE: 'wlan0'}, {SAVED: 'wlan0'}])
        with patch.dict(self.globals, active_profiles=lambda: next(profiles),
                        probe=lambda *_: None, validate_profile=lambda _: None), \
                patch.object(subprocess, 'run') as command:
            with self.assertRaisesRegex(RuntimeError, 'changed during the probe'):
                self.helper['reconnect']()
        command.assert_not_called()

    def test_optional_web_does_not_prevent_screen_restart(self):
        for web_state in ('not-found', 'loaded', None):
            with self.subTest(state=web_state), patch.dict(self.globals) as env:
                commands = []

                def command(args, **_kw):
                    commands.append(args)
                    if args[1] == 'show':
                        return web_state
                    return ''

                with patch.dict(env, run=command, mutate=command):
                    self.helper['restart']()
                self.assertEqual(commands[-1][2:], ['restart', 'kadius-clock.service'] +
                                 (['kadius-web.service'] if web_state == 'loaded' else []))

    def test_probe_prints_one_sanitized_record_on_failed_network(self):
        def nm(*args, **_kw):
            return {'GENERAL.STATE': '100 (connected)', 'IP4.ADDRESS': '192.0.2.2/24',
                    'IP4.GATEWAY': '192.0.2.1'}[args[1]]

        def run(args, **_kw):
            return '401' if args[0].endswith('/curl') and '192.0.2.2' in args[-1] else None

        captured = StringIO()
        with patch.dict(self.globals, nm=nm, run=run), redirect_stdout(captured):
            self.helper['probe']('weather-first-failure', {ACTIVE: 'wlan0'})
        self.assertEqual(captured.getvalue().splitlines(), [
            f'daytone-wifi reason=weather-first-failure iface=wlan0 state=100 profile={ACTIVE} '
            'ipv4=192.0.2.2/24 gateway=192.0.2.1 gateway_ping=no dns=no panel=401'])


class WeatherRecoveryTests(unittest.TestCase):
    def test_probe_once_per_failure_series_and_rearms_after_success(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as state:
            cfg = load_config(ROOT / 'config/clock.json')
            cfg['state_dir'] = state
            player = Player(cfg)
            with patch.object(player.weather, 'update', side_effect=[OSError, OSError, {}, OSError]), \
                    patch.object(player.stopping, 'is_set', side_effect=[False] * 4 + [True]), \
                    patch.object(player.stopping, 'wait'), \
                    patch('kadius_clock.player.time.monotonic', side_effect=itertools.count(0, 100000)), \
                    patch('subprocess.run') as cmd:
                player.resources()
            self.assertEqual(cmd.call_count, 2)
            for call in cmd.call_args_list:
                self.assertEqual(call.args[0][-2:], ['probe', 'weather-first-failure'])
                self.assertLessEqual(call.kwargs['timeout'], 20)
