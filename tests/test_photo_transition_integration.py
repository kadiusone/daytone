import io
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from kadius_clock.app import UI
from kadius_clock.core import atomic_json, load_config
from kadius_clock.photos import PhotoAlbum
from kadius_clock.player import Player
from kadius_clock.preferences import DISPLAY_FILE, Preferences


class PhotoTransitionIntegrationTests(unittest.TestCase):
    def test_legacy_crossfade_and_touchscreen_changes_reach_renderer_after_restart(self):
        cfg = load_config(Path(__file__).resolve().parents[1] / 'config/clock.json')
        with tempfile.TemporaryDirectory() as state, patch.dict('os.environ', {
            'SDL_VIDEODRIVER': 'dummy', 'SDL_AUDIODRIVER': 'dummy', 'PYGAME_HIDE_SUPPORT_PROMPT': '1',
        }):
            cfg.update(state_dir=state, backlight=dict(cfg['backlight'], path=''))
            atomic_json(Path(state) / 'display-v4.json', dict(
                revision=7, saver_mode='photos', saver_enabled=True, saver_seconds=60,
                photo_interval=15, photo_shuffle=False, night_mode='off',
            ))
            album = PhotoAlbum(state)
            for size, color in (((400, 600), 'red'), ((800, 400), 'blue')):
                source = io.BytesIO()
                Image.new('RGB', size, color).save(source, 'PNG')
                album.add(source.getvalue())

            def run_show(save=None):
                # Recreate both objects from disk; don't start audio/network workers.
                ui = UI(cfg, Player(cfg), windowed=True)
                now = datetime(2026, 11, 23, 12)
                try:
                    def sample(tick):
                        with patch('kadius_clock.app.time.monotonic', return_value=tick):
                            ui.render(now)
                        return ui.canvas.get_at((400, 240))[:3]

                    sample(100)
                    frames = tuple(sample(tick) for tick in (160, 175, 175.3, 176, 178))
                    if save is not None:
                        # Wake the slideshow, open Settings and tap the actual buttons.
                        with patch('kadius_clock.app.time.monotonic', return_value=179):
                            ui.touch((400, 240))
                            ui.render(now)
                            for action, value in (('settings', None), ('photo_transition', save),
                                                  ('settings_save', None)):
                                button = next(rect for rect, name, arg in ui.buttons
                                              if name == action and arg == value)
                                ui.touch(button.center)
                                ui.render(now)
                    return frames
                finally:
                    ui.pg.quit()

            legacy = run_show(save='none')
            first, boundary, blended, second, settled = legacy
            self.assertEqual(second, settled)
            self.assertEqual({first.index(max(first)), second.index(max(second))}, {0, 2})
            self.assertGreater(min(max(first), max(second)), 200)
            self.assertEqual(boundary, first)
            self.assertGreater(blended[0], 50)
            self.assertGreater(blended[2], 50)

            with self.subTest(restarted_with='none'):
                self.assertEqual(run_show(save='crossfade'), (first, second, second, second, second))
            with self.subTest(restarted_with='crossfade'):
                self.assertEqual(run_show(), legacy)
            with self.subTest(custom_duration=2):
                store = Preferences(Path(state) / DISPLAY_FILE, cfg)
                store.save({'photo_transition_seconds': 2}, store.read()['revision'])
                start, boundary, _, midpoint, end = run_show(save='none')
                self.assertEqual((start, boundary, end), (first, first, second))
                self.assertGreater(midpoint[0], 100)
                self.assertGreater(midpoint[2], 100)
                self.assertEqual(store.read()['photo_transition_seconds'], 2)
                self.assertEqual(run_show(), (first, second, second, second, second))
