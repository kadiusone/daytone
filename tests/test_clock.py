import copy
import io
import json
import os
import stat
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from kadius_clock.core import Backlight, atomic_json, http_url, is_night, load_config
from kadius_clock.events import merge_event
from kadius_clock.mpd import MPD, MPDError, quote
from kadius_clock.net import Weather, fetch
from kadius_clock.player import Player
from kadius_clock.spotify import Spotify, SpotifyError, save_token

BASE = Path(__file__).resolve().parents[1]


class ClockTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cfg = load_config(BASE / "config/clock.json")
        self.cfg["state_dir"] = self.temp.name

    def test_night_boundaries_midnight_and_day_schedule(self):
        for hour, minute, expected in [(21, 59, False), (22, 0, True), (0, 0, True),
                                       (6, 59, True), (7, 0, False)]:
            with self.subTest(hour=hour, minute=minute):
                self.assertEqual(is_night(datetime(2026, 1, 1, hour, minute), "22:00", "07:00"), expected)
        self.assertTrue(is_night(datetime(2026, 1, 1, 12), "10:00", "14:00"))
        self.assertFalse(is_night(datetime(2026, 1, 1, 12), "12:00", "12:00"))

    def test_config_rejects_bad_station_and_bad_coordinates(self):
        for change in (lambda c: c.update(stations=[]),
                       lambda c: c["stations"][0].update(url="file:///etc/passwd"),
                       lambda c: c["weather"].update(latitude=91),
                       lambda c: c["night"].update(start="25:00")):
            cfg = copy.deepcopy(self.cfg)
            change(cfg)
            path = Path(self.temp.name) / "config.json"
            atomic_json(path, cfg)
            with self.assertRaises(ValueError):
                load_config(path)

    def test_url_rejects_credentials_and_non_https_covers(self):
        for value in ("http://user:pass@example.com", "file:///tmp/a", "https://x/\nhello"):
            with self.assertRaises(ValueError):
                http_url(value)
        with self.assertRaises(ValueError):
            http_url("http://example.com/cover.jpg", https_only=True)

    def test_atomic_token_mode_and_refresh_rotation(self):
        path = Path(self.temp.name) / "token.json"
        previous = {"refresh_token": "old"}
        token = save_token(path, {"access_token": "test", "expires_in": 3600}, previous)
        self.assertEqual(token["refresh_token"], "old")
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        token = save_token(path, {"access_token": "new", "refresh_token": "rotated", "expires_in": 3600}, token)
        self.assertEqual(json.loads(path.read_text())["refresh_token"], "rotated")
        self.assertEqual(len(list(Path(self.temp.name).iterdir())), 1)

    def test_backlight_dimming_and_restore(self):
        path = Path(self.temp.name) / "brightness"
        path.write_text("128")
        (path.parent / "max_brightness").write_text("255")
        light = Backlight({"path": str(path), "day_percent": 80, "night_percent": 8})
        light.set_night(True)
        self.assertEqual(path.read_text(), "20")
        light.set_night(False)
        self.assertEqual(path.read_text(), "204")
        light.restore()
        self.assertEqual(path.read_text(), "128")

    def test_mpd_arguments_cannot_inject_commands(self):
        self.assertEqual(quote('a"b\\c'), '"a\\"b\\\\c"')
        for value in ("url\nstop", "url\rplay", "\x00"):
            with self.assertRaises(ValueError):
                quote(value)

    def mpd_socket(self, lines):
        stream = Mock()
        stream.__enter__ = Mock(return_value=stream)
        stream.__exit__ = Mock(return_value=False)
        stream.readline.side_effect = lines
        sock = Mock()
        sock.__enter__ = Mock(return_value=sock)
        sock.__exit__ = Mock(return_value=False)
        sock.makefile.return_value = stream
        return sock, stream

    def test_mpd_status_and_icy_utf8_metadata(self):
        sock, stream = self.mpd_socket([b"OK MPD 0.24\n", b"state: play\n", b"volume: 45\n", b"OK\n",
                                       "Title: Żółty utwór\n".encode(), b"Name: Radio\n", b"OK\n"])
        with patch("kadius_clock.mpd.socket.create_connection", return_value=sock):
            status, song = MPD().status()
        self.assertEqual(status["state"], "play")
        self.assertEqual(song["title"], "Żółty utwór")
        self.assertEqual(stream.write.call_count, 2)

    def test_mpd_ack_and_disconnect_raise(self):
        for line in (b"ACK [50@0] {} bad URL\n", b""):
            sock, _ = self.mpd_socket([b"OK MPD 0.24\n", line])
            with patch("kadius_clock.mpd.socket.create_connection", return_value=sock):
                with self.assertRaises(MPDError):
                    MPD().commands(("play",))

    def test_radio_switch_stops_spotify_before_mpd(self):
        player = Player(self.cfg)
        calls = []
        player.mpd = Mock()
        player.mpd.station.side_effect = lambda *a: calls.append("radio")
        with patch("kadius_clock.player.service", side_effect=lambda action: calls.append(action)):
            player.execute("station", 1)
        self.assertEqual(calls, ["stop", "radio"])
        self.assertEqual(player.snapshot()["source"], "radio")

    def test_failed_spotify_stop_never_starts_radio(self):
        player = Player(self.cfg)
        player.mpd = Mock()
        with patch("kadius_clock.player.service", side_effect=OSError("systemctl failed")):
            with self.assertRaises(OSError):
                player.execute("station", 0)
        player.mpd.station.assert_not_called()
        self.assertEqual(player.snapshot()["source"], "spotify")

    def test_spotify_switch_stops_radio_before_service_start(self):
        player = Player(self.cfg)
        calls = []
        player.mpd = Mock()
        player.mpd.commands.side_effect = lambda *a: calls.append("mpd-stop")
        with patch("kadius_clock.player.service", side_effect=lambda action: calls.append(action)):
            player.execute("spotify")
        self.assertEqual(calls, ["mpd-stop", "start"])

    def test_radio_volume_clamped_and_next_wraps(self):
        player = Player(self.cfg)
        player.mpd = Mock()
        player.update(source="radio", station=len(self.cfg["stations"]) - 1, volume=99)
        player.execute("volume", 5)
        player.mpd.commands.assert_called_with(("setvol", 100))
        with patch("kadius_clock.player.service"):
            player.execute("next")
        self.assertEqual(player.snapshot()["station"], 0)

    def test_live_radio_toggle_stops_instead_of_pausing(self):
        player = Player(self.cfg)
        player.mpd = Mock()
        player.update(source="radio", state="playing")
        player.execute("toggle")
        player.mpd.commands.assert_called_with(("stop",))

    def test_stop_without_oauth_ignores_leftover_events(self):
        player = Player(self.cfg)
        with patch("kadius_clock.player.service"):
            player.execute("stop")
        with patch("kadius_clock.player.read_json") as read:
            player.poll()
        read.assert_not_called()
        self.assertEqual(player.snapshot()["state"], "stopped")

    def test_ui_restart_accepts_existing_active_connect_metadata(self):
        player = Player(self.cfg)
        event = {"updated_at": 1, "state": "playing", "title": "Active session", "artist": "Artist"}
        with patch("kadius_clock.player.read_json", return_value=event):
            player.poll()
        self.assertEqual(player.snapshot()["title"], "Active session")
        self.assertEqual(player.snapshot()["state"], "playing")

    def test_failed_mpd_start_does_not_leave_spotify_marked_playing(self):
        player = Player(self.cfg)
        player.update(state="playing")
        player.mpd = Mock()
        player.mpd.station.side_effect = MPDError("stream unavailable")
        with patch("kadius_clock.player.service"):
            with self.assertRaises(MPDError):
                player.execute("station", 0)
        self.assertEqual(player.snapshot()["source"], "radio")
        self.assertEqual(player.snapshot()["state"], "stopped")

    def test_sink_hook_stops_mpd_and_writes_readable_metadata(self):
        from kadius_clock.events import main
        path = str(Path(self.temp.name) / "event.json")
        with patch("kadius_clock.events.EVENT_FILE", path), \
             patch.dict(os.environ, {"PLAYER_EVENT": "sink", "SINK_STATUS": "running"}, clear=True), \
             patch("kadius_clock.events.MPD") as mpd:
            main()
        mpd.return_value.commands.assert_called_once_with(("stop",))
        self.assertEqual(stat.S_IMODE(Path(path).stat().st_mode), 0o644)
        self.assertEqual(json.loads(Path(path).read_text())["event"], "sink")

    def test_new_cover_invalidates_old_bitmap_immediately(self):
        player = Player(self.cfg)
        player.update(cover_url="https://example.com/one", art=b"old")
        player.update(cover_url="https://example.com/two")
        self.assertIsNone(player.snapshot()["art"])

    def test_events_preserve_metadata_across_volume_and_pause(self):
        event = merge_event({}, {"PLAYER_EVENT": "track_changed", "NAME": "Song", "ARTISTS": "A\nB",
                                 "COVERS": "https://img/1\nhttps://img/2"}, 1)
        event = merge_event(event, {"PLAYER_EVENT": "playing"}, 2)
        event = merge_event(event, {"PLAYER_EVENT": "volume_changed", "VOLUME": "32768"}, 3)
        event = merge_event(event, {"PLAYER_EVENT": "paused"}, 4)
        self.assertEqual((event["title"], event["artist"], event["state"], event["volume"]),
                         ("Song", "A, B", "paused", 50))
        self.assertNotIn("title", merge_event(event, {"PLAYER_EVENT": "session_disconnected"}, 5))

    def test_weather_failure_keeps_last_good_cache(self):
        path = Path(self.temp.name) / "weather.json"
        atomic_json(path, {"temperature_2m": 5, "fetched_at": 1})
        weather = Weather(self.cfg["weather"], path)
        with patch("kadius_clock.net.fetch_json", side_effect=OSError("offline")):
            with self.assertRaises(OSError):
                weather.update()
        self.assertEqual(weather.value["temperature_2m"], 5)
        self.assertEqual(json.loads(path.read_text())["fetched_at"], 1)

    def test_weather_success_is_saved(self):
        weather = Weather(self.cfg["weather"], Path(self.temp.name) / "weather.json")
        with patch("kadius_clock.net.fetch_json", return_value={"current": {
            "temperature_2m": 7, "apparent_temperature": 4, "weather_code": 61, "wind_speed_10m": 12}}):
            self.assertEqual(weather.update()["temperature_2m"], 7)
        self.assertGreater(weather.value["fetched_at"], 0)

    def test_network_body_limit(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b"123456"
        with patch("kadius_clock.net.urlopen", return_value=response):
            with self.assertRaises(ValueError):
                fetch("https://example.com", limit=5)

    def test_spotify_never_controls_other_active_device(self):
        spotify = Spotify(self.cfg)
        spotify.request = Mock(return_value={"devices": [{"id": "other", "name": "Phone", "is_active": True}]})
        with self.assertRaises(SpotifyError):
            spotify.control("pause")
        self.assertEqual(spotify.request.call_count, 1)

    def test_spotify_commands_always_target_kadius_id(self):
        spotify = Spotify(self.cfg)
        spotify.request = Mock(side_effect=[{"devices": [{"id": "kadius-id", "name": "KADIUS Music Clock"}]}, None])
        spotify.control("next")
        self.assertEqual(spotify.request.call_args.args, ("POST", "/me/player/next?device_id=kadius-id"))

    def test_spotify_duplicate_names_refused_and_explicit_id_works(self):
        spotify = Spotify(self.cfg)
        devices = [{"name": spotify.name, "id": "1"}, {"name": spotify.name, "id": "2"}]
        spotify.request = Mock(return_value={"devices": devices})
        with self.assertRaises(SpotifyError):
            spotify.device()
        spotify.device_id = "2"
        self.assertEqual(spotify.device()["id"], "2")

    def test_spotify_other_device_metadata_is_ignored(self):
        spotify = Spotify(self.cfg)
        spotify.request = Mock(return_value={"device": {"name": "Phone"}, "item": {"name": "Private track"}})
        self.assertEqual(spotify.playback(), {})

    def test_spotify_429_respects_retry_after(self):
        spotify = Spotify(self.cfg)
        spotify.token = Mock(return_value="test-token")
        exc = HTTPError("https://api.spotify.com", 429, "limited", {"Retry-After": "120"}, None)
        with patch("kadius_clock.spotify.fetch_json", side_effect=exc) as network:
            for _ in range(2):
                with self.assertRaises(SpotifyError):
                    spotify.request("GET", "/me/player")
            self.assertEqual(network.call_count, 1)

    def test_no_network_or_service_operations_in_demo(self):
        with patch("kadius_clock.player.service") as svc, patch("kadius_clock.player.fetch") as net:
            player = Player(self.cfg, demo=True)
            player.start()
            player.submit("station", 0)
            player.submit("spotify")
            player.close()
        svc.assert_not_called()
        net.assert_not_called()
        self.assertFalse(player.threads)


class UITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        os.environ["SDL_AUDIODRIVER"] = "dummy"
        os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
        try:
            import pygame
        except ImportError:
            raise unittest.SkipTest("Install pygame to run UI tests")

    def setUp(self):
        from kadius_clock.app import UI
        self.cfg = load_config(BASE / "config/clock.json")
        self.player = Player(self.cfg, demo=True)
        self.player.start()
        self.ui = UI(self.cfg, self.player, windowed=True)
        self.addCleanup(self.ui.pg.quit)

    def test_day_render_no_audio_mixer_and_touch_source_switch(self):
        self.ui.render(datetime(2026, 11, 18, 12))
        self.assertEqual(self.ui.canvas.get_size(), (800, 480))
        self.assertIsNone(self.ui.pg.mixer.get_init())
        self.ui.touch((450, 105))
        self.assertEqual(self.player.snapshot()["source"], "radio")
        self.ui.render(datetime(2026, 11, 18, 12))
        self.ui.touch((690, 105))
        self.assertEqual(self.player.snapshot()["source"], "spotify")

    def test_night_wake_touch_does_not_trigger_playback(self):
        self.ui.render(datetime(2026, 11, 18, 23))
        self.assertTrue(self.ui.night)
        with patch.object(self.player, "submit") as submit:
            self.ui.touch((450, 105))
        submit.assert_not_called()
        self.ui.render(datetime(2026, 11, 18, 23))
        self.assertFalse(self.ui.night)

    def test_oversize_metadata_and_cover_render(self):
        from PIL import Image
        image = io.BytesIO()
        Image.new("RGB", (192, 192), "green").save(image, format="PNG")
        self.player.update(title="Ł" * 1000, artist="Ż" * 1000, art=image.getvalue())
        self.ui.render(datetime(2026, 11, 18, 12))
        self.player.submit("station", 0)
        self.ui.render(datetime(2026, 11, 18, 12))
        self.assertIsNotNone(self.ui.art_surface)


if __name__ == "__main__":
    unittest.main()
