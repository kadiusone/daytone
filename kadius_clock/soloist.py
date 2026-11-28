"""Official Soloist local controls, using its supported CLI/WebSocket bridge."""
import json
import subprocess
import sys

from .spotify import SpotifyError

BIN = "/usr/local/bin/soloist"


def playback_state(state, device_name):
    if not isinstance(state, dict):
        return {}
    item = state.get("item") or {}
    decoration = item.get("decorations") or {}
    creators = decoration.get("creators") or []
    artists = [{"name": ((creator.get("entity") or {}).get("decorations") or {}).get("identity", {}).get("name", "")}
               for creator in creators]
    cover = (decoration.get("visual_identity") or {}).get("cover") or []
    if not cover:
        parent = (decoration.get("parent") or {}).get("entity") or {}
        cover = ((parent.get("decorations") or {}).get("visual_identity") or {}).get("cover") or []
    playing = state.get("status") == "playing"
    active = state.get("is_active")
    actions = state.get("available_actions")
    commands = set()
    if active is True:
        if isinstance(actions, dict):
            commands.update(action for action, key in (("play", "play"), ("pause", "pause"),
                                                        ("next", "skip_next"), ("previous", "skip_prev"), ("seek", "seek"))
                            if isinstance(actions.get(key), dict))
        if type(state.get("volume")) is int and 0 <= state["volume"] <= 100:
            commands.add("volume")
    position = state.get("position")
    position = position if isinstance(position, dict) else {}
    speed = position.get("speed")
    if type(speed) not in (int, float) or not 0 <= speed <= sys.float_info.max:
        speed = None
    playback = decoration.get("playback")
    return {"is_playing": playing,
            "item": {"name": (decoration.get("identity") or {}).get("name") or "Spotify",
                     "uri": item.get("uri"), "duration_ms": playback.get("duration_ms") if isinstance(playback, dict) else None,
                     "artists": [a for a in artists if a["name"]], "album": {"images": cover}},
            "device": {"id": device_name, "name": device_name, "volume_percent": state.get("volume"),
                       "is_active": active},
            "progress_ms": position.get("position_ms"), "position_timestamp_ms": position.get("timestamp_ms"),
            "position_speed": speed, "commands": frozenset(commands)}


class Soloist:
    configured = True  # Local controls require pairing, not an OAuth Web API token.

    def __init__(self, cfg):
        self.name = cfg["spotify_device_name"]

    def run(self, *args):
        result = subprocess.run([BIN, "ctl", "--ws", "127.0.0.1:9090", *args],
                                capture_output=True, text=True, timeout=4)
        if result.returncode:
            raise SpotifyError("Soloist: wybierz Daytone w Spotify / sprawdź klucz i usługę")
        if len(result.stdout) > 1024 * 1024:
            raise SpotifyError("Zbyt duża odpowiedź Soloist")
        return result.stdout

    def playback(self):
        state = json.loads(self.run("now", "--json"))
        playback = playback_state(state, self.name)
        device = playback.get("device", {})
        return playback if device.get("is_active") is not False else {}

    def control(self, action, volume=50):
        commands = {"play": "play", "pause": "pause", "next": "next", "previous": "prev"}
        if action == "volume":
            self.run("volume", str(max(0, min(100, volume))))
        elif action == "seek":
            self.run("seek", str(volume))
        elif action in commands:
            self.run(commands[action])
        else:
            raise ValueError("Nieznane polecenie Soloist")
