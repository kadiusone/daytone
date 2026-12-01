import os
import unittest
from pathlib import Path
from unittest.mock import patch

from kadius_clock.app import UI
from kadius_clock.core import load_config
from kadius_clock.palettes import PALETTES
from kadius_clock.player import Player


def luminance(rgb):
    values = [x / 255 for x in rgb]
    values = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in values]
    return sum(x * weight for x, weight in zip(values, (0.2126, 0.7152, 0.0722)))


class ReadabilityTests(unittest.TestCase):
    def test_day_text_contrast(self):
        for theme, palette in PALETTES.items():
            pairs = [(foreground, background)
                     for foreground in ('text', 'muted', 'accent', 'warning', 'error')
                     for background in ('background', 'surface')]
            pairs.append(('on_accent', 'accent'))
            for foreground, background in pairs:
                with self.subTest(theme=theme, foreground=foreground, background=background):
                    low, high = sorted(luminance(getattr(palette, role)) for role in (foreground, background))
                    self.assertGreaterEqual((high + 0.05) / (low + 0.05), 4.5)

    def test_clock_cells_do_not_shift_with_digits_or_fallback_font(self):
        os.environ['SDL_VIDEODRIVER'] = 'dummy'
        cfg = load_config(Path(__file__).resolve().parents[1] / 'config/clock.json')
        player = Player(cfg, demo=True)
        ui = UI(cfg, player, windowed=True)
        self.addCleanup(player.close)
        self.addCleanup(ui.pg.quit)
        self.addCleanup(ui.station_logos.close)
        for size in (24, 80, 116):
            surfaces = [ui.clock_surface(time, size) for time in ('11:11', '20:08', '00:00', '88:88')]
            self.assertEqual(len({surface.get_size() for surface in surfaces}), 1)
            self.assertTrue(all(surface.get_bounding_rect().width <= surface.get_width()
                                for surface in surfaces))
        # Selected settings tabs must retain their complete navigation labels.
        review_font = Path('/tmp/daytone-review-DejaVuSans.ttf')
        if review_font.is_file():
            ui.fonts[18] = ui.pg.font.Font(str(review_font), 18)
        fitted = []
        fit_text = ui.fit_text

        def capture_label(value, size, width):
            result = fit_text(value, size, width)
            fitted.append(result)
            return result

        with patch.object(ui, 'fit_text', side_effect=capture_label):
            for label in ('Jasność', 'Ochrona'):
                ui.button((0, 0, 106, 48), label, 'settings_page', selected=True)
        self.assertEqual(fitted, ['Jasność', 'Ochrona'])
