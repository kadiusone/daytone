import asyncio
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from kadius_clock.core import load_config
from kadius_clock.playback_api import API_PREFIX, SOCKET_FILE, configure_token
from kadius_clock.player import PLAYBACK_FRESH_SECONDS, PlaybackProgress, Player
from kadius_clock.web import create_app
from kadius_clock.web_access import AccessStore


class PlaybackApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_authenticated_playback_and_fresh_metadata(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as directory:
            cfg = load_config(Path(__file__).resolve().parents[1] / "config/clock.json")
            cfg["state_dir"] = directory
            AccessStore(directory).save({"password_required": False}, 0)
            player = Player(cfg)
            server = threading.Thread(target=player.serve_integration, daemon=True)
            server.start()
            self.addCleanup(server.join, 1)
            self.addCleanup(player.stopping.set)

            async with TestClient(TestServer(create_app(cfg, ["daytone.test"], secure=False))) as client:
                headers = {"Host": "daytone.test"}

                async def status(expected=200):
                    async with client.get(API_PREFIX + "/status", headers=headers) as response:
                        self.assertEqual(response.status, expected, await response.text())
                        return await response.json()

                async def command(expected, **payload):
                    async with client.post(API_PREFIX + "/command", headers=headers, json=payload) as response:
                        self.assertEqual(response.status, expected, await response.text())

                await status(401)
                token = configure_token(directory, True)
                headers["Authorization"] = "Bearer " + token
                for _ in range(50):
                    if (Path(directory) / SOCKET_FILE).exists():
                        break
                    await asyncio.sleep(.01)
                initial = await status()
                async with client.get("/api/status", headers=headers) as response:
                    self.assertEqual(response.status, 401)
                station = initial["stations"][0]["id"]
                self.assertEqual(set(initial["stations"][0]), {"id", "name"})
                await command(404, action="station", value="a" * 32)
                await command(400, action="volume", value=101)
                await command(400, action="volume", value=True)
                await command(202, action="station", value=station)
                self.assertEqual(player.commands.get_nowait(), ("station", station))
                await command(409, action="stop")
                player.update(audio_pending=False)
                with patch.object(player, "source_service"), patch.object(player.mpd, "station") as start:
                    player.execute("station", station)
                    start.assert_called_once()
                    await command(202, action="station", value=station)
                    self.assertTrue(player.commands.empty())
                radio = await status()
                self.assertEqual((radio["state"], radio["station_id"]), ("playing", station))
                self.assertIsNone(radio["position_ms"])
                await command(202, action="volume", value=0)
                self.assertEqual(player.commands.get_nowait(), ("volume_set", 0))
                player.update(audio_pending=False)
                await command(202, action="stop")
                self.assertEqual(player.commands.get_nowait(), ("stop", None))
                with patch.object(player.mpd, "commands"):
                    player.execute("stop")
                self.assertEqual((await status())["state"], "idle")
                player.update(audio_pending=False)

                sampled = time.monotonic()
                sample = PlaybackProgress("track", "spotify", 12000, 30000, True, sampled)
                player.update(source="spotify", state="playing", api=True, title="Track", artist="Artist",
                              spotify_sampled_at=sampled, spotify_commands=frozenset({"pause"}),
                              playback_progress=sample, cover_url="https://example.com/album.png")
                spotify = await status()
                self.assertEqual(spotify["cover_url"], "https://example.com/album.png")
                self.assertEqual(spotify["duration_ms"], 30000)
                self.assertGreaterEqual(spotify["position_ms"], 12000)
                await command(202, action="pause")
                self.assertEqual(player.commands.get_nowait(), ("pause", None))
                with patch.object(player.spotify, "control"):
                    player.execute("pause")
                paused = await status()
                self.assertEqual(paused["state"], "paused")
                self.assertEqual((await status())["position_ms"], paused["position_ms"])
                self.assertIsNotNone(paused["position_at"])
                player.update(spotify_sampled_at=sampled - PLAYBACK_FRESH_SECONDS - 1)
                stale = await status()
                self.assertEqual((stale["state"], stale["cover_url"], stale["position_ms"]), ("idle", None, None))
                player.update(source="radio", state="playing", cover_url="https://example.com/station.png")
                radio = await status()
                self.assertEqual(radio["cover_url"], "https://example.com/station.png")
                self.assertIsNone(radio["position_ms"])

                configure_token(directory, False)
                await status(401)
                headers["Authorization"] = "Bearer " + configure_token(directory, True)
                self.assertEqual((await status())["device_id"], initial["device_id"])
                player.stopping.set()
                await asyncio.to_thread(server.join, 1)
                await status(503)
