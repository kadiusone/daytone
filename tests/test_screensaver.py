import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

from PIL import Image
from kadius_clock.core import Backlight, atomic_json, load_config
from kadius_clock.palettes import PALETTES
from kadius_clock.player import Player
from kadius_clock.preferences import COLOR_THEME_FILE, DISPLAY_FILE, ColorTheme, Preferences, PreferencesConflict, defaults

ROOT = Path(__file__).resolve().parents[1]
DAY = datetime(2026, 11, 23, 12)
NIGHT = datetime(2026, 11, 23, 23)


class SaverPreferencesTests(unittest.TestCase):
    def test_old_preferences_migrate_without_modifying_rollback_file(self):
        cfg = load_config(ROOT / 'config/clock.json')
        with tempfile.TemporaryDirectory() as directory:
            old, new = Path(directory) / 'display.json', Path(directory) / DISPLAY_FILE
            legacy = dict(revision=7, saver_enabled=True, saver_seconds=120, day_percent=63, night_percent=8)
            atomic_json(old, legacy)
            previous = old.read_bytes()
            store = Preferences(new, cfg, legacy_path=old)
            loaded = store.read()
            self.assertEqual((loaded['saver_day_percent'], loaded['saver_night_percent']), (63, 8))
            self.assertFalse(loaded['protection_enabled'])
            self.assertEqual(loaded['blank_after_minutes'], 0)
            saved = store.save(dict(protection_enabled=True, saver_day_percent=55), 7)
            self.assertEqual(saved['revision'], 8)
            self.assertEqual(old.read_bytes(), previous)
            self.assertEqual(Preferences(new, cfg, legacy_path=old).read(), saved)
            with self.assertRaises(PreferencesConflict):
                store.save(dict(protection_enabled=False), 7)

    def test_photo_settings_migrate_from_v2_without_changing_rollback_preferences(self):
        cfg = load_config(ROOT / 'config/clock.json')
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            old = folder / 'display-v2.json'
            atomic_json(old, {'revision': 7, 'day_percent': 63})
            previous = old.read_bytes()
            store = Preferences(folder / DISPLAY_FILE, cfg, legacy_path=folder / 'display.json')
            self.assertEqual(store.read()['saver_mode'], 'media')
            saved = store.save({'saver_mode': 'photos', 'photo_interval': 15}, 7)
            self.assertEqual((saved['day_percent'], saved['saver_mode'], saved['photo_interval']), (63, 'photos', 15))
            self.assertEqual(old.read_bytes(), previous)
            with self.assertRaises(ValueError):
                store.save({'photo_interval': 17}, 8)

    def test_shuffle_defaults_off_and_preserves_previous_photo_settings_for_rollback(self):
        cfg = load_config(ROOT / 'config/clock.json')
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            old = folder / 'display-v3.json'
            atomic_json(old, {'revision': 7, 'saver_mode': 'photos', 'photo_interval': 60})
            previous = old.read_bytes()
            store = Preferences(folder / DISPLAY_FILE, cfg)
            self.assertFalse(store.read()['photo_shuffle'])
            saved = store.save({'photo_shuffle': True}, 7)
            self.assertEqual((saved['saver_mode'], saved['photo_interval']), ('photos', 60))
            self.assertTrue(store.read()['photo_shuffle'])
            self.assertEqual(old.read_bytes(), previous)
            with self.assertRaises(ValueError):
                store.save({'photo_shuffle': 1}, 8)

    def test_photo_transition_migrates_from_v4_and_persists_without_changing_rollback_file(self):
        cfg = load_config(ROOT / 'config/clock.json')
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            old = folder / 'display-v4.json'
            legacy = dict(revision=7, saver_mode='photos', photo_interval=15, photo_shuffle=True,
                          day_percent=63, saver_day_percent=42, night_mode='on', station_layout='dense')
            atomic_json(old, legacy)
            previous = old.read_bytes()
            path = folder / DISPLAY_FILE
            store = Preferences(path, cfg)
            loaded = store.read()
            self.assertEqual(loaded['photo_transition'], 'crossfade')
            self.assertEqual({key: loaded[key] for key in legacy}, legacy)
            self.assertFalse(path.exists())
            saved = store.save({'photo_transition': 'none'}, 7)
            self.assertEqual(saved, dict(loaded, photo_transition='none', revision=8))
            self.assertEqual(Preferences(path, cfg).read(), saved)
            self.assertEqual(old.read_bytes(), previous)

    def test_both_photo_transitions_round_trip(self):
        cfg = load_config(ROOT / 'config/clock.json')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / DISPLAY_FILE
            for revision, mode in enumerate(('none', 'crossfade')):
                with self.subTest(mode=mode):
                    store = Preferences(path, cfg)
                    store.save({'photo_transition': mode}, revision)
                    self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['photo_transition'], mode)
                    reloaded = Preferences(path, cfg).read()
                    self.assertEqual(reloaded['photo_transition'], mode)
                    self.assertEqual(reloaded['revision'], revision + 1)

    def test_invalid_photo_transitions_preserve_previous_document(self):
        cfg = load_config(ROOT / 'config/clock.json')
        with tempfile.TemporaryDirectory() as directory:
            store = Preferences(Path(directory) / DISPLAY_FILE, cfg)
            self.assertEqual(store.read()['photo_transition'], 'crossfade')
            saved = store.save({'photo_transition': 'crossfade'}, 0)
            for value in ('slide', '', None, False, [], {}):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    store.save({'photo_transition': value}, 1)
                self.assertEqual(store.read(), saved)

    def test_invalid_protection_values_preserve_previous_document(self):
        cfg = load_config(ROOT / 'config/clock.json')
        with tempfile.TemporaryDirectory() as directory:
            store = Preferences(Path(directory) / DISPLAY_FILE, cfg)
            good = store.save(dict(protection_enabled=True, blank_after_minutes=15), 0)
            for field, value in [('protection_enabled', 'false'), ('protection_enabled', 1),
                                 ('blank_after_minutes', True), ('blank_after_minutes', 1),
                                 ('saver_day_percent', 0), ('saver_night_percent', 101)]:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    store.save({field: value}, 1)
                self.assertEqual(store.read(), good)


