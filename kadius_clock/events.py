"""Raspotify onevent hook, including blocking sink-open radio exclusion."""
import fcntl
import os
import time
from pathlib import Path

from .core import atomic_json, read_json
from .mpd import MPD

EVENT_FILE = "/run/raspotify/kadius-events.json"


def merge_event(old, env, now):
    event = env.get("PLAYER_EVENT", "")
    result = dict(old)
    result["updated_at"] = now
    result["event"] = event
    if event == "track_changed":
        result.update(title=env.get("NAME", ""), artist=env.get("ARTISTS", "").replace("\n", ", "),
                      album=env.get("ALBUM", ""), cover=env.get("COVERS", "").split("\n")[0],
                      track_id=env.get("TRACK_ID", ""))
    if event in ("playing", "paused", "stopped", "unavailable", "session_disconnected"):
        result["state"] = event
    if event == "session_disconnected":
        result = {"state": event, "updated_at": now}
    if "VOLUME" in env:
        result["volume"] = round(int(env["VOLUME"]) * 100 / 65535)
    return result


def main():
    env = os.environ
    # emit-sink-events makes sink 'running' synchronous, before audio starts.
    if env.get("PLAYER_EVENT") in ("sink", "playing") and env.get("SINK_STATUS", "running") == "running":
        try:
            MPD().commands(("stop",))
        except (OSError, RuntimeError):
            pass  # MPD being down must not prevent Spotify audio.
    path = Path(EVENT_FILE)
    with open(path.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        atomic_json(path, merge_event(read_json(path, {}), env, time.time()), mode=0o644)


if __name__ == "__main__":
    main()
