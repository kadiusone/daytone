"""Operation-scoped retries for the DT-R05 touchscreen."""
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from unittest.mock import Mock, patch

from kadius_clock.core import load_config
from kadius_clock.player import Player
from kadius_clock.preferences import Preferences
from kadius_clock.spotify import Spotify, SpotifyError, save_token


class NoticeTests(unittest.TestCase):
    def setUp(self):
        os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1")
        from kadius_clock.app import UI
        self.cfg = load_config(Path(__file__).resolve().parents[1] / "config/clock.json")
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cfg["state_dir"] = directory.name
        self.player = Player(self.cfg, demo=True)
        self.addCleanup(self.player.close)
        self.player.start()
        self.ui = UI(self.cfg, self.player, windowed=True)
        self.addCleanup(self.ui.pg.quit)
        self.addCleanup(self.ui.station_logos.close)
        self.day = datetime(2026, 11, 27, 12)

    def render(self):
        self.ui.render(self.day)

    def position(self, name):
        self.render()
        return next(rect.center for rect, action, _ in self.ui.buttons if action == name)

    def run_command(self, refresh=None):
        self.player.stopping.clear()
        with patch.object(self.player, "publish_status"), \
                patch.object(self.player, "poll", side_effect=self.player.stopping.set), \
                patch.object(self.player, "refresh_stations", side_effect=refresh) as refresh_stations:
            self.player.run()
        return refresh_stations

    def test_station_retry_uses_failed_id_after_reorder_and_preserves_read_error(self):
        self.player.demo = False
        self.player.source_service = Mock()
        self.player.mpd = Mock()
        self.player.mpd.station.side_effect = [OSError("sensitive stream URL"), None]
        stations = self.player.snapshot()["stations"]
        target = stations[0]
        self.player.submit("station", target["id"])
        self.run_command()
        state = self.player.snapshot()
        self.assertIn("ze stacją", state["station_play_error"])
        self.assertNotIn("sensitive", state["station_play_error"])
        self.assertEqual(state["station_retry"], target["id"])

        self.player.update(stations=list(reversed(stations)), preferences_error="Błąd odczytu ustawień")
        self.player.submit("retry_station", target["id"])
        self.player.submit("retry_station", target["id"])
        self.assertEqual(self.player.commands.qsize(), 1)
        with patch.object(self.player, "refresh_preferences"):
            self.run_command()
        self.assertEqual(self.player.mpd.station.call_count, 2)
        self.assertEqual(self.player.mpd.station.call_args.args[0], target["url"])
        state = self.player.snapshot()
        self.assertEqual(state["station_id"], target["id"])
        self.assertEqual(state["state"], "playing")
        self.assertFalse(state["station_play_error"])
        self.assertEqual(state["preferences_error"], "Błąd odczytu ustawień")

    def test_station_may_disappear_at_tap_or_before_worker(self):
        self.player.demo = False
        self.player.source_service = Mock()
        self.player.mpd = Mock()
        target = self.player.snapshot()["stations"][0]["id"]
        self.player.update(station_play_error="Nie udało się połączyć ze stacją.", station_retry=target)
        tap = self.position("retry_station")
        self.player.update(stations=[])
        self.ui.touch(tap)
        self.assertTrue(self.player.commands.empty())

        self.player.update(stations=[{"id": target}])
        self.player.submit("retry_station", target)
        self.run_command(lambda: self.player.update(stations=[], station=None))
        self.player.source_service.assert_not_called()
        self.player.mpd.station.assert_not_called()
        self.assertIsNone(self.player.snapshot()["station_retry"])

    def test_list_retry_reads_once_without_audio_command(self):
        self.player.demo = False
        self.player.update(stations_error="Nie odczytano listy stacji.")
        self.ui.station_list = True
        self.player.execute = Mock()
        tap = self.position("retry_stations")
        self.ui.touch(tap)
        self.ui.touch(tap)
        self.assertEqual(self.player.commands.qsize(), 1)
        original = self.player.snapshot()["stations"]
        refresh = self.run_command(OSError())
        self.assertEqual(refresh.call_count, 1)
        self.player.execute.assert_not_called()
        self.assertEqual(self.player.snapshot()["stations"], original)
        self.assertTrue(self.player.snapshot()["stations_error"])
        self.assertFalse(self.player.snapshot()["stations_pending"])

        self.ui.touch(self.position("retry_stations"))
        self.run_command(lambda: self.player.update(stations_error=""))
        self.assertFalse(self.player.snapshot()["stations_error"])

    def test_busy_disables_rendered_retry_and_rejects_stale_tap(self):
        target = self.player.snapshot()["stations"][0]["id"]
        self.player.update(station_play_error="Błąd połączenia", station_retry=target)
        tap = self.position("retry_station")
        self.player.demo = False
        self.player.update(busy=True)
        self.ui.touch(tap)
        self.assertTrue(self.player.commands.empty())
        self.render()
        self.assertNotIn("retry_station", [action for _, action, _ in self.ui.buttons])

    def test_settings_retry_retains_draft_and_conflict_requires_reopen(self):
        self.ui.settings_path = Path(self.cfg["state_dir"]) / "settings.json"
        self.ui.touch(self.position("settings"))
        self.ui.settings_draft["saver_seconds"] = 120
        save = self.position("settings_save")
        with patch("kadius_clock.preferences.atomic_json", side_effect=OSError) as write:
            self.ui.touch(save)
            self.ui.touch(save)
            self.assertEqual(write.call_count, 1)
        self.assertTrue(self.ui.settings_retry)
        self.assertEqual(self.ui.settings_draft["saver_seconds"], 120)
        revision = self.ui.settings_revision
        retry = self.position("settings_save")
        self.player.update(busy=True)
        self.ui.touch(retry)
        self.render()
        self.assertNotIn("settings_save", [action for _, action, _ in self.ui.buttons])
        self.player.update(busy=False)
        self.ui.touch(self.position("settings_save"))
        settings = Preferences(self.ui.settings_path, self.cfg)
        self.assertEqual(settings.read()["saver_seconds"], 120)
        self.assertEqual(settings.read()["revision"], revision + 1)

        self.ui.touch(self.position("settings"))
        self.ui.settings_draft["saver_seconds"] = 60
        settings.save({"saver_seconds": 300}, revision + 1)
        self.ui.touch(self.position("settings_save"))
        self.assertTrue(self.ui.settings_conflict)
        self.assertFalse(self.ui.settings_retry)
        self.assertEqual(self.ui.settings_draft["saver_seconds"], 60)
        self.render()
        self.assertNotIn("settings_save", [action for _, action, _ in self.ui.buttons])
        self.assertEqual(settings.read()["saver_seconds"], 300)
        self.ui.touch(self.position("settings_cancel"))
        self.assertFalse(self.ui.settings_open)

    def test_api_errors_are_actionable_without_exposing_provider_data(self):
        for code, words in ((401, "autoryzuj"), (403, "uprawnienia"),
                            (404, "Wybierz Daytone"), (429, "Poczekaj")):
            with self.subTest(code=code):
                spotify = Spotify(self.cfg)
                spotify.token = Mock(return_value="secret")
                failure = HTTPError("https://api.spotify.com", code, "private response", {"Retry-After": "90"}, None)
                with patch("kadius_clock.spotify.fetch_json", side_effect=failure) as network:
                    with self.assertRaisesRegex(SpotifyError, words):
                        spotify.request("GET", "/me/player")
                    if code == 429:
                        with self.assertRaises(SpotifyError):
                            spotify.request("GET", "/me/player")
                        network.assert_called_once()
        self.player.demo = False
        self.player.spotify.control = Mock(side_effect=URLError("private offline detail"))
        self.player.submit("toggle")
        self.run_command()
        self.assertEqual(self.player.snapshot()["error"], "Nie wykonano polecenia audio.")

    def test_token_refresh_rate_limit_is_respected(self):
        spotify = Spotify(self.cfg)
        save_token(spotify.path, {"expires_in": 0, "refresh_token": "synthetic"})
        failure = HTTPError("https://accounts.spotify.com", 429, "limit", {"Retry-After": "90"}, None)
        with patch("kadius_clock.spotify.fetch_json", side_effect=failure) as network:
            for _ in range(2):
                with self.assertRaises(SpotifyError):
                    spotify.request("GET", "/me/player")
            network.assert_called_once()

    def test_rate_limit_accepts_http_date(self):
        from email.utils import formatdate
        spotify = Spotify(self.cfg)
        spotify.token = Mock(return_value="synthetic")
        retry_after = formatdate(10090, usegmt=True)
        failure = HTTPError("https://api.spotify.com", 429, "limit", {"Retry-After": retry_after}, None)
        with patch("kadius_clock.spotify.fetch_json", side_effect=failure) as network, \
                patch("kadius_clock.spotify.time.time", return_value=10000), \
                patch("kadius_clock.spotify.time.monotonic", return_value=100) as tick:
            with self.assertRaises(SpotifyError):
                spotify.request("GET", "/me/player")
            tick.return_value = 189
            with self.assertRaises(SpotifyError):
                spotify.request("GET", "/me/player")
            network.assert_called_once()
            tick.return_value = 190
            with self.assertRaises(SpotifyError):
                spotify.request("GET", "/me/player")
            self.assertEqual(network.call_count, 2)
