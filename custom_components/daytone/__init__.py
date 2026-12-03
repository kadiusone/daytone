"""Connect Home Assistant to a Daytone player on the local network."""
from datetime import timedelta
import logging

from aiohttp import ClientError, ClientTimeout
from yarl import URL

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

DOMAIN = "daytone"
PLATFORMS = [Platform.MEDIA_PLAYER]
LOGGER = logging.getLogger(__name__)


def panel_url(value):
    url = URL(value.strip())
    if (url.scheme not in ("http", "https") or not url.host or url.user is not None
            or url.path != "/" or url.query_string or url.fragment):
        raise ValueError("Enter the base URL of the Daytone panel")
    return str(url.origin())


class DaytoneClient:
    def __init__(self, hass, url, token):
        self.session = async_get_clientsession(hass)
        self.url = url + "/api/playback/v1"
        self.headers = {"Authorization": "Bearer " + token}

    async def request(self, command=None):
        method, path = ("POST", "command") if command else ("GET", "status")
        async with self.session.request(method, f"{self.url}/{path}", headers=self.headers,
                                        json=command, timeout=ClientTimeout(total=4),
                                        allow_redirects=False) as response:
            if response.status == 401:
                raise ConfigEntryAuthFailed("Daytone playback token was rejected")
            if response.status != (202 if command else 200):
                raise UpdateFailed(f"Daytone returned HTTP {response.status}")
            data = await response.json()
            if not isinstance(data, dict):
                raise UpdateFailed("Daytone returned an invalid response")
            return data


class DaytoneCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, client):
        super().__init__(hass, LOGGER, name=DOMAIN, config_entry=entry,
                         update_interval=timedelta(seconds=3), always_update=False)
        self.client = client

    async def _async_update_data(self):
        try:
            data = await self.client.request()
        except (ClientError, TimeoutError, ValueError) as err:
            raise UpdateFailed("Could not read the Daytone player") from err
        if data.get("device_id") != self.config_entry.unique_id:
            raise UpdateFailed("The address now points to a different Daytone device")

        # Daytone sends the position at response time. Anchor it to Home
        # Assistant's clock and only replace the anchor on meaningful changes.
        position = data.get("position_ms")
        duration = data.get("duration_ms")
        data.pop("position_at", None)
        if position is None or duration is None:
            data["position_time"] = None
            return data
        now = dt_util.utcnow()
        previous = self.data
        if (previous and previous.get("position_time")
                and all(previous.get(key) == data.get(key) for key in ("item_id", "state", "duration_ms"))):
            anchor = previous["position_time"]
            elapsed = (now - anchor).total_seconds() * 1000 if data["state"] == "playing" else 0
            projected = min(duration, previous["position_ms"] + elapsed)
            if abs(projected - position) < 1500:
                data["position_ms"] = previous["position_ms"]
                data["position_time"] = anchor
                return data
        data["position_time"] = now
        return data

    async def async_command(self, action, **args):
        try:
            await self.client.request({"action": action, **args})
        except (ClientError, TimeoutError, ValueError, UpdateFailed, ConfigEntryAuthFailed) as err:
            await self.async_request_refresh()
            raise HomeAssistantError(str(err) if isinstance(err, UpdateFailed)
                                     else "Could not send playback command to Daytone") from err


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    client = DaytoneClient(hass, entry.data["url"], entry.data["token"])
    coordinator = DaytoneCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
