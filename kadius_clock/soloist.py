"""Official Soloist local controls, using its supported CLI/WebSocket bridge."""
import json
import subprocess

from .spotify import SpotifyError

BIN = "/usr/local/bin/soloist"


def playback_state(state, device_name):
    item = state.get("item") or {}
    decoration = item.get("decorations") or {}
    creators = decoration.get("creators") or []
    artists = [{"name": ((creator.get("entity") or {}).get("decorations") or {}).get("identity", {}).get("name", "")}
               for creator in creators]
    cover = (decoration.get("visual_identity") or {}).get("cover") or []
    if not cover:
        parent = (decoration.get("parent") or {}).get("entity") or {}
        cover = ((parent.get("decorations") or {}).get("visual_identity") or {}).get("cover") or []
    return {"is_playing": state.get("status") == "playing",
            "item": {"name": (decoration.get("identity") or {}).get("name") or "Spotify",
                     "artists": [a for a in artists if a["name"]], "album": {"images": cover}},
            "device": {"name": device_name, "volume_percent": state.get("volume", 40)}}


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
        return playback_state(state, self.name)

    def control(self, action, volume=50):
        commands = {"play": "play", "pause": "pause", "next": "next", "previous": "prev"}
        if action == "volume":
            self.run("volume", str(max(0, min(100, volume))))
        elif action in commands:
            self.run(commands[action])
        else:
            raise ValueError("Nieznane polecenie Soloist")
