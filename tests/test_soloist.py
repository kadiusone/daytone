import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from kadius_clock.core import load_config
from kadius_clock.player import Player
from kadius_clock.soloist import Soloist, playback_state
from kadius_clock.spotify import SpotifyError


class SoloistTests(unittest.TestCase):
    def cfg(self):
        cfg = load_config(Path(__file__).resolve().parents[1] / "config/clock.json")
        cfg["spotify_backend"] = "soloist"
        return cfg

    def test_metadata_and_local_volume(self):
        state = {"status": "playing", "volume": 0, "item": {"decorations": {
            "identity": {"name": "Song"}, "visual_identity": {"cover": [{"url": "https://image/cover"}]},
            "creators": [{"entity": {"decorations": {"identity": {"name": "Artist"}}}}]}}}
        result = playback_state(state, "KADIUS")
        self.assertTrue(result["is_playing"])
        self.assertEqual(result["item"]["name"], "Song")
        self.assertEqual(result["item"]["artists"], [{"name": "Artist"}])
        self.assertEqual(result["device"]["volume_percent"], 0)

    def test_parent_cover_fallback_and_idle_item(self):
        result = playback_state({"status": "paused", "item": {"decorations": {"parent": {"entity": {
            "decorations": {"visual_identity": {"cover": [{"url": "https://image/album"}]}}}}}}}, "KADIUS")
        self.assertEqual(result["item"]["album"]["images"][0]["url"], "https://image/album")
        self.assertFalse(playback_state({}, "KADIUS")["is_playing"])

    def test_local_control_targets_only_loopback(self):
        client = Soloist(self.cfg())
        with patch("kadius_clock.soloist.subprocess.run", return_value=Mock(returncode=0, stdout="")) as run:
            client.control("previous")
        self.assertEqual(run.call_args.args[0], ["/usr/local/bin/soloist", "ctl", "--ws", "127.0.0.1:9090", "prev"])

    def test_cli_failure_is_a_safe_visible_error(self):
        client = Soloist(self.cfg())
        with patch("kadius_clock.soloist.subprocess.run", return_value=Mock(returncode=2, stdout="", stderr="private detail")):
            with self.assertRaises(SpotifyError) as error:
                client.control("play")
        self.assertNotIn("private detail", str(error.exception))

    def test_soloist_source_is_stopped_before_radio(self):
        player = Player(self.cfg())
        player.mpd = Mock()
        order = []
        player.mpd.station.side_effect = lambda *a: order.append("radio")
        with patch("kadius_clock.player.service", side_effect=lambda action, unit: order.append((action, unit))):
            player.execute("station", 0)
        self.assertEqual(order, [("stop", "kadius-soloist.service"), "radio"])
        self.assertTrue(player.snapshot()["api"])

    def test_playing_state_survives_between_local_polls(self):
        player = Player(self.cfg())
        player.spotify = Mock(configured=True)
        player.spotify.playback.return_value = {"is_playing": True, "item": {"name": "Song"},
                                                 "device": {"volume_percent": 40}}
        player.update(error="Old connection error")
        player.poll()
        self.assertEqual(player.snapshot()["state"], "playing")
        self.assertEqual(player.snapshot()["error"], "")
        player.poll()  # No new API snapshot yet; empty legacy events must not reset state.
        self.assertEqual(player.snapshot()["state"], "playing")
        self.assertEqual(player.snapshot()["title"], "Song")
        self.assertEqual(player.spotify.playback.call_count, 1)


if __name__ == "__main__":
    unittest.main()
