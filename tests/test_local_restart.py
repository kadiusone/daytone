import os
import subprocess
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from kadius_clock.app import UI
from kadius_clock.core import load_config
from kadius_clock.player import Player

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 11, 24, 12, 34)
CLOCK = ['sudo', '-n', '/usr/bin/systemctl', '--no-block', '--job-mode=fail', 'restart', 'kadius-clock.service']
WEB = [*CLOCK[:-1], 'kadius-web.service']
PROBE = ['/usr/bin/systemctl', 'show', '-p', 'LoadState', '--value', 'kadius-web.service']


class LocalRestartTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy',
                         PYGAME_HIDE_SUPPORT_PROMPT='1')
        env.start()
        self.addCleanup(env.stop)
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        state = directory.name
        cfg = load_config(ROOT / 'config/clock.json')
        cfg['state_dir'] = state
        self.ui = UI(cfg, Player(cfg), windowed=True)
        self.addCleanup(self.ui.station_logos.close)
        self.addCleanup(self.ui.pg.quit)
        self.ota_state = Path(state) / 'ota-state.json'
        self.start_patch(patch('kadius_clock.app.OTA_STATE', self.ota_state))
        self.run_systemctl = self.start_patch(patch('subprocess.run'))
        self.run_systemctl.return_value = subprocess.CompletedProcess(PROBE, 0, stdout='not-found\n')

    def start_patch(self, patcher):
        result = patcher.start()
        self.addCleanup(patcher.stop)
        return result

    def tap(self, action, value=None):
        self.ui.render(NOW)
        matches = [r for r, a, v in self.ui.buttons if (a, v) == (action, value)]
        self.assertEqual(len(matches), 1, action)
        self.ui.touch(matches[0].center)

    def open_confirmation(self):
        self.tap('settings')
        self.tap('settings_page', 4)
        self.tap('restart_open')

    def commands(self):
        return [call.args[0] for call in self.run_systemctl.call_args_list]

    def test_confirm_restarts_screen_without_optional_web(self):
        self.open_confirmation()
        self.assertEqual(self.commands(), [])
        self.tap('restart_confirm')
        self.assertEqual(self.commands(), [PROBE, CLOCK])
        self.ui.render(NOW)
        self.assertEqual(self.ui.buttons, [])

    def test_cancel_does_not_issue_a_command(self):
        self.open_confirmation()
        self.tap('restart_cancel')
        self.assertEqual(self.commands(), [])
        self.ui.render(NOW)
        self.assertIn('restart_open', [action for _, action, _ in self.ui.buttons])

    def test_screen_that_stays_up_after_request_shows_timeout(self):
        self.open_confirmation()
        self.tap('restart_confirm')
        with patch('kadius_clock.app.time.monotonic', return_value=self.ui.last_touch + 31):
            self.ui.render(NOW)
        self.assertIn('Ekran nadal działa', self.ui.restart_error)
        self.assertEqual(self.commands(), [PROBE, CLOCK])

    def test_confirm_queues_installed_web_and_screen_separately(self):
        self.run_systemctl.return_value.stdout = 'loaded\n'
        self.open_confirmation()
        self.tap('restart_confirm')
        self.assertEqual(self.commands(), [PROBE, WEB, CLOCK])

    def test_screen_is_still_queued_when_web_restart_fails(self):
        self.run_systemctl.side_effect = [subprocess.CompletedProcess(PROBE, 0, stdout='loaded\n'),
                                        subprocess.TimeoutExpired(WEB, 3), subprocess.CompletedProcess(CLOCK, 0)]
        self.open_confirmation()
        with self.assertLogs(level='WARNING') as logs:
            self.tap('restart_confirm')
        self.assertIn('Could not queue Daytone web restart', logs.output[0])
        self.assertEqual(self.commands(), [PROBE, WEB, CLOCK])

    def test_screen_request_error_is_visible_and_can_be_cancelled(self):
        self.run_systemctl.side_effect = [self.run_systemctl.return_value, subprocess.CalledProcessError(1, CLOCK)]
        self.open_confirmation()
        with self.assertLogs(level='ERROR'):
            self.tap('restart_confirm')
        with patch.object(self.ui, 'wrapped_text', wraps=self.ui.wrapped_text) as text:
            self.ui.render(NOW)
        self.assertIn('Nie zlecono restartu ekranu. Użyj konsoli lokalnej.', [call.args[0] for call in text.call_args_list])
        self.tap('restart_cancel')
        self.assertEqual(self.commands(), [PROBE, CLOCK])

    def test_busy_or_unreachable_installed_updater_blocks_restart(self):
        self.ota_state.touch()
        self.open_confirmation()
        with patch('kadius_clock.ota_client.request', return_value={'busy': True, 'phase': 'idle'}) as status:
            self.tap('restart_confirm')
            self.assertEqual(status.call_args.args, ('status',))
        self.assertIn('Trwa aktualizacja', self.ui.restart_error)
        with patch('kadius_clock.ota_client.request', side_effect=TimeoutError):
            self.tap('restart_confirm')
        self.assertIn('Nie sprawdzono stanu aktualizacji', self.ui.restart_error)
        self.assertEqual(self.commands(), [])

    def test_demo_has_no_service_tab(self):
        self.ui.player.demo = True
        self.tap('settings')
        self.ui.render(NOW)
        self.assertNotIn(('settings_page', 4), [(a, v) for _, a, v in self.ui.buttons])
        self.assertEqual(self.commands(), [])
