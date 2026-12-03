"""Expose each Daytone as a Home Assistant media player."""
from collections import Counter
from datetime import timedelta

from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([DaytonePlayer(entry.runtime_data, entry.unique_id)])


class DaytonePlayer(CoordinatorEntity, MediaPlayerEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_media_image_remotely_accessible = True

    def __init__(self, coordinator, device_id):
        super().__init__(coordinator)
        self._attr_unique_id = device_id
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, device_id)}, name="Daytone",
                                            manufacturer="Daytone")

    @property
    def state(self):
        return MediaPlayerState(self.coordinator.data["state"])

    @property
    def supported_features(self):
        features = MediaPlayerEntityFeature(0)
        if self.coordinator.data["stations"]:
            features |= MediaPlayerEntityFeature.SELECT_SOURCE | MediaPlayerEntityFeature.PLAY_MEDIA
        for action, feature in (("play", MediaPlayerEntityFeature.PLAY), ("pause", MediaPlayerEntityFeature.PAUSE),
                                ("stop", MediaPlayerEntityFeature.STOP), ("volume", MediaPlayerEntityFeature.VOLUME_SET)):
            if action in self.coordinator.data["actions"]:
                features |= feature
        return features

    @property
    def stations(self):
        stations = self.coordinator.data["stations"]
        names = Counter(station["name"] for station in stations)
        labels = {}
        for station in stations:
            label = station["name"]
            if names[label] > 1:
                label = f"{label} ({station['id'][:8]})"
                while label in names or label in labels:
                    label += "·"
            labels[label] = station["id"]
        return labels

    @property
    def source_list(self):
        return list(self.stations)

    @property
    def source(self):
        if self.coordinator.data["source"] == "spotify":
            return "Spotify"
        current = self.coordinator.data["station_id"]
        return next((name for name, station in self.stations.items() if station == current), None)

    @property
    def volume_level(self):
        volume = self.coordinator.data.get("volume")
        return volume / 100 if volume is not None else None

    @property
    def media_content_type(self):
        if self.state == MediaPlayerState.IDLE:
            return None
        return MediaType.CHANNEL if self.coordinator.data["source"] == "radio" else MediaType.MUSIC

    @property
    def media_content_id(self):
        return self.coordinator.data.get("item_id") or self.coordinator.data.get("station_id")

    @property
    def media_title(self):
        return self.coordinator.data.get("title")

    @property
    def media_artist(self):
        return self.coordinator.data.get("artist")

    @property
    def media_image_url(self):
        return self.coordinator.data.get("cover_url")

    @property
    def media_position(self):
        position = self.coordinator.data.get("position_ms")
        return position // 1000 if position is not None else None

    @property
    def media_duration(self):
        duration = self.coordinator.data.get("duration_ms")
        return (duration + 999) // 1000 if duration is not None else None

    @property
    def media_position_updated_at(self):
        return self.coordinator.data.get("position_time")

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        if self.state == MediaPlayerState.PLAYING and data.get("position_time") is not None:
            ends_at = data["position_time"] + timedelta(milliseconds=data["duration_ms"] - data["position_ms"])
            return {"track_ends_at": ends_at.isoformat()}
        return None

    async def async_select_source(self, source):
        identifier = self.stations.get(source)
        if identifier is None:
            raise HomeAssistantError("Unknown Daytone station")
        await self.coordinator.async_command("station", value=identifier)

    async def async_play_media(self, media_type, media_id, **kwargs):
        if media_type != MediaType.CHANNEL or media_id not in self.stations.values():
            raise HomeAssistantError("Use media type channel and a saved Daytone station ID")
        await self.coordinator.async_command("station", value=media_id)

    async def async_media_play(self):
        await self.coordinator.async_command("play")

    async def async_media_pause(self):
        await self.coordinator.async_command("pause")

    async def async_media_stop(self):
        await self.coordinator.async_command("stop")

    async def async_set_volume_level(self, volume):
        await self.coordinator.async_command("volume", value=round(volume * 100))