class ColorThemeTests(unittest.TestCase):
    def test_round_trip_and_fallback_keep_existing_display_preferences(self):
        cfg = load_config(ROOT / 'config/clock.json')
        with tempfile.TemporaryDirectory() as directory:
            display = Preferences(Path(directory) / DISPLAY_FILE, cfg)
            display.save({'day_percent': 63}, 0)
            display_bytes = display.path.read_bytes()
            path = Path(directory) / COLOR_THEME_FILE
            store = ColorTheme(path, cfg)
            self.assertEqual(store.read(), {'revision': 0, 'theme': 'dark'})
            self.assertFalse(path.exists())
            self.assertEqual(set(PALETTES), {'dark', 'amber', 'blue', 'light', 'red', 'purple', 'gold', 'light_blue'})
            for revision, theme in enumerate(PALETTES):
                with self.subTest(theme=theme):
                    stored = {'revision': revision + 1, 'theme': theme}
                    self.assertEqual(store.save({'theme': theme}, revision), stored)
                    self.assertEqual(ColorTheme(path, cfg).read(), stored)

            for fields in ({}, {'theme': 'future-theme'}, {'theme': []}):
                with self.subTest(fields=fields):
                    atomic_json(path, dict(revision=7, **fields))
                    original = path.read_bytes()
                    self.assertEqual(store.read(), {'revision': 7, 'theme': 'dark'})
                    self.assertEqual(path.read_bytes(), original)
                    invalid = fields.get('theme', None)
                    with self.assertRaises(ValueError):
                        store.save({'theme': invalid}, 7)
                    self.assertEqual(path.read_bytes(), original)

            self.assertEqual(store.save({'theme': 'amber'}, 7), {'revision': 8, 'theme': 'amber'})
            self.assertEqual(display.path.read_bytes(), display_bytes)


