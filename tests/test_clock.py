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

from kadius_clock.core import Backlight, atomic_json, http_url, is_night, load_config, load_display_settings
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
        for change in (lambda c: c.update(stations=[{}] * 101),
                       lambda c: c["stations"][0].update(url="file:///etc/passwd"),
                       lambda c: c["weather"].update(latitude=91),
                       lambda c: c["night"].update(start="25:00")):
            cfg = copy.deepcopy(self.cfg)
            change(cfg)
            path = Path(self.temp.name) / "config.json"
            atomic_json(path, cfg)
            with self.assertRaises(ValueError):
                load_config(path)

    def test_display_settings_defaults_validation_and_reload(self):
        path = Path(self.temp.name) / "display.json"
        defaults = {"saver_enabled": True, "saver_seconds": 60}
        self.assertEqual(load_display_settings(path), defaults)
        for invalid in ([], {"saver_enabled": "false", "saver_seconds": True},
                        {"saver_seconds": 0}, {"saver_seconds": 999}):
            atomic_json(path, invalid)
            self.assertEqual(load_display_settings(path), defaults)
        atomic_json(path, {"saver_enabled": False, "saver_seconds": 120})
        self.assertEqual(load_display_settings(path), {"saver_enabled": False, "saver_seconds": 120})
        path.write_text("invalid json")
        self.assertEqual(load_display_settings(path), defaults)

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
        light.set_night(False, 50)
        self.assertEqual(path.read_text(), "128")
        light.set_night(False, 100)
        self.assertEqual(path.read_text(), "255")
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

    def test_status_uses_installed_application_version(self):
        with patch('kadius_clock.ota_client.version', return_value='1.8.9-test'):
            player = Player(self.cfg)
            player.publish_status()
        status = json.loads((Path(self.temp.name) / 'status.json').read_text())
        self.assertEqual(status['version'], player.snapshot()['app_version'])
        self.assertEqual(status['version'], '1.8.9-test')

    def test_cover_retry_tracks_each_url_until_its_cooldown_expires(self):
        player = Player(self.cfg)
        a, b = ('https://example.com/a.png', 'https://example.com/b.png')
        player.update(cover_url=a)
        now = 100
        changes = iter([(b, 101), (a, 102), (a, 160)])

        def tick(_):
            nonlocal now
            change = next(changes, None)
            if change is None:
                player.stopping.set()
            else:
                url, now = change
                player.update(cover_url=url)

        attempts = []

        def fail(url, **kwargs):
            attempts.append((url, now))
            raise OSError

        with patch('kadius_clock.player.fetch_cover', side_effect=fail), \
                patch('kadius_clock.player.time.monotonic', side_effect=lambda: now), \
                patch.object(player.weather, 'update'), patch.object(player.stopping, 'wait', side_effect=tick):
            player.resources()
        self.assertEqual(attempts, [(a, 100), (b, 101), (a, 160)])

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
        spotify.request = Mock(side_effect=[{"devices": [{"id": "kadius-id", "name": "Daytone"}]}, None])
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
        with patch("kadius_clock.player.service") as svc, patch("kadius_clock.player.fetch_cover") as net:
            player = Player(self.cfg, demo=True)
            player.start()
            player.submit("station", 0)
            player.submit("spotify")
            player.close()
        svc.assert_not_called()
        net.assert_not_called()
        self.assertFalse(player.threads)

    def test_cover_resource_preserves_aspect_and_bounds(self):
        from PIL import Image
        image = io.BytesIO()
        Image.new("RGB", (800, 400), "green").save(image, format="PNG")
        player = Player(self.cfg)
        player.update(cover_url="https://example.com/cover.png")
        with patch.object(player.weather, "update", return_value={}), \
                patch("kadius_clock.player.fetch_cover", return_value=image.getvalue()), \
                patch.object(player.stopping, "is_set", side_effect=[False, True]), \
                patch.object(player.stopping, "wait"):
            player.resources()
        with Image.open(io.BytesIO(player.snapshot()["art"])) as result:
            self.assertEqual(result.size, (384, 192))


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
        self.assertEqual(self.player.snapshot()["source"], "spotify")
        self.ui.render(datetime(2026, 11, 18, 12))
        station = next(rect for rect, action, _ in self.ui.buttons if action == "station")
        self.ui.touch(station.center)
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

    def test_weather_details_and_return_do_not_send_audio_commands(self):
        day = datetime(2026, 11, 21, 12)
        with patch.object(self.player, "submit") as submit:
            self.ui.render(day)
            self.ui.touch((190, 350))
            with patch.object(self.ui, "text", wraps=self.ui.text) as text:
                self.ui.render(day)
                labels = [call.args[0] for call in text.call_args_list]
                self.assertIn("Dane: Open-Meteo.com", labels)
                self.assertTrue(any(str(label).startswith("Aktualizacja:") for label in labels))
            self.ui.touch((190, 350))
            self.ui.render(day)
        self.assertFalse(self.ui.weather_details)
        submit.assert_not_called()

    def test_dashboard_weather_freshness_changes_without_restarting_ui(self):
        day = datetime(2026, 11, 25, 12)
        self.ui.cfg["timezone"] = "Pacific/Honolulu"
        self.player.update(source="spotify", state="playing")
        weather = dict(self.player.snapshot()["weather"], temperature_2m=-7, weather_code=999, fetched_at=60)
        threshold = 2 * self.ui.cfg["weather"]["interval"]

        with patch.object(self.ui, "text", wraps=self.ui.text) as text, \
                patch.object(self.ui, "weather_icon", wraps=self.ui.weather_icon) as icon, \
                patch.object(self.player.weather, "update") as fetch, \
                patch.object(self.player, "submit") as submit:
            for data, now, expected in (({}, 60, "Pogoda niedostępna"),
                                        (weather, 60 + threshold, None),
                                        (weather, 61 + threshold, "Aktualizacja: 31.12 14:01"),
                                        (dict(weather, fetched_at=61 + threshold), 61 + threshold, None)):
                with self.subTest(expected=expected, now=now), patch("kadius_clock.app.time.time", return_value=now):
                    self.player.update(weather=data)
                    text.reset_mock()
                    self.ui.render(day)
                    labels = [call.args[0] for call in text.call_args_list]
                    self.assertEqual("-7°" in labels, bool(data))
                    self.assertEqual("Pogoda niedostępna" in labels, not data)
                    self.assertEqual([label for label in labels if label.startswith("Aktualizacja:")],
                                     [expected] if data and expected else [])
                    self.assertEqual(icon.call_args.args[0], "Pogoda")
            fetch.assert_not_called()
            submit.assert_not_called()
        self.assertEqual(self.player.snapshot()["state"], "playing")

    def test_dashboard_date_and_clock_roll_over_in_configured_timezone(self):
        from datetime import timezone
        self.ui.cfg["timezone"] = "Pacific/Honolulu"
        settings = self.player.snapshot()["display_settings"]
        self.player.update(display_settings=dict(settings, night_mode="off", revision=settings["revision"] + 1))
        # UTC is Monday in both renders. Honolulu changes from Sunday to Monday.
        for hour, minute, time_label, date in ((9, 59, "23:59", "Niedziela, 29 listopada"),
                                                (10, 0, "00:00", "Poniedziałek, 30 listopada")):
            instant = datetime(2026, 11, 30, hour, minute, tzinfo=timezone.utc)
            with patch("kadius_clock.app.datetime", wraps=datetime) as clock, \
                    patch.object(self.ui, "clock_surface", wraps=self.ui.clock_surface) as render_clock, \
                    patch.object(self.ui, "wrapped_text", wraps=self.ui.wrapped_text) as text:
                clock.now.side_effect = instant.astimezone
                self.ui.render()
                render_clock.assert_called_once_with(time_label, 80)
                self.assertEqual(text.call_args_list[0].args[0], date)

    def test_radio_has_one_toggle_and_spotify_retains_disconnect(self):
        day = datetime(2026, 11, 21, 12)
        self.player.submit("station", 0)
        self.ui.render(day)
        self.assertNotIn("stop", [action for _, action, _ in self.ui.buttons])
        self.ui.touch((170, 430))
        self.assertEqual(self.player.snapshot()["state"], "paused")
        self.ui.render(day)
        self.ui.touch((170, 430))
        self.assertEqual(self.player.snapshot()["state"], "playing")
        self.player.submit("spotify")
        self.ui.render(day)
        self.ui.touch((388, 424))  # Więcej
        self.ui.render(day)
        self.assertEqual(self.ui.more_open, True)
        stop = next(rect for rect, action, _ in self.ui.buttons if action == "stop")
        self.ui.touch(stop.center)
        self.assertEqual(self.player.snapshot()["state"], "stopped")

    def test_spotify_guidance_only_without_session_and_weather_warning(self):
        day = datetime(2026, 11, 21, 12)
        for playback, title, expected in (("playing", "Utwór", False),
                                          ("paused", "Utwór", False),
                                          ("stopped", "Wybierz Daytone w Spotify", True)):
            self.player.update(state=playback, title=title, title_key="spotify_select" if expected else None)
            with patch.object(self.ui, "text", wraps=self.ui.text) as text:
                self.ui.render(day)
                self.assertEqual(any(call.args[0] == "Wybierz Daytone" for call in text.call_args_list), expected)
        weather = dict(self.player.snapshot()["weather"], fetched_at=1)
        self.player.update(weather=weather)
        with patch.object(self.ui, "button", wraps=self.ui.button) as button:
            self.ui.render(day)
            self.assertTrue(any("Nieaktualna pogoda" in call.args[1] for call in button.call_args_list))

    def test_oversize_metadata_and_cover_render(self):
        from PIL import Image
        image = io.BytesIO()
        Image.new("RGB", (192, 192), "green").save(image, format="PNG")
        self.player.update(title="Ł" * 1000, artist="Ż" * 1000, art=image.getvalue())
        self.ui.render(datetime(2026, 11, 18, 12))
        self.player.submit("station", 0)
        self.ui.render(datetime(2026, 11, 18, 12))
        self.assertIsNotNone(self.ui.art_surface)

    def test_station_list_paging_return_and_selection(self):
        day = datetime(2026, 11, 21, 12)
        self.cfg["stations"] += [{"name": "Długa nazwa polskiej stacji radiowej", "url": "https://example.com/radio"},
                                 {"name": "Stacja na drugiej stronie", "url": "https://example.com/radio-2"}]
        from kadius_clock.stations import seed_stations
        self.player.update(stations=seed_stations(self.cfg["stations"]))
        self.player.submit("station", 0)
        self.ui.render(day)
        with patch.object(self.player, "submit", wraps=self.player.submit) as submit:
            self.ui.touch((640, 324))
            self.ui.render(day)
            self.assertTrue(self.ui.station_list)
            self.assertEqual(len([a for _, a, _ in self.ui.buttons if a == "station"]), 5)
            self.ui.touch((700, 438))
            self.ui.render(day)
            self.assertEqual(self.ui.page, 1)
            self.assertEqual(len([a for _, a, _ in self.ui.buttons if a == "station"]), 1)
            self.ui.touch((740, 104))  # Return does not change the current stream.
            self.ui.render(day)
            submit.assert_not_called()
            self.assertFalse(self.ui.station_list)
            self.ui.touch((640, 324))
            self.ui.render(day)
            self.ui.touch((700, 438))
            self.ui.render(day)
            self.ui.touch((150, 174))
            submit.assert_called_once_with("station", self.player.snapshot()["stations"][5]["id"])
        self.ui.render(day)
        self.assertFalse(self.ui.station_list)
        self.assertEqual(self.player.snapshot()["station"], 5)

    def test_title_wraps_within_two_lines_and_fits_station_labels(self):
        title = "Żółć i Łódź " * 20
        with patch.object(self.ui, "text") as text:
            self.ui.wrapped_text(title, (524, 163), 28, 248)
            self.assertEqual(len(text.call_args_list), 2)
            self.assertEqual(text.call_args_list[1].args[1][1], 197)
            for call in text.call_args_list:
                fitted = self.ui.fit_text(call.args[0], 28, 248)
                self.assertLessEqual(self.ui.fonts[28].size(fitted)[0], 248)
            self.assertTrue(self.ui.fit_text(text.call_args_list[-1].args[0], 28, 248).endswith("…"))
        fitted = self.ui.fit_text(title, 18, 332)
        self.assertLessEqual(self.ui.fonts[18].size(fitted)[0], 332)

    def test_dashboard_touch_targets_and_artwork_cache(self):
        from PIL import Image
        image = io.BytesIO()
        Image.new("RGB", (192, 192), "green").save(image, format="PNG")
        self.player.update(art=image.getvalue(), volume=100)
        day = datetime(2026, 11, 21, 12)
        self.ui.render(day)
        thumbnail = self.ui.art_thumbnail
        for rect, _, _ in self.ui.buttons:
            self.assertGreaterEqual(rect.width, 48)
            self.assertGreaterEqual(rect.height, 48)
        self.ui.render(day)
        self.assertIs(self.ui.art_thumbnail, thumbnail)
        self.player.update(art=None, volume=0)
        self.ui.render(day)
        self.assertIsNone(self.ui.art_thumbnail)

    def test_full_player_entry_return_and_metadata_do_not_control_audio(self):
        day = datetime(2026, 11, 21, 12)
        for source in ("radio", "spotify"):
            self.player.update(source=source, title="Pierwszy utwór", artist="Wykonawca", station=0, volume=40)
            self.ui.render(day)
            with patch.object(self.player, "submit") as submit:
                self.ui.touch((400, 220))
                self.ui.touch((690, 105))  # The old dashboard Spotify button is gone immediately.
                self.ui.render(day)
                self.assertTrue(self.ui.full_player)
                self.player.update(title="Nowy utwór", artist="Nowy wykonawca")
                with patch.object(self.ui, "text", wraps=self.ui.text) as text:
                    self.ui.render(day)
                    labels = [call.args[0] for call in text.call_args_list]
                    self.assertIn("Nowy utwór", labels)
                    self.assertIn("Nowy wykonawca", labels)
                self.ui.touch((700, 30))
                self.ui.touch((170, 420))
                self.ui.render(day)
                self.assertFalse(self.ui.full_player)
                submit.assert_not_called()
            self.assertEqual(self.player.snapshot()["volume"], 40)
            self.assertEqual(self.player.snapshot()["station"], 0)

    def test_full_player_controls_night_wake_and_cover_proportions(self):
        from PIL import Image
        image = io.BytesIO()
        Image.new("RGB", (384, 192), "green").save(image, format="PNG")
        self.player.update(art=image.getvalue())
        self.ui.full_player = True
        day = datetime(2026, 11, 21, 12)
        self.ui.render(day)
        self.assertEqual(self.ui.art_full.get_size(), (328, 164))
        self.assertEqual(self.ui.art_passive.get_size(), (320, 160))
        self.assertEqual(self.ui.art_thumbnail.get_size(), (200, 100))
        full = self.ui.art_full
        self.ui.render(day)
        self.assertIs(self.ui.art_full, full)
        self.ui.touch((170, 430))
        self.assertEqual(self.player.snapshot()["state"], "paused")
        self.ui.render(day)
        self.ui.touch((748, 420))
        self.assertEqual(self.player.snapshot()["volume"], 55)
        self.ui.render(datetime(2026, 11, 21, 23))
        self.assertTrue(self.ui.night)
        with patch.object(self.player, "submit") as submit:
            self.ui.touch((170, 430))
        submit.assert_not_called()
        self.ui.render(datetime(2026, 11, 21, 23))
        self.assertFalse(self.ui.night)
        self.assertTrue(self.ui.full_player)
        self.player.update(art=None, error="Błąd " * 100)
        self.ui.render(day)
        self.assertIsNone(self.ui.art_full)

    def test_full_player_reuses_tint_and_clears_it_for_corrupt_or_missing_cover(self):
        from PIL import Image
        from kadius_clock.app import BG, MUTED, TEXT

        day = datetime(2026, 11, 21, 12)
        self.ui.full_player = True
        self.player.update(title="Długi polski tytuł utworu " * 12, artist="Długa nazwa wykonawcy " * 16)
        for color in ((255, 255, 255), (0, 0, 0), (255, 64, 0)):
            with self.subTest(color=color):
                image = io.BytesIO()
                Image.new("RGB", (60, 120), color).save(image, format="PNG")
                self.player.update(art=image.getvalue(), art_color=color)
                with patch.object(self.ui, "text", wraps=self.ui.text) as text:
                    self.ui.render(day)
                metadata = [call.args for call in text.call_args_list
                            if len(call.args) > 4 and call.args[2] in (36, 22)]
                self.assertEqual([args[3] for args in metadata], [TEXT, TEXT, MUTED, MUTED])
                self.assertTrue(all(args[1][0] + args[4] <= 800 and args[1][1] < 265 for args in metadata))
                self.assertEqual(self.ui.art_full.get_size(), (164, 328))
                background = self.ui.full_player_background
                self.assertEqual(background.get_at((0, 0))[:3],
                                 tuple(base + channel // 4 for base, channel in zip(BG, color)))
                self.ui.render(day)
                self.assertIs(self.ui.full_player_background, background)
        for raw in (b"invalid cover", None):
            self.player.update(art=raw)
            self.ui.render(day)
            self.assertIsNone(self.ui.art_full)
            self.assertIsNone(self.ui.full_player_background)
            self.assertEqual(self.ui.canvas.get_at((0, 0))[:3], BG)

    def test_saver_timeout_metadata_and_waking_touch(self):
        day = datetime(2026, 11, 21, 12)
        with patch("kadius_clock.app.time.monotonic", return_value=100):
            self.ui.render(day)
        with patch("kadius_clock.app.time.monotonic", return_value=159):
            self.ui.render(day)
            self.assertFalse(self.ui.saver_active)
        self.player.update(title="Nowy utwór")  # Metadata must not restart inactivity.
        with patch("kadius_clock.app.time.monotonic", return_value=160):
            self.ui.render(day)
            self.assertTrue(self.ui.saver_active)
            self.assertEqual(self.ui.buttons, [])
            with patch.object(self.player, "submit") as submit:
                self.ui.touch((170, 430))
            submit.assert_not_called()
            self.ui.render(day)
            self.assertTrue(self.ui.full_player)
            self.assertFalse(self.ui.saver_active)
            self.ui.touch((170, 430))
            self.assertEqual(self.player.snapshot()["state"], "paused")

    def test_saver_playback_gates_and_disabled_mode(self):
        day = datetime(2026, 11, 21, 12)
        for change in ({"state": "paused"}, {"state": "stopped"}, {"source": "radio"},
                       {"error": "Brak sieci"}, {"busy": True}):
            self.player.update(source="spotify", state="playing", error="", busy=False)
            self.ui.last_playback = None
            with patch("kadius_clock.app.time.monotonic", return_value=100):
                self.ui.render(day)
            with patch("kadius_clock.app.time.monotonic", return_value=160):
                self.ui.render(day)
                self.assertTrue(self.ui.saver_active)
                self.player.update(**change)
                self.ui.render(day)
                self.assertEqual(self.ui.saver_active, not bool(change.get("error") or change.get("busy")), change)
        self.player.update(state="playing", error="", busy=False)
        self.ui.display_settings["saver_enabled"] = False
        with patch("kadius_clock.app.time.monotonic", return_value=1000):
            self.ui.render(day)
        self.assertFalse(self.ui.saver_active)

    def test_night_music_wake_window_pause_and_morning(self):
        night = datetime(2026, 11, 21, 23)
        with patch("kadius_clock.app.time.monotonic", return_value=100):
            with patch.object(self.ui, "fullscreen", wraps=self.ui.fullscreen) as full:
                self.ui.render(night)
                full.assert_called_once()
                self.assertTrue(full.call_args.kwargs["passive"])
            self.ui.touch((170, 430))
            self.ui.render(night)
            self.assertFalse(self.ui.night)
            self.assertTrue(self.ui.full_player)
        with patch("kadius_clock.app.time.monotonic", return_value=129):
            self.ui.render(night)
            self.assertFalse(self.ui.night)
        with patch("kadius_clock.app.time.monotonic", return_value=130):
            self.ui.render(night)
            self.assertTrue(self.ui.night)
        self.player.update(state="paused")
        with patch("kadius_clock.app.time.monotonic", return_value=131), \
                patch.object(self.ui, "fullscreen") as full:
            self.ui.render(night)
            full.assert_not_called()
        with patch("kadius_clock.app.time.monotonic", return_value=132):
            self.ui.render(datetime(2026, 11, 22, 7))
        self.assertFalse(self.ui.night)

    def test_brightness_preferences_and_hardware_wake(self):
        day = datetime(2026, 11, 21, 12)
        night = datetime(2026, 11, 21, 23)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "brightness"
            path.write_text("255")
            (path.parent / "max_brightness").write_text("255")
            self.ui.backlight = Backlight(dict(path=str(path), day_percent=100, night_percent=4))
            self.ui.render(day)
            self.ui.touch((550, 30))
            self.ui.render(day)
            slider = next(rect for rect, action, field in self.ui.buttons
                          if action == "brightness_slider" and field == "day_percent")
            self.ui.touch((slider.right - 15, slider.centery))  # 99% on the daytime slider.
            self.ui.render(day)
            self.ui.touch((680, 442))
            self.ui.render(day)
            self.assertEqual(path.read_text(), "252")
            self.ui.render(night)
            self.assertEqual(path.read_text(), "10")
            self.ui.touch((400, 200))
            self.ui.render(night)
            self.assertEqual(path.read_text(), "252")
            self.ui.wake_until = 0
            self.ui.render(night)
            self.assertEqual(path.read_text(), "10")

    def test_saver_settings_save_cancel_error_and_blocking_views(self):
        day = datetime(2026, 11, 21, 12)
        with tempfile.TemporaryDirectory() as folder:
            self.ui.settings_path = Path(folder) / "display.json"
            self.ui.render(day)
            self.ui.touch((550, 30))
            self.ui.render(day)
            for target in (("saver_seconds", 120), ("saver_mode", "photos"), ("photo_interval", 15), ("photo_shuffle", None)):
                control = next(rect for rect, action, value in self.ui.buttons if (action, value) == target)
                self.ui.touch(control.center)
                self.ui.render(day)
            self.ui.render(day)
            self.ui.touch((680, 442))
            self.assertEqual(load_display_settings(self.ui.settings_path)["saver_seconds"], 120)
            saved = self.player.snapshot()["display_settings"]
            self.assertEqual((saved["saver_mode"], saved["photo_interval"]), ("photos", 15))
            self.assertTrue(saved["photo_shuffle"])
            self.assertFalse(self.ui.settings_open)
            self.ui.render(day)
            self.ui.touch((550, 30))
            self.ui.render(day)
            self.ui.touch((670, 115))  # Disable, then cancel.
            self.ui.render(day)
            self.ui.touch((100, 442))
            self.assertTrue(self.ui.display_settings["saver_enabled"])
            self.ui.render(day)
            self.ui.touch((550, 30))
            self.ui.render(day)
            with patch("kadius_clock.preferences.atomic_json", side_effect=PermissionError):
                self.ui.touch((680, 442))
            self.assertTrue(self.ui.settings_open)
            self.assertTrue(self.ui.settings_error)
            for settings, stations in ((True, False), (False, True)):
                self.ui.settings_open, self.ui.station_list = settings, stations
                with patch("kadius_clock.app.time.monotonic", return_value=1000):
                    self.ui.render(day)
                self.assertFalse(self.ui.saver_active)


if __name__ == "__main__":
    unittest.main()
