import os
import subprocess
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from kadius_clock.app import UI
from kadius_clock.core import load_config
from kadius_clock.player import Player

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 11, 24, 12, 34)
SUDO = ['/usr/bin/sudo', '-n', '/usr/bin/systemctl']
CLOCK = [*SUDO, '--no-block', '--job-mode=fail', 'start', 'daytone-local-restart.service']
WIFI = [*SUDO, '--job-mode=fail', 'start', 'daytone-wifi-reconnect.service']


class LocalRestartTests(unittest.TestCase):
    def setUp(self):
        self.start_patch(patch.dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy',
                                    PYGAME_HIDE_SUPPORT_PROMPT='1'))
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        cfg = load_config(ROOT / 'config/clock.json')
        cfg['state_dir'] = directory.name
        self.ui = UI(cfg, Player(cfg), windowed=True)
        self.addCleanup(self.ui.station_logos.close)
        self.addCleanup(self.ui.pg.quit)
        self.helper = Path(directory.name) / 'recovery'
        self.helper.write_bytes((ROOT / 'deploy/daytone-local-recovery.py').read_bytes())
        self.start_patch(patch('kadius_clock.app.RECOVERY_HELPER', self.helper))
        self.status = self.start_patch(patch('kadius_clock.ota_client.request',
                                       return_value={'busy': False, 'operation_lock': 2, 'needs_recovery': False}))
        self.run_systemctl = self.start_patch(patch('subprocess.run'))
        self.run_systemctl.return_value = subprocess.CompletedProcess(CLOCK, 0)

    def start_patch(self, patcher):
        result = patcher.start()
        self.addCleanup(patcher.stop)
        return result

    def tap(self, action, value=None):
        self.ui.render(NOW)
        matches = [r for r, a, v in self.ui.buttons if (a, v) == (action, value)]
        self.assertEqual(len(matches), 1, action)
        self.ui.touch(matches[0].center)
        if action in ('restart_confirm', 'wifi_reconnect_confirm'):
            self.ui.service_job.join(2)
            self.assertFalse(self.ui.service_job.is_alive())
            self.ui.render(NOW)

    def open_confirmation(self, action='restart_open'):
        self.tap('settings')
        self.tap('settings_page', 4)
        self.tap(action)

    def commands(self):
        return [call.args[0] for call in self.run_systemctl.call_args_list]

    def test_confirm_queues_only_independent_service(self):
        self.open_confirmation()
        self.assertEqual(self.commands(), [])
        self.tap('restart_confirm')
        self.assertEqual(self.commands(), [CLOCK])
        self.assertEqual(self.ui.buttons, [])

    def test_cancel_does_not_issue_a_command(self):
        for action in ('restart_open', 'wifi_reconnect_open'):
            with self.subTest(action=action):
                self.open_confirmation(action)
                self.tap('restart_cancel')
                self.tap('settings_cancel')
        self.assertEqual(self.commands(), [])

    def test_screen_that_stays_up_after_request_shows_timeout(self):
        self.open_confirmation()
        self.tap('restart_confirm')
        with patch('kadius_clock.app.time.monotonic', return_value=self.ui.last_touch + 31):
            self.ui.render(NOW)
        self.assertIn('Ekran nadal działa', self.ui.service_message)
        self.assertEqual(self.commands(), [CLOCK])

    def test_screen_request_error_is_visible_and_can_be_cancelled(self):
        self.run_systemctl.side_effect = subprocess.CalledProcessError(1, CLOCK)
        self.open_confirmation()
        self.tap('restart_confirm')
        self.assertIn('uprawnienia', self.ui.service_message)
        self.tap('restart_cancel')
        self.assertEqual(self.commands(), [CLOCK])

    def test_busy_or_unreachable_installed_updater_blocks_both(self):
        for opening, confirm in [('restart_open', 'restart_confirm'),
                                 ('wifi_reconnect_open', 'wifi_reconnect_confirm')]:
            with self.subTest(action=opening):
                self.open_confirmation(opening)
                with patch('kadius_clock.ota_client.request',
                           return_value={'busy': True, 'operation_lock': 2, 'needs_recovery': False}):
                    self.tap(confirm)
                self.assertIn('Trwa aktualizacja', self.ui.service_message)
                with patch('kadius_clock.ota_client.request', side_effect=TimeoutError):
                    self.tap(confirm)
                self.assertIn('Nie sprawdzono stanu aktualizacji', self.ui.service_message)
                self.tap('restart_cancel')
                self.tap('settings_cancel')
        self.assertEqual(self.commands(), [])

    def test_old_or_missing_helper_does_not_queue_privileged_unit(self):
        from kadius_clock.app import request_service_action
        self.helper.write_text('#!/usr/bin/python3 -I\n"""Private helper"""\n')
        for present in (True, False):
            if not present:
                self.helper.unlink()
            for action in ('restart', 'wifi'):
                self.assertIn('Nie sprawdzono', request_service_action(action))
        self.status.assert_not_called()
        self.assertEqual(self.commands(), [])

    def test_old_updater_does_not_queue_privileged_unit(self):
        from kadius_clock.app import request_service_action
        self.status.return_value = {'busy': False, 'phase': 'idle'}
        for action in ('restart', 'wifi'):
            self.assertIn('Nie sprawdzono', request_service_action(action))
        self.assertEqual(self.commands(), [])

    def test_screen_signal_does_not_claim_restart_rejected(self):
        self.run_systemctl.side_effect = subprocess.CalledProcessError(-15, CLOCK)
        self.open_confirmation()
        self.tap('restart_confirm')
        self.assertIn('Nie potwierdzono wyniku', self.ui.service_message)

    def test_wifi_confirmation_success_without_www(self):
        self.open_confirmation('wifi_reconnect_open')
        self.assertEqual(self.commands(), [])
        self.tap('wifi_reconnect_confirm')
        self.assertEqual(self.commands(), [WIFI])
        self.assertIn('Profil Wi-Fi aktywowany', self.ui.service_message)
        self.tap('restart_cancel')

    def test_wifi_timeout_does_not_claim_recovery(self):
        self.run_systemctl.side_effect = subprocess.TimeoutExpired(WIFI, 70)
        self.open_confirmation('wifi_reconnect_open')
        self.tap('wifi_reconnect_confirm')
        self.assertIn('Nie potwierdzono wyniku', self.ui.service_message)

    def test_pending_wifi_keeps_rendering_in_english_without_resubmitting(self):
        started, finish = Event(), Event()

        def reconnect(*_args, **_kw):
            started.set()
            if not finish.wait(3):
                raise subprocess.TimeoutExpired(WIFI, 3)

        self.ui.save_touchscreen_language('en')
        self.assertEqual(self.ui.language['language'], 'en')
        self.run_systemctl.side_effect = reconnect
        self.open_confirmation('wifi_reconnect_open')
        self.ui.render(NOW)
        (confirm,) = [r for r, action, _ in self.ui.buttons if action == 'wifi_reconnect_confirm']
        try:
            self.ui.touch(confirm.center)
            self.assertTrue(started.wait(1))
            with patch.object(self.ui, 'text', wraps=self.ui.text) as text:
                self.ui.render(NOW)
            self.assertIn('Reconnecting Wi-Fi…', [call.args[0] for call in text.call_args_list])
            self.assertEqual(self.ui.buttons, [])
            self.ui.touch(confirm.center)
            self.assertEqual(self.commands(), [WIFI])
        finally:
            finish.set()
            if self.ui.service_job is not None:
                self.ui.service_job.join(3)
        with patch.object(self.ui, 'wrapped_text', wraps=self.ui.wrapped_text) as text:
            self.ui.render(NOW)
        self.assertIn('Wi-Fi profile activated. Internet access was not checked.', [call.args[0] for call in text.call_args_list])

    def test_demo_has_no_service_tab(self):
        self.ui.player.demo = True
        self.tap('settings')
        self.ui.render(NOW)
        self.assertNotIn(('settings_page', 4), [(a, v) for _, a, v in self.ui.buttons])
        self.assertEqual(self.commands(), [])