class ScreensaverTests(unittest.TestCase):
    def setUp(self):
        os.environ['SDL_VIDEODRIVER'] = 'dummy'
        os.environ['SDL_AUDIODRIVER'] = 'dummy'
        os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
        from kadius_clock.app import UI
        self.cfg = load_config(ROOT / 'config/clock.json')
        self.player = Player(self.cfg, demo=True)
        self.player.start()
        self.player.update(state='paused')
        self.ui = UI(self.cfg, self.player, windowed=True)
        self.addCleanup(self.ui.pg.quit)

    def configure(self, **fields):
        current = self.player.snapshot()['display_settings']
        self.player.update(display_settings=dict(current, **fields, revision=current['revision'] + 1))

    def render(self, tick, now=DAY):
        with patch('kadius_clock.app.time.monotonic', return_value=tick):
            self.ui.render(now)

    def bounds(self):
        image = Image.frombytes('RGB', (800, 480), self.ui.pg.image.tostring(self.ui.canvas, 'RGB'))
        return image.getbbox()

    def test_theme_preview_cancel_save_and_independent_screensaver(self):
        def tap(action, value=None):
            rect = next(rect for rect, name, argument in self.ui.buttons
                        if name == action and (value is None or value == argument))
            self.assertTrue(self.ui.canvas.get_rect().contains(rect))
            self.ui.touch(rect.center)
            self.render(100)

        with patch('kadius_clock.app.time.monotonic', return_value=100):
            self.render(100)
            tap('settings')
            tap('theme_settings')
            tap('theme_select', 'light_blue')
            self.assertEqual(self.ui.canvas.get_at((0, 0))[:3], PALETTES['light_blue'].background)
            self.assertEqual(self.player.snapshot()['color_theme']['theme'], 'dark')
            tap('theme_cancel')
            self.assertEqual(self.ui.canvas.get_at((0, 0))[:3], PALETTES['dark'].background)
            tap('theme_settings')
            tap('theme_select', 'light_blue')
            tap('theme_save')
            tap('settings_cancel')
            self.assertEqual(self.player.snapshot()['color_theme']['theme'], 'light_blue')
            self.assertEqual(self.ui.canvas.get_at((0, 0))[:3], PALETTES['light_blue'].background)
            self.render(161)
            self.assertTrue(self.ui.saver_active)
            self.assertEqual(self.ui.canvas.get_at((0, 0))[:3], (0, 0, 0))

    def test_photo_rotation_removal_and_live_metadata_with_night_protection(self):
        from kadius_clock.photos import PhotoAlbum

        self.configure(saver_mode='photos', photo_interval=15, protection_enabled=True, blank_after_minutes=15)
        with tempfile.TemporaryDirectory() as directory:
            album = self.ui.photo_album = PhotoAlbum(directory)
            self.render(100)
            self.render(160)
            self.assertIsNone(self.ui.photo_surface)
            self.assertIsNotNone(self.bounds())

            for color in ('red', 'green', 'blue'):
                source = io.BytesIO()
                Image.new('RGB', (800, 480), color).save(source, 'PNG')
                album.add(source.getvalue())
            first, second, third = album.ids()
            self.render(161)
            self.assertEqual(self.ui.photo_key[0], first)
            self.render(175)
            self.assertEqual(self.ui.photo_key[0], second)
            self.render(190)
            self.assertEqual(self.ui.photo_key[0], third)
            for photo_id in (third, first):
                album.path(photo_id).unlink()
            self.render(191)
            self.assertEqual(self.ui.photo_key[0], second)

            # Keep the same photo and position as playback starts.
            self.render(192, NIGHT)
            photo = self.ui.photo_surface
            bottom_pixel = self.ui.canvas.get_at((680, 438))[:3]
            self.player.update(state='playing', source='radio', title='Live title', artist='Live artist')
            with patch.object(self.ui, 'text', wraps=self.ui.text) as labels:
                self.render(192, NIGHT)
                self.assertIn('Live title', [call.args[0] for call in labels.call_args_list])
                self.assertIn('RADIO · Live artist', [call.args[0] for call in labels.call_args_list])
            self.assertTrue(self.ui.night)
            self.assertFalse(self.ui.screen_blank)
            self.assertEqual(self.bounds(), (0, 0, 800, 480))
            self.assertIs(self.ui.photo_surface, photo)
            blended = self.ui.canvas.get_at((680, 438))[:3]
            channel = bottom_pixel.index(max(bottom_pixel))
            self.assertGreater(blended[channel], 0)
            self.assertLess(blended[channel], bottom_pixel[channel])
            for tick in range(252, 792, 60):
                self.render(tick, NIGHT)
                self.assertEqual(self.bounds(), (0, 0, 800, 480))

            self.player.update(source='spotify', title='Next track', artist='New artist')
            with patch.object(self.ui, 'text', wraps=self.ui.text) as labels:
                self.render(1101, NIGHT)
                self.assertIn('Next track', [call.args[0] for call in labels.call_args_list])
                self.assertIn('SPOTIFY · New artist', [call.args[0] for call in labels.call_args_list])
            with patch('kadius_clock.app.time.monotonic', return_value=1102), patch.object(self.player, 'submit') as submit:
                self.ui.touch((170, 430))
                self.ui.render(NIGHT)
                submit.assert_not_called()
            self.assertFalse(self.ui.night)

            album.path(second).unlink()
            self.player.update(state='paused')
            self.render(1200)
            self.assertIsNone(self.ui.photo_surface)
            self.assertIsNotNone(self.bounds())
            self.render(2100)
            self.assertTrue(self.ui.screen_blank)

    def test_photo_crossfade_preserves_intervals_and_round_boundaries(self):
        self.check_photo_transitions('crossfade')

    def test_photos_switch_immediately_without_changing_intervals_or_round_boundaries(self):
        self.check_photo_transitions('none')

    def check_photo_transitions(self, transition):
        from kadius_clock.photos import PhotoAlbum

        def pixel():
            canvas = self.ui.canvas
            for corner in ((0, 0), (799, 0), (0, 479), (799, 479)):
                self.assertGreater(max(canvas.get_at(corner)[:3]), 100)
            return canvas.get_at((400, 240))[:3]

        with tempfile.TemporaryDirectory() as directory:
            album = self.ui.photo_album = PhotoAlbum(directory)
            channels = {}
            photos = [((400, 600), 'red'), ((800, 480), 'lime'), ((800, 400), 'blue')]
            for channel, (size, color) in enumerate(photos):
                source = io.BytesIO()
                Image.new('RGB', size, color).save(source, 'PNG')
                channels[album.add(source.getvalue())] = channel
            sorted_channels = [channels[photo_id] for photo_id in album.ids()]
            for shuffle in (False, True):
                for interval in (15, 30, 60):
                    with self.subTest(shuffle=shuffle, interval=interval):
                        self.configure(saver_mode='photos', photo_interval=interval, photo_shuffle=shuffle,
                                       protection_enabled=interval == 15, photo_transition=transition)
                        self.render(100)
                        self.render(160)
                        previous = pixel()
                        order = [previous.index(max(previous))]
                        for step in range(1, 6):
                            boundary = 160 + step * interval
                            self.render(boundary - 0.02)
                            self.assertEqual(self.ui.frame_interval(), 0.5)
                            self.assertEqual(pixel(), previous)
                            self.render(boundary)
                            self.assertEqual(self.ui.frame_interval(), 0.04 if transition == 'crossfade' else 0.5)
                            at_boundary = pixel()
                            self.render(boundary + 0.2)
                            early = pixel()
                            self.render(boundary + 0.4)
                            late = pixel()
                            self.render(boundary + 1)
                            self.assertEqual(self.ui.frame_interval(), 0.5)
                            current = pixel()
                            outgoing = previous.index(max(previous))
                            incoming = current.index(max(current))
                            order.append(incoming)
                            self.assertNotEqual(outgoing, incoming)
                            if transition == 'crossfade':
                                self.assertEqual(at_boundary, previous)
                                self.assertGreater(current[incoming], late[incoming])
                                self.assertGreater(late[incoming], early[incoming])
                                self.assertGreater(early[incoming], 0)
                                self.assertGreater(previous[outgoing], early[outgoing])
                                self.assertGreater(early[outgoing], late[outgoing])
                                self.assertGreater(late[outgoing], 0)
                            else:
                                self.assertEqual((at_boundary, early, late), (current, current, current))
                            previous = current
                        self.assertCountEqual(order[:3], sorted_channels)
                        self.assertCountEqual(order[3:], sorted_channels)
                        if not shuffle:
                            self.assertEqual(order, sorted_channels * 2)

    def test_daytime_idle_clock_and_passive_music_switch_do_not_wake(self):
        self.render(100)
        self.render(160)
        self.assertTrue(self.ui.saver_active)
        with patch.object(self.ui, 'fullscreen') as music:
            self.render(161)
            music.assert_not_called()
        self.player.update(state='playing')
        with patch.object(self.ui, 'fullscreen', wraps=self.ui.fullscreen) as music:
            self.render(162)
            music.assert_called_once()
            self.assertTrue(music.call_args.kwargs['passive'])
        self.player.update(state='stopped')
        self.render(163)
        self.assertTrue(self.ui.saver_active)
        self.assertEqual(self.ui.buttons, [])

    def test_moving_clock_and_cover_stay_inside_margins_and_shift_once_per_minute(self):
        self.configure(protection_enabled=True)
        for state in ('paused', 'playing'):
            self.player.update(state=state)
            self.ui.passive_since = None
            self.ui.last_playback = None
            self.render(100)
            self.render(160)
            first = self.bounds()
            self.render(219)
            self.assertEqual(self.bounds(), first)
            positions = []
            for tick in range(220, 160 + 60 * 10, 60):
                self.render(tick)
                box = self.bounds()
                self.assertIsNotNone(box)
                self.assertGreaterEqual(box[0], 24)
                self.assertGreaterEqual(box[1], 24)
                self.assertLessEqual(box[2], 776)
                self.assertLessEqual(box[3], 456)
                positions.append(box[:2])
            self.assertNotEqual(positions[0], first[:2])
            self.assertGreater(len(set(positions)), 4)

    def test_protection_off_keeps_clock_fixed_and_never_blanks(self):
        self.configure(protection_enabled=False, blank_after_minutes=15)
        self.render(100)
        self.render(160)
        first = self.bounds()
        self.render(1000)
        self.assertEqual(self.bounds(), first)
        self.assertFalse(self.ui.screen_blank)

    def test_saver_brightness_day_night_and_first_touch_restores_day(self):
        self.configure(day_percent=80, night_percent=7, saver_day_percent=45, saver_night_percent=3)
        with tempfile.TemporaryDirectory() as directory:
            light = Path(directory) / 'brightness'
            light.write_text('255')
            (light.parent / 'max_brightness').write_text('255')
            self.ui.backlight = Backlight(dict(path=str(light), day_percent=100, night_percent=4))
            self.render(100)
            self.assertEqual(light.read_text(), '204')
            self.render(160)
            self.assertEqual(light.read_text(), '115')
            self.render(161, NIGHT)
            self.assertEqual(light.read_text(), '8')
            with patch('kadius_clock.app.time.monotonic', return_value=162), patch.object(self.player, 'submit') as submit:
                self.ui.touch((170, 430))
                self.ui.render(NIGHT)
                submit.assert_not_called()
            self.assertEqual(light.read_text(), '204')
            self.render(192, NIGHT)
            self.assertEqual(light.read_text(), '8')

    def test_full_blanking_zeroes_light_without_audio_command_and_touch_wakes(self):
        self.configure(protection_enabled=True, blank_after_minutes=15, day_percent=80)
        with tempfile.TemporaryDirectory() as directory:
            light = Path(directory) / 'brightness'
            light.write_text('255')
            (light.parent / 'max_brightness').write_text('255')
            self.ui.backlight = Backlight(dict(path=str(light), day_percent=100, night_percent=4))
            self.render(100)
            self.render(999)
            self.assertFalse(self.ui.screen_blank)
            with patch.object(self.player, 'submit') as submit:
                self.render(1000)
                self.assertTrue(self.ui.screen_blank)
                self.assertIsNone(self.bounds())
                self.assertEqual(light.read_text(), '0')
                self.assertEqual(self.player.snapshot()['state'], 'paused')
                with patch('kadius_clock.app.time.monotonic', return_value=1001):
                    self.ui.touch((170, 430))
                    self.ui.render(DAY)
                submit.assert_not_called()
            self.assertFalse(self.ui.screen_blank)
            self.assertEqual(light.read_text(), '204')

    def test_playing_never_blanks_and_cover_stays_visible(self):
        self.configure(protection_enabled=True, blank_after_minutes=15, day_percent=80)
        with tempfile.TemporaryDirectory() as directory:
            light = Path(directory) / 'brightness'
            light.write_text('255')
            (light.parent / 'max_brightness').write_text('255')
            self.ui.backlight = Backlight(dict(path=str(light), day_percent=100, night_percent=4))
            for source, period in (('spotify', DAY), ('spotify', NIGHT), ('radio', DAY), ('radio', NIGHT)):
                with self.subTest(source=source, period=period):
                    self.player.update(source=source, state='playing')
                    self.ui.blank_since = None
                    self.render(100, period)
                    self.render(1000, period)
                    self.assertFalse(self.ui.screen_blank)
                    self.assertIsNotNone(self.bounds())
                    self.assertNotEqual(light.read_text(), '0')

    def test_music_start_from_blank_returns_to_visible_cover(self):
        self.configure(protection_enabled=True, blank_after_minutes=15, day_percent=80)
        self.render(100)
        self.render(1000)
        self.assertTrue(self.ui.screen_blank)
        self.player.update(state='playing')
        self.render(1001)
        self.assertFalse(self.ui.screen_blank)
        self.assertIsNotNone(self.bounds())

    def test_stop_restarts_full_blank_timeout(self):
        self.configure(protection_enabled=True, blank_after_minutes=15, day_percent=80)
        for source, period, stopped in (('spotify', DAY, 'paused'), ('spotify', DAY, 'stopped'),
                                        ('spotify', NIGHT, 'paused'), ('spotify', NIGHT, 'stopped'),
                                        ('radio', DAY, 'paused'), ('radio', DAY, 'stopped'),
                                        ('radio', NIGHT, 'paused'), ('radio', NIGHT, 'stopped')):
            with self.subTest(source=source, period=period, stopped=stopped):
                self.player.update(source=source, state='playing')
                self.ui.blank_since = None
                self.render(100, period)
                self.render(2000, period)
                self.assertFalse(self.ui.screen_blank)
                self.player.update(state=stopped)
                self.render(2001, period)
                self.assertFalse(self.ui.screen_blank)
                self.render(2001 + 15 * 60 - 1, period)
                self.assertFalse(self.ui.screen_blank)
                self.render(2001 + 15 * 60, period)
                self.assertTrue(self.ui.screen_blank)

    def test_night_saver_is_available_when_daytime_saver_is_disabled(self):
        self.configure(saver_enabled=False, protection_enabled=True)
        self.render(100)
        self.render(1000)
        self.assertFalse(self.ui.saver_active)
        self.render(1001, NIGHT)
        self.assertTrue(self.ui.night)
        self.assertEqual(self.ui.buttons, [])

    def test_unsaved_settings_are_never_replaced_by_blanking(self):
        self.configure(protection_enabled=True, blank_after_minutes=15)
        self.render(100)
        self.ui.settings_open = True
        self.render(1100, NIGHT)
        self.assertFalse(self.ui.screen_blank)
        self.assertFalse(self.ui.saver_active)
        self.assertFalse(self.ui.night)

    def test_touchscreen_photo_transition_choices_are_localized_and_saved(self):
        def tap(action, value=None):
            rect = next(rect for rect, name, argument in self.ui.buttons
                        if name == action and (value is None or value == argument))
            self.ui.touch(rect.center)
            self.render(100)

        def assert_choices(labels, selected):
            with patch.object(self.ui, 'button', wraps=self.ui.button) as button:
                self.render(100)
            choices = [call for call in button.call_args_list if call.args[2] == 'photo_transition']
            self.assertEqual([(call.args[3], self.ui.tr(call.args[1])) for call in choices],
                             list(zip(('none', 'crossfade'), labels)))
            self.assertEqual([call.args[3] for call in choices if call.kwargs['selected']], [selected])
            for rect, action, _ in self.ui.buttons:
                if action != 'photo_transition':
                    self.assertFalse(any(rect.colliderect(self.ui.pg.Rect(call.args[0])) for call in choices))

        with tempfile.TemporaryDirectory() as directory:
            cfg = dict(self.cfg, state_dir=directory, backlight=dict(self.cfg['backlight'], path=''))
            ui_type = type(self.ui)
            self.ui.settings_path = Path(directory) / DISPLAY_FILE
            self.render(100)
            tap('settings')
            self.assertNotIn('photo_transition', [action for _, action, _ in self.ui.buttons])
            tap('saver_mode', 'photos')
            for revision, language, labels, before, after in (
                (1, 'pl', ('Brak', 'Przenikanie'), 'crossfade', 'none'),
                (2, 'en', ('None', 'Crossfade'), 'none', 'crossfade'),
            ):
                with self.subTest(language=language):
                    self.player.update(touchscreen_language=dict(revision=revision, language=language))
                    assert_choices(labels, before)
                    tap('photo_transition', after)
                    assert_choices(labels, after)
                    self.assertEqual(self.player.snapshot()['display_settings']['photo_transition'], before)
                    tap('settings_save')

                    self.player = Player(cfg)
                    self.player.update(touchscreen_language=dict(revision=1, language=language))
                    self.ui = ui_type(cfg, self.player, windowed=True)
                    self.render(100)
                    tap('settings')
                    assert_choices(labels, after)

            tap('photo_transition', 'none')
            tap('settings_cancel')
            self.assertEqual(Preferences(self.ui.settings_path, cfg).read()['photo_transition'], 'crossfade')

    def test_touchscreen_settings_tabs_save_protection_and_saver_brightness(self):
        self.render(100)
        self.ui.touch((550, 30))
        self.render(101)
        self.ui.touch(next(rect.center for rect, action, value in self.ui.buttons
                           if action == 'settings_page' and value == 2))
        self.render(102)
        self.assertEqual(self.ui.settings_page, 2)
        self.ui.touch((680, 110))
        self.render(103)
        self.ui.touch((230, 240))
        self.ui.touch(next(rect.center for rect, action, value in self.ui.buttons
                           if action == 'settings_page' and value == 1))
        self.render(104)
        self.ui.touch((601, 185))
        self.render(105)
        self.ui.touch((680, 442))
        saved = self.player.snapshot()['display_settings']
        self.assertTrue(saved['protection_enabled'])
        self.assertEqual(saved['blank_after_minutes'], 15)
        self.assertEqual(saved['saver_day_percent'], 99)

    def test_brightness_drag_and_preview_restore_without_saving(self):
        self.render(100)
        self.ui.touch((550, 30))
        self.render(101)
        row = next(rect for rect, action, key in self.ui.buttons
                   if action == "brightness_slider" and key == "day_percent")
        preview = next(rect for rect, action, key in self.ui.buttons
                       if action == "brightness_preview" and key == "day_percent")
        before = self.player.snapshot()["display_settings"]
        self.ui.pointer("down", row.center, "finger")
        self.ui.pointer("move", (-50, 20), "finger")
        self.assertEqual(self.ui.settings_draft["day_percent"], 1)
        self.ui.pointer("down", (700, 442), "second")
        self.ui.pointer("up", (row.left + 12 + 211, 0), "finger")
        self.assertEqual(self.ui.settings_draft["day_percent"], 65)
        self.assertEqual(self.player.snapshot()["display_settings"], before)
        with patch.object(self.ui.backlight, "set_night", return_value=True) as light:
            self.player.demo = False
            with patch("kadius_clock.app.time.monotonic", return_value=102):
                self.ui.touch(preview.center)
            self.render(103)
            self.assertEqual(light.call_args.args[-1], 65)
            self.render(107)
            self.assertEqual(light.call_args.args[-1], before["day_percent"])
        self.ui.touch((100, 442))
        self.assertFalse(self.ui.settings_open)
        self.assertEqual(self.ui.settings_draft, before)
        self.assertEqual(self.player.snapshot()["display_settings"], before)

    def test_clock_surfaces_reuse_same_minute_and_limit_cache(self):
        first = self.ui.clock_surface("23:58", 144)
        self.assertIs(self.ui.clock_surface("23:58", 144), first)
        for minute in range(10):
            self.ui.clock_surface(f"00:{minute:02}", 144)
        self.assertEqual(len(self.ui.clock_surfaces), 6)
        self.assertIsNot(self.ui.clock_surface("23:58", 144), first)

    def test_clock_styles_fit_every_protected_position_and_stay_passive(self):
        from kadius_clock.preferences import CLOCK_STYLES

        self.player.update(state="paused", weather={})
        self.ui.passive_since = 100
        day = DAY.replace(hour=23, minute=58)
        for style in CLOCK_STYLES:
            self.player.update(saver_appearance=dict(revision=1, style=style, night_amber=True))
            state = self.player.snapshot()
            with patch.object(self.ui, "saver_position", wraps=self.ui.saver_position) as pos:
                self.ui.night_period = True
                self.ui.render_saver(state, day, 100, True)
            size = pos.call_args.args[0]
            for minute in range(9):
                point = self.ui.saver_position(size, 100 + minute * 60, True)
                self.assertTrue(self.ui.canvas.get_rect().contains(self.ui.pg.Rect(point, size)))
            self.assertFalse(self.ui.buttons)

    def test_demo_render_does_not_touch_configured_hardware(self):
        with tempfile.TemporaryDirectory() as directory:
            light = Path(directory) / 'brightness'
            light.write_text('42')
            self.cfg['backlight']['path'] = str(light)
            self.assertEqual(self.ui.backlight.cfg['path'], '')
            self.configure(protection_enabled=True, blank_after_minutes=15)
            self.render(100)
            self.render(1000)
            self.assertEqual(light.read_text(), '42')


if __name__ == '__main__':
    unittest.main()
