import queue
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kadius_clock.core import load_config
from kadius_clock.player import AUDIO_ACTIONS, Player


class AudioPendingTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        cfg = load_config(Path(__file__).resolve().parents[1] / 'config/clock.json')
        cfg['state_dir'] = self.directory.name
        self.player = Player(cfg, demo=True)
        self.player.demo = False  # Exercise the real queue without starting services.
        self.addCleanup(self.player.close)

    def test_pending_before_worker_rejects_second_audio_command(self):
        for action in AUDIO_ACTIONS - {"seek"}:
            with self.subTest(action=action):
                self.player.update(audio_pending=False)
                value = 5 if action == 'volume' else None
                if action == 'station':
                    value = self.player.snapshot()['stations'][0]['id']
                self.player.submit(action, value)
                self.assertTrue(self.player.snapshot()['audio_pending'])
                self.player.submit(action, value)
                self.assertEqual(self.player.commands.qsize(), 1)
                self.assertEqual(self.player.commands.get_nowait()[0], action)

    def test_queue_full_releases_pending_and_allows_retry(self):
        with patch.object(self.player.commands, 'put_nowait', side_effect=queue.Full):
            self.player.submit('toggle')
        self.assertFalse(self.player.snapshot()['audio_pending'])
        self.player.submit('toggle')
        self.assertEqual(self.player.commands.qsize(), 1)

    def test_busy_rejects_audio_without_latching_pending(self):
        self.player.update(busy=True)
        self.player.submit('stop')
        self.assertTrue(self.player.commands.empty())
        self.assertFalse(self.player.snapshot()['audio_pending'])
        self.player.update(busy=False)
        self.player.submit('stop')
        self.assertEqual(self.player.commands.qsize(), 1)

    def run_once(self, execute):
        with patch.object(self.player, 'refresh_preferences'), \
                patch.object(self.player, 'refresh_stations'), \
                patch.object(self.player, 'execute', side_effect=execute), \
                patch.object(self.player, 'poll', side_effect=self.player.stopping.set), \
                patch.object(self.player, 'publish_status'):
            self.player.run()

    def test_completion_and_failure_both_release_pending(self):
        for failed in (False, True):
            with self.subTest(failed=failed):
                self.player.stopping.clear()
                self.player.submit('toggle')

                def execute(*_):
                    if failed:
                        self.player.stopping.set()
                        raise OSError('fixture failure')

                self.run_once(execute)
                self.assertFalse(self.player.snapshot()['audio_pending'])
                self.assertFalse(self.player.snapshot()['busy'])

    def test_volume_runs_without_busy_and_releases_pending(self):
        self.player.update(state="playing")
        self.player.submit("volume", 5)
        observed = []
        execute = self.player.execute

        def record_then_execute(action, value):
            observed.append(self.player.snapshot())
            return execute(action, value)

        with patch.object(self.player.spotify, "control") as control:
            self.run_once(record_then_execute)
        control.assert_called_once_with("volume", 55)
        self.assertTrue(observed[0]["audio_pending"])
        self.assertTrue(observed[0]["quiet_audio_pending"])
        self.assertFalse(observed[0]["busy"])
        state = self.player.snapshot()
        self.assertEqual((state["volume"], state["state"]), (55, "playing"))
        self.assertFalse(state["audio_pending"])
        self.assertFalse(state["quiet_audio_pending"])

    def test_idle_poll_does_not_clear_newly_queued_audio(self):
        def queue_arrival(*_, **__):
            self.player.submit('toggle')
            raise queue.Empty

        with patch.object(self.player.commands, 'get', side_effect=queue_arrival):
            self.run_once(lambda *_: None)
        self.assertTrue(self.player.snapshot()['audio_pending'])
        self.assertEqual(self.player.commands.qsize(), 1)
