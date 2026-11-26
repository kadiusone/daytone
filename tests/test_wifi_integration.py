import os
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from kadius_clock.core import load_config
from kadius_clock.player import Player

ROOT = Path(__file__).resolve().parents[1]

class WifiIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config(ROOT / 'config/clock.json')
        self.player = Player(self.cfg, demo=True)

    def test_worker_updates_and_degrades_to_unknown(self):
        for failed in (False, True):
            self.player.stopping.clear()
            def read():
                self.player.stopping.set()
                if failed:
                    raise OSError('unreadable')
                return {'state': 'connected', 'signal': 75}
            with patch('kadius_clock.wifi.read_wifi', side_effect=read):
                self.player.wifi_resources()
            expected = {'state': 'unknown', 'signal': None} if failed else {'state': 'connected', 'signal': 75}
            self.assertEqual(self.player.snapshot()['wifi'], expected)

    def test_demo_and_render_never_read_system_wifi_and_passive_hides_icon(self):
        os.environ['SDL_VIDEODRIVER'] = 'dummy'
        os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
        from kadius_clock.app import UI
        with patch('kadius_clock.wifi.read_wifi', side_effect=AssertionError('UI must not read system')) as read:
            self.player.start()
            ui = UI(self.cfg, self.player, windowed=True)
            try:
                day = datetime(2026, 11, 25, 12)
                for full, settings, stations, reorder in ((False,False,False,False),(True,False,False,False),
                        (False,False,True,False),(False,False,True,True),(False,True,False,False)):
                    ui.full_player,ui.settings_open,ui.station_list,ui.reorder_mode = full,settings,stations,reorder
                    with patch.object(ui,'wifi_indicator',wraps=ui.wifi_indicator) as indicator:
                        ui.render(day)
                        indicator.assert_called_once()
                ui.settings_open=ui.station_list=ui.full_player=ui.reorder_mode=False
                ui.last_playback=None
                with patch('kadius_clock.app.time.monotonic',return_value=100): ui.render(day)
                with patch('kadius_clock.app.time.monotonic',return_value=160),patch.object(ui,'wifi_indicator') as indicator:
                    ui.render(day)
                    indicator.assert_not_called()
                read.assert_not_called()
            finally:
                ui.station_logos.close()
                ui.pg.quit()
