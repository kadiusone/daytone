import os
import queue
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

from kadius_clock.core import load_config
from kadius_clock.player import Player
from kadius_clock.stations import StationStore

BASE = Path(__file__).resolve().parents[1]
DAY = datetime(2026, 11, 25, 12)


class StationOrderUiTests(unittest.TestCase):
    def setUp(self):
        os.environ['SDL_VIDEODRIVER'] = 'dummy'
        os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
        from kadius_clock.app import UI
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cfg = load_config(BASE / 'config/clock.json')
        self.cfg['state_dir'] = self.temp.name
        self.player = Player(self.cfg, demo=True)
        self.player.mpd = Mock()
        self.ui = UI(self.cfg, self.player, windowed=True)
        self.addCleanup(self.ui.pg.quit)
        self.addCleanup(self.ui.station_logos.close)
        self.ui.station_list = True
        self.populate(13)

    def populate(self, count):
        seed = [dict(name=f'Radio Żółć {i + 1}', url=f'https://example.com/{i}') for i in range(count)]
        self.store = StationStore(Path(self.temp.name) / f'stations-{count}.json', seed)
        self.player.station_store = self.store
        self.player.station_revision = 0
        self.player.update(stations=[], station=None, source='radio', state='stopped')
        self.player.refresh_stations()
        self.ids = [s['id'] for s in self.player.snapshot()['stations']]
        self.player.update(station=0 if count else None, state='playing' if count else 'stopped')
        self.ui.page = 0
        self.ui.reorder_selected = None

    def render(self):
        self.ui.render(DAY)

    def button(self, action, predicate=lambda value: True):
        return next((rect, value) for rect, name, value in self.ui.buttons
                    if name == action and predicate(value))

    def hit(self, action, predicate=lambda value: True):
        rect, value = self.button(action, predicate)
        self.ui.touch(rect.center)
        return value

    def enter(self):
        self.render()
        self.hit('reorder_mode')
        self.render()
        self.assertTrue(self.ui.reorder_mode)

    def test_zero_one_hundred_counts_and_nonoverlapping_touch_targets(self):
        for count in (0, 1, 100):
            with self.subTest(count=count):
                self.populate(count)
                self.ui.reorder_mode = True
                if count:
                    self.ui.reorder_selected = self.ids[0]
                self.render()
                self.assertEqual(sum(a == 'reorder_select' for _, a, _ in self.ui.buttons), min(5, count))
                self.assertNotIn('station', [a for _, a, _ in self.ui.buttons])
                if count < 2:
                    self.assertNotIn('reorder_move', [a for _, a, _ in self.ui.buttons])
                for index, (rect, action, _) in enumerate(self.ui.buttons):
                    self.assertTrue(self.ui.canvas.get_rect().contains(rect), action)
                    self.assertGreaterEqual(rect.width, 48, action)
                    self.assertGreaterEqual(rect.height, 48, action)
                    for other, _, _ in self.ui.buttons[index + 1:]:
                        self.assertFalse(rect.colliderect(other), (action, rect, other))
                if count == 100:
                    self.ui.page = 19
                    self.ui.reorder_selected = self.ids[-1]
                    self.render()
                    self.assertEqual(sum(a == 'reorder_select' for _, a, _ in self.ui.buttons), 5)
                    self.assertNotIn('page', [a for _, a, v in self.ui.buttons if v == 1])
                    self.assertEqual([v[1] for _, a, v in self.ui.buttons if a == 'reorder_move'], [-1])

    def test_enter_select_exit_restore_dense_without_audio_or_save(self):
        self.ui.save_preferences({'station_layout': 'dense'}, self.ui.preferences_document['revision'])
        with patch.object(self.player, 'submit', wraps=self.player.submit) as submit:
            self.enter()
            self.hit('reorder_select')
            self.render()
            self.hit('reorder_mode')
            self.render()
            self.assertFalse(self.ui.reorder_mode)
            self.assertEqual(self.ui.station_layout, 'dense')
            self.assertEqual(sum(a == 'station' for _, a, _ in self.ui.buttons), 12)
            submit.assert_not_called()
        self.assertEqual(self.store.read()['revision'], 1)
        self.assertEqual(self.player.mpd.mock_calls, [])

    def test_move_fifth_to_sixth_tracks_selected_station_across_pages(self):
        self.enter()
        selected = self.ids[4]
        self.hit('reorder_select', lambda value: value == selected)
        self.render()
        with patch.object(self.player, 'submit', wraps=self.player.submit) as submit:
            captured = self.hit('reorder_move', lambda value: value[1] == 1)
            expected = self.ids[:]
            expected[4], expected[5] = expected[5], expected[4]
            self.assertEqual(captured, (selected, 1, self.ids, 1))
            submit.assert_called_once_with('reorder', (expected, 1))
        self.render()
        self.assertEqual(self.ui.page, 1)
        self.assertEqual(self.ui.reorder_selected, selected)
        self.assertIn(selected, [v for _, a, v in self.ui.buttons if a == 'reorder_select'])
        self.assertEqual([s['id'] for s in self.store.read()['stations']], expected)
        self.assertEqual(self.player.snapshot()['station_id'], self.ids[0])
        self.assertEqual(self.player.mpd.mock_calls, [])

    def test_production_submit_queues_once_and_pending_disables_repeat(self):
        self.enter()
        self.hit('reorder_select')
        self.render()
        rect, _ = self.button('reorder_move', lambda value: value[1] == 1)
        with patch.object(self.player, 'demo', False):
            self.ui.touch(rect.center)
            self.assertTrue(self.player.snapshot()['reorder_pending'])
            self.ui.touch(rect.center)  # The second event can precede the next render.
            self.assertEqual(self.player.commands.qsize(), 1)
            self.assertEqual(self.store.read()['revision'], 1)
            self.render()
            actions = {a for _, a, _ in self.ui.buttons}
            self.assertFalse({'reorder_move', 'reorder_select', 'reorder_mode', 'page'} & actions)
        action, value = self.player.commands.get_nowait()
        self.assertEqual(action, 'reorder')
        self.player.execute(action, value)
        self.assertFalse(self.player.snapshot()['reorder_pending'])
        self.assertEqual(self.store.read()['revision'], 2)
        self.assertEqual(self.player.mpd.mock_calls, [])

    def test_stale_render_uses_captured_revision_and_refreshes_after_conflict(self):
        self.enter()
        self.hit('reorder_select')
        self.render()
        rect, value = self.button('reorder_move', lambda value: value[1] == 1)
        self.assertEqual(value[3], 1)
        latest = self.store.reorder(self.ids[::-1], 1)
        self.player.refresh_stations()  # Newer state exists, but buttons still show revision1.
        with patch.object(self.store, 'reorder', wraps=self.store.reorder) as reorder:
            self.ui.touch(rect.center)
            expected = self.ids[:]
            expected[0], expected[1] = expected[1], expected[0]
            reorder.assert_called_once_with(expected, 1)
        self.assertEqual(self.store.read(), latest)
        state = self.player.snapshot()
        self.assertEqual(state['stations'], latest['stations'])
        self.assertEqual(state['stations_revision'], 2)
        self.assertFalse(state['reorder_pending'])
        self.assertIn('Odświeżono', state['reorder_error'])
        self.render()
        self.assertTrue(any(a == 'reorder_move' for _, a, _ in self.ui.buttons))
        self.assertEqual(self.player.mpd.mock_calls, [])

    def test_conflict_with_failed_refresh_reports_change_not_refreshed(self):
        self.enter()
        self.hit('reorder_select')
        self.render()
        before = self.player.snapshot()
        latest = self.store.reorder(self.ids[::-1], 1)
        with patch.object(self.player, 'refresh_stations', side_effect=OSError('unreadable')):
            self.player.reorder_stations(self.ids, 1)
        state = self.player.snapshot()
        self.assertFalse(state['reorder_pending'])
        self.assertIn('została zmieniona', state['reorder_error'])
        self.assertIn('Nie odświeżono danych', state['reorder_error'])
        self.assertNotIn('Odświeżono dane', state['reorder_error'])
        self.assertEqual(self.store.read(), latest)
        self.assertEqual(state['stations'], before['stations'])
        self.assertEqual(self.player.mpd.mock_calls, [])

    def test_saved_order_with_failed_refresh_keeps_document_and_says_not_refreshed(self):
        self.enter()
        self.hit('reorder_select')
        self.render()
        with patch.object(self.player, 'refresh_stations', side_effect=OSError('unreadable')):
            self.player.reorder_stations(self.ids[::-1], 1)
        state = self.player.snapshot()
        self.assertFalse(state['reorder_pending'])
        self.assertIn('Zapisano kolejność', state['reorder_error'])
        self.assertIn('nie odświeżono listy', state['reorder_error'])
        self.assertNotIn('Nie zapisano kolejności', state['reorder_error'])
        document = self.store.read()
        self.assertEqual(document['revision'], 2)
        self.assertEqual([s['id'] for s in document['stations']], self.ids[::-1])
        self.assertEqual(self.player.mpd.mock_calls, [])

    def test_save_and_queue_failure_reset_pending_and_allow_retry(self):
        self.enter()
        self.hit('reorder_select')
        self.render()
        before = self.store.read()
        with patch.object(self.store, 'reorder', side_effect=OSError('disk full')):
            self.hit('reorder_move', lambda value: value[1] == 1)
        self.assertEqual(self.store.read(), before)
        self.assertFalse(self.player.snapshot()['reorder_pending'])
        self.assertIn('Nie zapisano', self.player.snapshot()['reorder_error'])
        self.render()
        with patch.object(self.player, 'demo', False), patch.object(self.player.commands, 'put_nowait', side_effect=queue.Full):
            self.hit('reorder_move', lambda value: value[1] == 1)
        self.assertFalse(self.player.snapshot()['reorder_pending'])
        self.assertIn('Poczekaj', self.player.snapshot()['reorder_error'])
        self.render()
        self.hit('reorder_move', lambda value: value[1] == 1)
        self.assertEqual(self.store.read()['revision'], 2)
        self.assertFalse(self.player.snapshot()['reorder_pending'])
        self.assertFalse(self.player.snapshot()['reorder_error'])
