"""Independent DT-R03 checks: touch geometry, zero-audio states and the stop-Spotify menu."""
import os
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
DAY = datetime(2026, 11, 24, 12, 34)
NIGHT = DAY.replace(hour=23)
TRANSPORT = {"previous", "next", "toggle", "volume", "stop"}
DASHBOARD = {"settings", "night", "weather", "station", "spotify", "fullscreen",
             "previous", "toggle", "next", "stop", "volume", "stations"}
STATIONS = [{"id": f"fixture-{i}", "name": f"Stacja {i}", "url": f"https://example.invalid/{i}", "cover": ""}
            for i in range(13)]


class ControlsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        os.environ["SDL_AUDIODRIVER"] = "dummy"
        os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"

    def setUp(self):
        from kadius_clock.app import UI
        from kadius_clock.core import load_config
        from kadius_clock.player import Player
        self.cfg = load_config(BASE / "config/clock.json")
        self.player = Player(self.cfg, demo=True)
        self.player.start()
        self.ui = UI(self.cfg, self.player, windowed=True)
        self.addCleanup(self.ui.station_logos.close)
        self.addCleanup(self.ui.pg.quit)

    def render(self, now=DAY, tick=None):
        if tick is None:
            self.ui.render(now)
        else:
            with patch("kadius_clock.app.time.monotonic", return_value=tick):
                self.ui.render(now)
        return self.ui.buttons

    def actions(self, tick=None):
        self.render(tick=tick)
        return {name for _, name, _ in self.ui.buttons}

    def rect(self, action):
        self.render()
        matches = [rect for rect, name, _ in self.ui.buttons if name == action]
        self.assertTrue(matches, f"no hitbox for action {action!r}")
        return matches[0]

    def tap(self, action):
        self.ui.touch(self.rect(action).center)

    def touch_at(self, point, tick):
        with patch("kadius_clock.app.time.monotonic", return_value=tick):
            self.ui.touch(point)

    def configure(self, **fields):
        current = self.player.snapshot()["display_settings"]
        self.player.update(display_settings=dict(current, **fields, revision=current["revision"] + 1))

    def test_equal_transport_buttons_and_every_hitbox_at_least_48(self):
        for state in ({"source": "spotify", "state": "playing", "api": True},
                      {"source": "radio", "state": "playing"}):
            self.player.update(**state)
            for view in (False, True):
                self.ui.full_player = view
                for rect, action, _ in self.render():
                    self.assertGreaterEqual(rect.width, 48, (action, view))
                    self.assertGreaterEqual(rect.height, 48, (action, view))
                    if action in ("previous", "toggle", "next"):
                        self.assertEqual(rect.size, (80, 72))
                    if action in ("settings", "night"):
                        self.assertGreaterEqual(rect.width, 56)
                        self.assertGreaterEqual(rect.height, 48)

    def test_hitboxes_never_overlap(self):
        self.player.update(stations=STATIONS, station=0)
        for source in ("spotify", "radio"):
            self.player.update(source=source, state="playing", api=True)
            self.assert_no_overlap()
            self.ui.full_player = True
            self.assert_no_overlap()
            self.ui.full_player = False
            self.ui.station_list = True
            self.assert_no_overlap()
            self.ui.station_list = False
            for page in range(4):
                self.ui.settings_page = page
                self.ui.settings_open = True
                self.assert_no_overlap()
            self.ui.settings_open = False

    def assert_no_overlap(self):
        rects = [rect for rect, _, _ in self.render()]
        for index, first in enumerate(rects):
            for second in rects[index + 1:]:
                self.assertFalse(first.colliderect(second), f"{first} overlaps {second}")

    def test_boundary_taps_are_unambiguous(self):
        self.player.update(source="radio", state="playing")
        toggle = self.rect("toggle")
        with patch.object(self.player, "submit") as submit:
            self.ui.touch((toggle.right - 1, toggle.centery))
            submit.assert_called_once_with("toggle", None)
            submit.reset_mock()
            self.ui.touch((toggle.right, toggle.centery))
            submit.assert_not_called()

    def test_navigation_sends_no_audio(self):
        self.player.update(source="radio", state="playing", stations=STATIONS, station=0)
        with patch.object(self.player, "submit") as submit:
            self.tap("weather")
            self.tap("weather")
            self.tap("fullscreen")
            self.assertFalse(self.ui.settings_open)
            self.tap("fullscreen")
            self.tap("stations")
            self.render()
            self.assertIn("page", self.actions())
            self.tap("page")
            self.tap("stations")
            self.tap("settings")
            self.assertTrue(self.ui.settings_open)
            self.tap("settings_cancel")
            submit.assert_not_called()

    def test_radio_button_browses_until_a_station_is_selected(self):
        self.player.demo = False
        self.player.update(source="spotify", state="playing", stations=STATIONS)
        self.tap("stations")
        self.assertTrue(self.ui.station_list)
        self.tap("page")
        self.assertTrue(self.player.commands.empty())
        self.assertEqual(self.player.snapshot()["source"], "spotify")
        self.assertEqual(self.player.snapshot()["state"], "playing")
        self.tap("stations")
        self.assertFalse(self.ui.station_list)
        self.tap("stations")
        station_rect, identifier = next((rect, value) for rect, action, value in self.render()
                                        if action == "station")
        self.ui.touch(station_rect.center)
        self.assertEqual(self.player.commands.get_nowait(), ("station", identifier))
        self.assertFalse(self.ui.station_list)

    def test_volume_wait_preserves_player_appearance(self):
        self.player.demo = False
        for source, delta in (("spotify", 5), ("radio", -5)):
            with self.subTest(source=source):
                self.player.update(source=source, state="playing", audio_pending=False, quiet_audio_pending=False)
                self.render(tick=100)
                before = self.ui.pg.image.tostring(self.ui.canvas, "RGB")
                self.player.submit("volume", delta)
                self.assertEqual(self.player.commands.get_nowait(), ("volume", delta))
                self.render(tick=100)
                self.assertEqual(self.ui.pg.image.tostring(self.ui.canvas, "RGB"), before)

    def test_busy_blocks_audio_and_keeps_navigation(self):
        self.player.update(source="radio", state="playing", busy=True)
        with patch.object(self.player, "submit") as submit:
            for action in ("toggle", "previous", "next", "volume"):
                if action in self.actions():
                    self.tap(action)
            submit.assert_not_called()
        self.tap("settings")
        self.assertTrue(self.ui.settings_open)

    def test_disabled_controls_send_nothing(self):
        self.player.update(source="spotify", state="playing", api=False)
        self.render()
        self.assertNotIn("toggle", self.actions())
        with patch.object(self.player, "submit") as submit:
            for point in ((142, 430), (300, 430), (525, 430)):
                self.ui.touch(point)
            submit.assert_not_called()

    def test_second_tap_while_audio_pending_does_not_queue(self):
        self.player.demo = False
        self.player.update(source="radio", state="playing")
        point = self.rect("toggle").center
        self.ui.touch(point)
        self.ui.touch(point)
        self.assertEqual(self.player.commands.qsize(), 1)
        self.assertIs(self.player.snapshot().get("audio_pending"), True)
        self.render()
        with patch.object(self.player, "submit") as submit:
            self.ui.touch(point)
            submit.assert_not_called()

    def test_more_menu_stop_spotify_in_two_taps(self):
        self.player.update(source="spotify", state="playing")
        with patch.object(self.player, "submit", wraps=self.player.submit) as submit:
            self.tap("more")
            submit.assert_not_called()
            self.assertTrue(self.ui.more_open)
            self.assertEqual(self.actions(), {"stop", "more_cancel", "touchscreen_language"})
            rects = [rect for rect, _, _ in self.ui.buttons]
            for index, rect in enumerate(rects):
                self.assertGreaterEqual(rect.width, 48)
                self.assertGreaterEqual(rect.height, 48)
                for other in rects[index + 1:]:
                    self.assertFalse(rect.colliderect(other), f"{rect} overlaps {other}")
            self.tap("stop")
            submit.assert_called_once_with("stop", None)
        self.assertEqual(self.player.snapshot()["state"], "stopped")
        self.assertFalse(self.ui.more_open)
        with patch.object(self.player, "submit", wraps=self.player.submit) as submit:
            self.tap("spotify")
            submit.assert_called_once_with("spotify", None)

    def test_more_menu_cancel_sends_no_audio(self):
        self.player.update(source="spotify", state="playing")
        with patch.object(self.player, "submit") as submit:
            self.tap("more")
            self.assertTrue(self.ui.more_open)
            self.assertEqual(self.actions(), {"stop", "more_cancel", "touchscreen_language"})
            self.tap("more_cancel")
            submit.assert_not_called()
        self.assertFalse(self.ui.more_open)
        self.assertIn("more", self.actions())

    def test_more_menu_available_without_spotify_api(self):
        self.player.update(source="spotify", state="playing", api=False)
        self.assertIn("more", self.actions())
        self.tap("more")
        self.assertTrue(self.ui.more_open)
        self.assertIn("stop", self.actions())
        with patch.object(self.player, "submit", wraps=self.player.submit) as submit:
            self.tap("stop")
            submit.assert_called_once_with("stop", None)
        self.assertEqual(self.player.snapshot()["state"], "stopped")

    def test_more_menu_blocks_stop_while_busy_but_keeps_cancel(self):
        self.player.update(source="spotify", state="playing", busy=True)
        self.assertIn("more", self.actions())
        self.tap("more")
        self.assertTrue(self.ui.more_open)
        self.assertNotIn("stop", self.actions())
        self.assertIn("more_cancel", self.actions())
        with patch.object(self.player, "submit") as submit:
            self.ui.touch((552, 418))
            submit.assert_not_called()

    def test_more_menu_pending_blocks_stop_but_keeps_cancel(self):
        self.player.update(source="spotify", state="playing", audio_pending=True)
        self.tap("more")
        self.assertTrue(self.ui.more_open)
        self.assertNotIn("stop", self.actions())
        self.assertIn("more_cancel", self.actions())
        with patch.object(self.player, "submit") as submit:
            self.ui.touch((552, 418))
            submit.assert_not_called()

    def test_more_menu_stop_item_has_visible_label(self):
        from PIL import Image
        self.player.update(source="spotify", state="playing")
        self.tap("more")
        self.render()
        image = Image.frombytes("RGB", (800, 480), self.ui.pg.image.tostring(self.ui.canvas, "RGB"))
        left_of_square = image.crop((480, 400, 624, 436)).getcolors(1 << 24) or []
        lit = sum(count for count, color in left_of_square if sum(color) > 300)
        self.assertGreater(lit, 50, "menu stop item renders no text label")

    def test_error_banner_does_not_overlap_header_buttons(self):
        from PIL import Image
        self.player.update(source="radio", state="playing",
                           error="Nie można uruchomić radia. Spróbuj ponownie.")
        self.render()
        image = Image.frombytes("RGB", (800, 480), self.ui.pg.image.tostring(self.ui.canvas, "RGB"))
        from kadius_clock.app import ERROR
        header = image.crop((296, 80, 530, 128))
        panel = image.crop((296, 322, 776, 376))
        self.assertNotIn(ERROR, header.getdata())
        self.assertGreater(sum(pixel == ERROR for pixel in panel.getdata()), 50)

    def test_radio_more_menu_shows_the_panel_address_without_spotify_controls(self):
        address = "http://192.168.1.64:8080"
        self.player.update(source="radio", state="playing", panel_url=address)
        self.tap("more")
        self.assertEqual(self.actions(), {"more_cancel", "touchscreen_language"})
        with patch.object(self.ui, "text", wraps=self.ui.text) as draw_text:
            self.render()
            self.assertIn(address, [call.args[0] for call in draw_text.call_args_list])
            self.player.update(panel_url=None)
            draw_text.reset_mock()
            self.render()
            self.assertIn("Panel WWW jest niedostępny w sieci lokalnej.",
                          [call.args[0] for call in draw_text.call_args_list])

    def test_touchscreen_language_switches_immediately_and_ignores_older_snapshot(self):
        self.tap("more")
        self.render()
        english = next(rect for rect, action, value in self.ui.buttons
                       if action == "touchscreen_language" and value == "en")
        self.ui.touch(english.center)
        self.assertTrue(self.ui.more_open)
        with patch.object(self.ui, "text", wraps=self.ui.text) as draw_text:
            self.render()
            self.assertIn("Player language", [call.args[0] for call in draw_text.call_args_list])
        self.assertEqual(self.ui.language, {"language": "en", "revision": 1})
        self.player.update(touchscreen_language={"language": "pl", "revision": 2})
        self.render()
        self.assertEqual(self.ui.language, {"language": "pl", "revision": 2})

    def test_more_menu_prevents_saver_while_open(self):
        self.player.update(source="spotify", state="playing")
        self.ui.more_open = True
        self.render(DAY, 100)
        self.render(DAY, 2000)
        self.assertFalse(self.ui.saver_active)
        self.assertFalse(self.ui.screen_blank)

    def test_pending_disables_transport_and_stale_tap_sends_nothing(self):
        self.player.update(source="radio", state="playing", audio_pending=True)
        self.render()
        self.assertNotIn("toggle", self.actions())
        with patch.object(self.player, "submit") as submit:
            self.ui.touch((142, 430))
            submit.assert_not_called()

    def test_wake_touch_never_activates_a_control(self):
        self.configure(protection_enabled=True, blank_after_minutes=15)
        self.player.update(source="radio", state="paused")
        self.render(DAY, 100)
        self.render(DAY, 160)
        self.assertTrue(self.ui.saver_active)
        with patch.object(self.player, "submit") as submit:
            self.touch_at((142, 430), 160.5)
            submit.assert_not_called()
        self.assertFalse(self.ui.saver_active)
        self.render(DAY, 161)
        self.render(DAY, 2000)
        self.assertTrue(self.ui.screen_blank)
        with patch.object(self.player, "submit") as submit:
            self.touch_at((142, 430), 2001)
            submit.assert_not_called()
        self.assertFalse(self.ui.screen_blank)
        self.render(NIGHT, 2001)
        self.assertTrue(self.ui.night)
        with patch.object(self.player, "submit") as submit:
            self.touch_at((142, 430), 2002)
            submit.assert_not_called()
        self.assertFalse(self.ui.night)

    def test_no_player_hitboxes_in_stations_settings_saver_blank(self):
        self.configure(protection_enabled=True, blank_after_minutes=15)
        self.player.update(source="radio", state="paused", stations=STATIONS, station=0)
        self.ui.station_list = True
        self.assertFalse(TRANSPORT & self.actions(tick=100))
        self.ui.station_list = False
        for page in range(4):
            self.ui.settings_open = True
            self.ui.settings_page = page
            self.assertFalse(TRANSPORT & self.actions(tick=100))
        self.ui.settings_open = False
        self.render(DAY, 100)
        self.render(DAY, 160)
        self.assertTrue(self.ui.saver_active)
        self.assertEqual(self.ui.buttons, [])
        self.render(DAY, 161)
        self.render(DAY, 2000)
        self.assertTrue(self.ui.screen_blank)
        self.assertEqual(self.ui.buttons, [])


if __name__ == "__main__":
    unittest.main()
