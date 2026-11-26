import os
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from kadius_clock.core import atomic_json, load_config
from kadius_clock.player import Player
from kadius_clock.preferences import DISPLAY_FILE, Preferences, PreferencesConflict

ROOT = Path(__file__).resolve().parents[1]
DAY = datetime(2026, 11, 24, 12)


class StationViewTests(unittest.TestCase):
    def setUp(self):
        os.environ['SDL_VIDEODRIVER'] = 'dummy'
        os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
        from kadius_clock.app import UI
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cfg = load_config(ROOT / 'config/clock.json')
        self.cfg['state_dir'] = self.temp.name
        self.player = Player(self.cfg, demo=True)
        self.player.update(source='radio', state='playing')
        self.ui = UI(self.cfg, self.player, windowed=True)
        self.addCleanup(self.ui.pg.quit)
        self.addCleanup(self.ui.station_logos.close)
        self.ui.station_list = True
        self.populate(100)

    def populate(self, count):
        self.player.update(stations=[dict(id=f'{i:032x}', name=f'Polskie Radio Żółć — stacja {i + 1}',
                                         url=f'https://example.com/{i}', cover='') for i in range(count)],
                           station=count - 1 if count else None)

    def layout(self, key):
        document = self.player.snapshot()['display_settings']
        self.player.update(display_settings=dict(document, station_layout=key, revision=document['revision'] + 1))
        self.ui.render(DAY)

    def hit(self, action, value=None):
        rect = next(rect for rect, a, v in self.ui.buttons if a == action and (value is None or value == v))
        self.ui.touch(rect.center)

    def test_page_capacity_bounds_hitboxes_and_empty_list_for_all_layouts(self):
        for key, capacity in [('list', 5), ('tiles', 6), ('dense', 12)]:
            for count in (0, 1, 100):
                with self.subTest(layout=key, count=count):
                    self.populate(count)
                    self.ui.page = 0
                    self.layout(key)
                    buttons = self.ui.buttons
                    self.assertEqual(sum(a == 'station' for _, a, _ in buttons), min(count, capacity))
                    for index, (rect, action, _) in enumerate(buttons):
                        self.assertTrue(self.ui.canvas.get_rect().contains(rect), action)
                        self.assertGreaterEqual(rect.width, 48, action)
                        self.assertGreaterEqual(rect.height, 48, action)
                        for other, _, _ in buttons[index + 1:]:
                            self.assertFalse(rect.colliderect(other), (key, rect, other))
                    self.assertFalse({'previous', 'next', 'toggle', 'stop', 'volume'} & {a for _, a, _ in buttons})

    def test_open_on_selected_id_layout_anchor_and_shrinking_catalog(self):
        for key, capacity in [('list', 5), ('tiles', 6), ('dense', 12)]:
            self.populate(100)
            self.layout(key)
            self.ui.show_station_page()
            self.ui.render(DAY)
            self.assertIn(self.player.snapshot()['station_id'], [v for _, a, v in self.ui.buttons if a == 'station'])
            self.assertEqual(self.ui.page, 99 // capacity)
            self.populate(1)
            self.ui.render(DAY)
            self.assertEqual(self.ui.page, 0)
        self.populate(100)
        self.layout('list')
        self.ui.page = 7
        self.ui.render(DAY)
        self.hit('station_layout', 'dense')
        self.ui.render(DAY)
        self.assertEqual(self.ui.page, 35 // 12)

    def test_switch_page_and_back_do_not_submit_audio_but_station_uses_id(self):
        self.ui.render(DAY)
        with patch.object(self.player, 'submit') as submit:
            self.hit('station_layout', 'tiles')
            self.ui.render(DAY)
            self.hit('page', 1)
            self.ui.render(DAY)
            self.hit('stations')
            self.assertFalse(self.ui.station_list)
            submit.assert_not_called()
            self.ui.render(DAY)
            self.assertIn('toggle', [a for _, a, _ in self.ui.buttons])
            self.hit('stations')
            self.ui.render(DAY)
            identifier = next(v for _, a, v in self.ui.buttons if a == 'station')
            self.hit('station', identifier)
            submit.assert_called_once_with('station', identifier)
            self.assertFalse(self.ui.station_list)

    def test_selection_distinguishes_stopped_radio_and_spotify(self):
        self.populate(1)
        for source, state, selected, playing in [('radio', 'playing', True, True),
                                                ('radio', 'stopped', True, False),
                                                ('spotify', 'playing', False, False)]:
            self.player.update(source=source, state=state)
            with patch.object(self.ui, 'station_card', wraps=self.ui.station_card) as card:
                self.ui.render(DAY)
                self.assertEqual(card.call_args.args[2:], (selected, playing))

    def test_errors_have_their_own_space_and_controls_still_work(self):
        self.layout('dense')
        self.player.update(error='Brak połączenia. Spróbuj ponownie za chwilę.')
        with patch.object(self.ui, 'wrapped_text', wraps=self.ui.wrapped_text) as draw:
            self.ui.render(DAY)
            error = next(call for call in draw.call_args_list if call.args[0].startswith('Brak połączenia'))
            x, y = error.args[1]
            width = error.args[3]
            box = self.ui.pg.Rect(x, y, width, 40)
            for rect, _, _ in self.ui.buttons:
                self.assertFalse(box.colliderect(rect))
        self.hit('page', 1)
        self.ui.render(DAY)
        self.assertEqual(self.ui.page, 1)

    def test_layout_survives_restart_and_stale_or_failed_save_preserves_preference(self):
        path = Path(self.temp.name) / DISPLAY_FILE
        self.ui.settings_path = path
        self.ui.render(DAY)
        self.hit('station_layout', 'tiles')
        self.ui.render(DAY)
        store = Preferences(path, self.cfg)
        self.assertEqual(store.read()['station_layout'], 'tiles')
        restarted = Player(self.cfg)
        self.assertEqual(restarted.snapshot()['display_settings']['station_layout'], 'tiles')
        store.save({'station_layout': 'dense'}, 1)
        self.assertFalse(self.ui.save_preferences({'station_layout': 'list'}, 1))
        self.assertEqual(store.read()['station_layout'], 'dense')
        restarted.refresh_preferences()
        self.player.update(display_settings=restarted.snapshot()['display_settings'])
        self.ui.render(DAY)
        with patch('kadius_clock.preferences.atomic_json', side_effect=PermissionError):
            self.hit('station_layout', 'list')
        self.ui.render(DAY)
        self.assertEqual(self.ui.station_layout, 'dense')
        self.assertTrue(self.ui.settings_error)

    def test_settings_layout_cancel_and_save(self):
        self.ui.render(DAY)
        self.hit('settings')
        self.ui.render(DAY)
        self.hit('settings_page', 3)
        self.ui.render(DAY)
        self.hit('settings_station_layout', 'dense')
        self.hit('settings_cancel')
        self.ui.render(DAY)
        self.assertEqual(self.ui.station_layout, 'list')
        self.hit('settings')
        self.ui.render(DAY)
        self.hit('settings_page', 3)
        self.ui.render(DAY)
        self.hit('settings_station_layout', 'tiles')
        self.hit('settings_save')
        self.ui.render(DAY)
        self.assertEqual(self.ui.station_layout, 'tiles')

    def test_slow_logo_download_does_not_block_navigation_or_queue_the_catalog(self):
        started, release, finished = threading.Event(), threading.Event(), threading.Event()
        def slow_logo(url):
            started.set()
            release.wait(timeout=3)
            finished.set()
            return (1, 1), bytes((255, 255, 255, 255))
        stations = [dict(station, cover=f'https://example.com/logo/{index}')
                    for index, station in enumerate(self.player.snapshot()['stations'])]
        self.player.update(stations=stations)
        self.ui.station_logos.enabled = True
        with patch('kadius_clock.station_art.load_logo', side_effect=slow_logo):
            try:
                self.ui.render(DAY)
                self.assertTrue(started.wait(timeout=1))
                self.assertFalse(finished.is_set())
                self.assertEqual(len(self.ui.station_logos.wanted), 5)
                self.hit('page', 1)
                self.ui.render(DAY)
                self.assertEqual(self.ui.page, 1)
                self.assertFalse(finished.is_set())
                self.assertEqual(self.ui.station_logos.wanted, tuple(s['cover'] for s in stations[5:10]))
                self.assertEqual(self.ui.logo_surfaces, {})
            finally:
                self.ui.station_logos.close()
                release.set()
                self.ui.station_logos.worker.join(timeout=2)


class StationLayoutPreferenceTests(unittest.TestCase):
    def test_legacy_default_invalid_layout_and_conflict_preserve_data(self):
        cfg = load_config(ROOT / 'config/clock.json')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / DISPLAY_FILE
            atomic_json(path, dict(revision=9, saver_seconds=120, day_percent=67))
            store = Preferences(path, cfg)
            self.assertEqual(store.read()['station_layout'], 'list')
            before = path.read_bytes()
            for invalid in ('grid', '', None, False, [], {}):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    store.save({'station_layout': invalid}, 9)
                self.assertEqual(path.read_bytes(), before)
            saved = store.save({'station_layout': 'dense'}, 9)
            self.assertEqual(saved['day_percent'], 67)
            self.assertEqual(saved['saver_seconds'], 120)
            with self.assertRaises(PreferencesConflict):
                store.save({'station_layout': 'tiles'}, 9)
            self.assertEqual(store.read(), saved)
