"""Run against Home Assistant Core when it is installed in the test environment."""
import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestServer, unused_port

HAS_HOME_ASSISTANT = importlib.util.find_spec("homeassistant") is not None
BASE = Path(__file__).resolve().parents[1]


@unittest.skipUnless(HAS_HOME_ASSISTANT, "Home Assistant Core is not installed")
class HomeAssistantTests(unittest.IsolatedAsyncioTestCase):
    async def test_config_flow_media_player_and_recovery(self):
        from homeassistant import loader
        from homeassistant.bootstrap import async_from_config_dict
        from homeassistant.core import HomeAssistant
        from homeassistant.data_entry_flow import FlowResultType
        from homeassistant.helpers import entity_registry

        station = "a" * 32
        commands = []
        online = True
        token = "test-token"
        data = {
            "device_id": "b" * 32, "state": "idle", "source": "radio", "station_id": None,
            "stations": [{"id": station, "name": "Test radio"}],
            "actions": ["play", "volume"], "volume": 50,
        }

        async def api(request):
            if request.headers.get("Authorization") != "Bearer " + token:
                return web.Response(status=401)
            if not online:
                return web.Response(status=503)
            if request.method == "POST":
                commands.append(await request.json())
                return web.json_response({"accepted": True}, status=202)
            return web.json_response(data)

        app = web.Application()
        app.router.add_get("/api/playback/v1/status", api)
        app.router.add_post("/api/playback/v1/command", api)
        async with TestServer(app) as peer:
            with tempfile.TemporaryDirectory() as work:
                shutil.copytree(BASE / "custom_components/daytone", Path(work) / "custom_components/daytone",
                                ignore=shutil.ignore_patterns("__pycache__"))
                hass = HomeAssistant(work)
                try:
                    loader.async_setup(hass)
                    hass.config.skip_pip = True
                    config = {"http": {"server_host": "127.0.0.1", "server_port": unused_port()}}
                    self.assertIsNotNone(await async_from_config_dict(config, hass))
                    url = str(peer.make_url("/"))
                    result = await hass.config_entries.flow.async_init("daytone", context={"source": "user"})
                    self.assertEqual(result["type"], FlowResultType.FORM)
                    flow_id = result["flow_id"]
                    result = await hass.config_entries.flow.async_configure(flow_id, {"url": url, "token": "wrong"})
                    self.assertEqual(result["errors"], {"base": "invalid_auth"})
                    result = await hass.config_entries.flow.async_configure(flow_id, {"url": url, "token": token})
                    self.assertEqual(result["type"], FlowResultType.CREATE_ENTRY, result)
                    entry = result["result"]
                    await hass.async_start()
                    await hass.async_block_till_done()
                    registry = entity_registry.async_get(hass)
                    entity = registry.async_get_entity_id("media_player", "daytone", data["device_id"])
                    self.assertIsNotNone(entity)
                    self.assertEqual(hass.states.get(entity).state, "idle")
                    duplicate = await hass.config_entries.flow.async_init("daytone", context={"source": "user"})
                    duplicate = await hass.config_entries.flow.async_configure(
                        duplicate["flow_id"], {"url": url, "token": token},
                    )
                    self.assertEqual(duplicate["reason"], "already_configured")

                    async def action(service, **payload):
                        await hass.services.async_call("media_player", service, {"entity_id": entity, **payload},
                                                       blocking=True)

                    async def update():
                        await entry.runtime_data.async_refresh()
                        return hass.states.get(entity)

                    await action("select_source", source="Test radio")
                    await action("play_media", media_content_type="channel", media_content_id=station)
                    await action("volume_set", volume_level=0.25)
                    self.assertEqual(commands, [{"action": "station", "value": station},
                                                {"action": "station", "value": station},
                                                {"action": "volume", "value": 25}])

                    data.update(source="radio", station_id=station, state="playing", actions=["stop", "volume"])
                    radio = await update()
                    self.assertEqual(radio.attributes["source"], "Test radio")
                    self.assertNotIn("media_duration", radio.attributes)
                    await action("media_stop")
                    self.assertEqual(commands[-1], {"action": "stop"})

                    data.update(source="spotify", station_id=None, state="playing", title="A track", artist="An artist",
                                cover_url="https://example.com/album.jpg", item_id="track-a", actions=["pause", "stop"],
                                position_ms=15000, duration_ms=180000)
                    spotify = await update()
                    self.assertEqual(spotify.attributes["entity_picture"], data["cover_url"])
                    self.assertEqual(spotify.attributes["media_position"], 15)
                    self.assertEqual(spotify.attributes["media_duration"], 180)
                    self.assertIn("track_ends_at", spotify.attributes)
                    await action("media_pause")
                    self.assertEqual(commands[-1], {"action": "pause"})
                    data.update(state="paused", actions=["play", "stop"])
                    paused = await update()
                    self.assertEqual(paused.state, "paused")
                    self.assertNotIn("track_ends_at", paused.attributes)
                    await action("media_play")
                    self.assertEqual(commands[-1], {"action": "play"})

                    data.update(item_id="track-b", state="playing", cover_url="https://example.com/other.jpg",
                                position_ms=0)
                    new_track = await update()
                    self.assertEqual(new_track.attributes["entity_picture"], data["cover_url"])
                    self.assertEqual(new_track.attributes["media_position"], 0)
                    data.update(source="radio", station_id=station, cover_url=None, position_ms=None, duration_ms=None)
                    radio = await update()
                    self.assertNotIn("entity_picture", radio.attributes)
                    self.assertNotIn("media_position", radio.attributes)
                    online = False
                    self.assertEqual((await update()).state, "unavailable")
                    online = True
                    self.assertEqual((await update()).state, "playing")

                    token = "replacement-token"
                    result = await hass.config_entries.flow.async_init("daytone", context={
                        "source": "reconfigure", "entry_id": entry.entry_id,
                    })
                    result = await hass.config_entries.flow.async_configure(
                        result["flow_id"], {"url": url, "token": token},
                    )
                    self.assertEqual(result["reason"], "reconfigure_successful")
                    await hass.async_block_till_done()
                    self.assertEqual(registry.async_get_entity_id("media_player", "daytone", data["device_id"]), entity)
                    self.assertEqual(hass.states.get(entity).state, "playing")
                finally:
                    await hass.async_stop(force=True)
