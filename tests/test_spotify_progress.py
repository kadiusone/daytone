import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from kadius_clock.core import load_config
from kadius_clock.player import Player, playback_progress, transport_allowed
from kadius_clock.soloist import playback_state
from kadius_clock.spotify import Spotify, SpotifyError, save_token, web_playback_commands


def web_state(**fields):
    return dict({"device": {"id": "speaker", "name": "Daytone", "is_active": True, "is_restricted": False,
                            "supports_volume": False, "volume_percent": 0},
                 "item": {"id": "song", "duration_ms": 180000, "name": "Utwór"},
                 "progress_ms": 0, "is_playing": True,
                 "actions": {"pausing": False, "resuming": False, "skipping_next": True, "skipping_prev": False}},
                **fields)


class ProgressTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        self.cfg = load_config(root / "config/clock.json")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg["state_dir"] = tmp.name
        self.cfg["spotify_events"] = str(Path(tmp.name) / "events.json")
        self.cfg["spotify_device_id"] = ""
        self.cfg["spotify_backend"] = "raspotify"
        self.cfg["spotify_device_name"] = "Daytone"
        self.player = Player(self.cfg, demo=True)
        self.addCleanup(self.player.close)

    def sample(self, playback):
        return playback_progress(playback, playback.get("item") or {}, playback["device"], 100)

    def test_zero_pause_extrapolation_and_boundary(self):
        sample = self.sample(web_state())
        self.assertEqual(sample.position(100), 0)
        self.assertEqual(sample.position(105), 5000)
        self.assertEqual(sample.position(115), 15000)
        self.assertIsNone(sample.position(115.01))
        self.assertIsNone(sample.position(99))
        self.assertEqual(sample._replace(playing=False, progress_ms=42000).position(112), 42000)
        self.assertEqual(sample._replace(progress_ms=179000).position(105), 180000)

    def test_malformed_and_unknown_inputs_hide_progress(self):
        for state in (web_state(item=None), web_state(item={"id": "song", "duration_ms": 0}),
                      web_state(item={"id": "song", "duration_ms": None}),
                      web_state(item={"id": "song", "duration_ms": -1}), web_state(is_playing=1),
                      web_state(item={"duration_ms": 100}), web_state(progress_ms=None),
                      web_state(progress_ms=True), web_state(progress_ms=-1), web_state(progress_ms="0"),
                      web_state(device={"id":"speaker", "is_active": False})):
            with self.subTest(state=state):
                self.assertIsNone(self.sample(state))

    def test_explicit_permissions_and_unknown_flags(self):
        state = web_state()
        self.assertEqual(web_playback_commands(state), {"pause", "play", "previous"})
        self.assertFalse(web_playback_commands(web_state(actions=None)))
        self.assertFalse(web_playback_commands(web_state(actions={"unknown": False})))
        self.assertEqual(web_playback_commands(web_state(actions={"disallows": {"pausing": True}})),
                         {"play", "next", "previous", "seek"})
        self.assertEqual(web_playback_commands(web_state(actions={"pausing": False, "disallows": {"pausing": True}})),
                         {"play", "next", "previous", "seek"})
        state["device"].update(supports_volume=True)
        self.assertIn("volume", web_playback_commands(state))
        state["device"].update(is_restricted=True)
        self.assertFalse(web_playback_commands(state))

    def test_next_poll_replaces_track_and_episode_or_clears_on_missing_data(self):
        self.player.spotify = Mock(configured=True)
        episode = {"id": "episode", "type": "episode", "name": "Odcinek", "duration_ms": 80000,
                   "show": {"name": "Audycja"}}
        self.player.spotify.playback.side_effect = [web_state(), web_state(item=episode, progress_ms=3000),
                                                   web_state(item=None, progress_ms=5000), {}]
        with patch("kadius_clock.player.time.monotonic") as clock:
            for when, identity in ((100, "song"), (105, "episode"), (110, None), (115, None)):
                clock.return_value = when
                self.player.poll()
                state = self.player.snapshot()
                self.assertEqual(state["playback_progress"].item_id if state["playback_progress"] else None, identity)
                if identity == "episode":
                    self.assertEqual(state["artist"], "Audycja")
                if identity == "song":
                    self.assertEqual(state["volume"], 0)
        self.assertFalse(self.player.snapshot()["spotify_commands"])

    def test_empty_or_foreign_playback_is_not_adopted_and_does_not_transfer(self):
        spotify = Spotify(self.cfg)
        spotify.request = Mock(side_effect=[None, web_state(device={"id": "other", "name": "Phone", "is_active": True}),
                                            web_state(device={"id": "speaker", "name": "Daytone", "is_active": False})])
        for _ in range(3):
            self.assertEqual(spotify.playback(), {})
        self.assertEqual([call.args[0] for call in spotify.request.call_args_list], ["GET", "GET", "GET"])

    def test_active_device_is_rechecked_before_sending(self):
        spotify = Spotify(self.cfg)
        previous = web_state()
        for device in ({"id": "speaker", "name": "Daytone", "is_active": False},
                       {"id": "replacement", "name": "Daytone", "is_active": True},
                       {"id": "speaker", "name": "Daytone", "is_active": True, "is_restricted": True}):
            spotify.request = Mock(side_effect=[previous, {"devices": [device]}])
            spotify.playback()
            with self.assertRaises(SpotifyError):
                spotify.control("play")
            self.assertEqual([call.args[0] for call in spotify.request.call_args_list], ["GET", "GET"])

    def test_persisted_events_read_once_and_new_track_clears_old_position(self):
        event = {"updated_at": 10, "state": "playing", "title": "Old file", "track_id": "old",
                 "event": "track_changed"}
        self.player.spotify = Mock(configured=True)
        self.player.spotify.playback.return_value = web_state()
        with patch("kadius_clock.player.read_json", return_value=event) as read, \
                patch("kadius_clock.player.time.monotonic") as clock:
            clock.return_value = 100
            self.player.poll()
            clock.return_value = 101
            self.player.poll()
            self.assertEqual(self.player.snapshot()["title"], "Utwór")
            self.assertIsNotNone(self.player.snapshot()["playback_progress"])
            read.return_value = dict(event, updated_at=11, title="New track", track_id="new")
            self.player.poll()
        state = self.player.snapshot()
        self.assertEqual(state["title"], "New track")
        self.assertIsNone(state["playback_progress"])
        self.assertFalse(state["spotify_commands"])

    def test_soloist_uses_real_schema_and_leaves_progress_unknown_when_missing(self):
        raw = {"status": "playing", "is_active": True, "volume": 0,
               "available_actions": {"pause": {}, "skip_prev": {}, "skip_next": False},
               "position": {"position_ms": 12000, "timestamp_ms": 98000, "speed": 1.5},
               "item": {"uri": "spotify:track:synthetic",
                        "decorations": {"playback": {"duration_ms": 45000}}}}
        playback = playback_state(raw, "Fixture")
        self.assertEqual(playback["commands"], {"pause", "previous", "volume"})
        self.assertEqual(playback["device"]["volume_percent"], 0)
        with patch("kadius_clock.player.time.time", return_value=100):
            sample = self.sample(playback)
        self.assertEqual(sample.item_id, "synthetic")
        self.assertEqual(sample.position(100), 15000)
        self.assertEqual(sample.position(101), 16500)
        self.assertIsNone(self.sample(playback_state(dict(raw, position=None), "Fixture")))
        self.assertEqual(playback_state(dict(raw, position=None), "Fixture")["commands"], playback["commands"])
        self.assertFalse(playback_state(dict(raw, is_active=False), "Fixture")["commands"])

    def test_no_command_is_queued_or_executed_if_capability_is_stale(self):
        self.player.demo = False
        self.player.spotify = Mock(configured=True)
        self.player.update(spotify_commands=frozenset({"pause"}), spotify_sampled_at=100, state="playing")
        with patch("kadius_clock.player.time.monotonic", return_value=115):
            self.player.submit("next")
            self.assertTrue(self.player.commands.empty())
            self.player.submit("toggle")
        queued = self.player.commands.get_nowait()
        with patch("kadius_clock.player.time.monotonic", return_value=115.1):
            self.assertFalse(self.player.execute(*queued))
        self.player.spotify.control.assert_not_called()
        self.assertTrue(transport_allowed(self.player.snapshot(), "stop", 116))

    def test_pause_freezes_and_radio_clears_spotify_sample(self):
        self.player.spotify = Mock(configured=True)
        with patch("kadius_clock.player.time.monotonic", return_value=100):
            self.player.update_spotify_playback(web_state(progress_ms=10000))
        with patch("kadius_clock.player.time.monotonic", return_value=104):
            self.player.execute("toggle")
        self.player.spotify.control.assert_called_once_with("pause")
        self.assertEqual(self.player.snapshot()["playback_progress"].position(111), 14000)
        self.player.update(source="radio")
        self.assertIsNone(self.player.snapshot()["playback_progress"])

    def test_bad_retry_after_uses_existing_fallback(self):
        spotify = Spotify(self.cfg)
        spotify.token = Mock(return_value="synthetic")
        limited = HTTPError("https://api.spotify.com", 429, "limit", {"Retry-After": "not-a-date"}, None)
        with patch("kadius_clock.spotify.time.monotonic", return_value=100) as tick, \
                patch("kadius_clock.spotify.fetch_json", side_effect=limited) as request:
            with self.assertRaises(SpotifyError):
                spotify.playback()
            tick.return_value = 129.9
            with self.assertRaises(SpotifyError):
                spotify.playback()
            request.assert_called_once()
            tick.return_value = 130
            with self.assertRaises(SpotifyError):
                spotify.playback()
            self.assertEqual(request.call_count, 2)

    def test_rejected_token_refresh_waits_for_new_authorization(self):
        spotify = Spotify(self.cfg)
        save_token(spotify.path, {"expires_in": 0, "refresh_token": "fixture"})
        rejected = HTTPError("https://accounts.spotify.com", 400, "invalid grant", {}, None)
        with patch("kadius_clock.spotify.fetch_json", side_effect=rejected) as request:
            for _ in range(2):
                with self.assertRaisesRegex(SpotifyError, "autoryzuj"):
                    spotify.playback()
            request.assert_called_once()
        save_token(spotify.path, {"expires_in": 3600, "refresh_token": "new-synthetic", "access_token": "synthetic"})
        with patch("kadius_clock.spotify.fetch_json", return_value=web_state()) as request:
            self.assertTrue(spotify.playback())
            request.assert_called_once()

    def test_second_401_waits_for_new_credentials_without_another_refresh(self):
        spotify = Spotify(self.cfg)
        save_token(spotify.path, {"expires_in": 3600, "refresh_token": "fixture", "access_token": "fixture"})
        denied = HTTPError("https://api.spotify.com", 401, "unauthorized", {}, None)
        refreshed = {"expires_in": 3600, "access_token": "second-fixture"}
        with patch("kadius_clock.spotify.time.monotonic", return_value=100) as tick, \
                patch("kadius_clock.spotify.fetch_json", side_effect=[denied, refreshed, denied]) as request:
            with self.assertRaisesRegex(SpotifyError, "autoryzuj"):
                spotify.playback()
            tick.return_value = 115
            with self.assertRaisesRegex(SpotifyError, "autoryzuj"):
                spotify.playback()
            tick.return_value = 131
            with self.assertRaisesRegex(SpotifyError, "autoryzuj"):
                spotify.playback()
            self.assertEqual(request.call_count, 3)

    def test_403_on_playback_does_not_keep_calling_provider(self):
        spotify = Spotify(self.cfg)
        spotify.token = Mock(return_value="synthetic")
        denied = HTTPError("https://api.spotify.com", 403, "denied", {}, None)
        with patch("kadius_clock.spotify.fetch_json", side_effect=denied) as request:
            for _ in range(2):
                with self.assertRaisesRegex(SpotifyError, "uprawnienia"):
                    spotify.playback()
            request.assert_called_once()

    def test_render_for_minute_keeps_five_second_poll_interval_and_has_no_seek(self):
        os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1")
        from kadius_clock.app import UI
        self.player.spotify = Mock(configured=True)
        self.player.spotify.playback.return_value = web_state()
        ui = UI(self.cfg, self.player, windowed=True)
        self.addCleanup(ui.pg.quit)
        self.addCleanup(ui.station_logos.close)
        with patch("kadius_clock.player.time.monotonic") as clock, patch.object(self.player, "submit") as submit:
            for tenth in range(600):
                clock.return_value = 100 + tenth / 10
                self.player.poll()
                ui.render(datetime(2026, 11, 27, 12))
                if tenth == 1:
                    ui.touch((580, 296))
                    submit.assert_not_called()
            self.assertEqual(self.player.spotify.playback.call_count, 12)
        self.assertNotIn("next", [action for _, action, _ in ui.buttons])

    def test_tapping_seek_bar_dispatches_position_for_rendered_item(self):
        os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1")
        from kadius_clock.app import UI
        ui = UI(self.cfg, self.player, windowed=True)
        self.addCleanup(ui.pg.quit)
        self.addCleanup(ui.station_logos.close)
        state = web_state()
        state["actions"]["seeking"] = False
        self.player.update_spotify_playback(state)
        sample = self.player.snapshot()["playback_progress"]
        ui.full_player = True
        ui.render(datetime(2026, 11, 27, 12))
        rect = next(rect for rect, action, _ in ui.buttons if action == "seek")
        self.assertEqual(rect.height, 48)
        with patch.object(self.player, "submit") as submit:
            ui.touch(rect.center)
            submit.assert_called_once_with("seek", (sample.item_id, sample.device_id,
                                                      sample.duration_ms, round(sample.duration_ms / 2)))

    def test_drag_previews_without_seeking_and_commits_once_on_release(self):
        os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1")
        from kadius_clock.app import UI
        ui = UI(self.cfg, self.player, windowed=True)
        self.addCleanup(ui.pg.quit)
        self.addCleanup(ui.station_logos.close)
        state = web_state()
        state["actions"]["seeking"] = False
        self.player.update_spotify_playback(state)
        ui.full_player = True
        day = datetime(2026, 11, 27, 12)
        ui.render(day)
        rect, identity = next((rect, target) for rect, action, target in ui.buttons if action == "seek")
        position = (rect.right + 100, rect.centery)
        with patch.object(self.player, "submit") as submit:
            ui.pointer("down", rect.center, "finger")
            ui.pointer("move", position, "finger")
            ui.pointer("up", position, "other-finger")
            with patch.object(ui, "text", wraps=ui.text) as text:
                ui.render(day)
                seconds = (identity[-1] - 1) // 1000
                self.assertIn(f"{seconds // 60}:{seconds % 60:02}", [c.args[0] for c in text.call_args_list])
            submit.assert_not_called()
            ui.pointer("up", position, "finger")
            ui.pointer("up", position, "finger")
            submit.assert_called_once_with("seek", (*identity, identity[-1] - 1))
            submit.reset_mock()
            ui.pointer("down", rect.center, "finger")
            ui.pointer("cancel")
            ui.pointer("up", position, "finger")
            submit.assert_not_called()
            ui.pointer("down", rect.center, "finger")
            state["item"]["uri"] = "spotify:track:different"
            self.player.update_spotify_playback(state)
            ui.pointer("up", position, "finger")
            submit.assert_not_called()

    def test_seek_uses_current_item_and_rechecks_it_before_writing(self):
        self.player.spotify = Mock(configured=True)
        state = web_state()
        state["actions"]["seeking"] = False
        self.player.spotify.playback.return_value = state
        self.player.update_spotify_playback(state)
        sample = self.player.snapshot()["playback_progress"]
        target = (sample.item_id, sample.device_id, sample.duration_ms, 10)
        self.player.execute("seek", target)
        self.player.spotify.control.assert_called_once_with("seek", 10)
        self.player.spotify.control.reset_mock()
        state["item"]["uri"] = "spotify:track:different"
        self.assertFalse(self.player.execute("seek", target))
        self.player.spotify.control.assert_not_called()

    def test_stale_hitbox_rechecks_controls_without_dispatch(self):
        os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1")
        from kadius_clock.app import UI
        ui = UI(self.cfg, self.player, windowed=True)
        self.addCleanup(ui.pg.quit)
        self.addCleanup(ui.station_logos.close)
        self.player.update(state="playing", spotify_commands=frozenset({"pause"}))
        ui.render(datetime(2026, 11, 27, 12))
        tap = next(rect.center for rect, action, _ in ui.buttons if action == "toggle")
        self.player.update(spotify_commands=frozenset())
        with patch.object(self.player, "submit") as submit:
            ui.touch(tap)
            self.player.update(source="radio")
            ui.touch(tap)
        submit.assert_not_called()
