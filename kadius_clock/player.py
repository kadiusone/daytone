"""Serialized source switching and background services; Pygame never waits for I/O."""
import io
import logging
import queue
import subprocess
import threading
import time
from pathlib import Path

from .core import http_url, read_json
from .mpd import MPD
from .net import Weather, fetch
from .spotify import Spotify

log = logging.getLogger(__name__)


def service(action, unit="raspotify.service"):
    if action not in ("start", "stop"):
        raise ValueError("Unsupported service operation")
    if unit not in ("raspotify.service", "kadius-soloist.service"):
        raise ValueError("Unsupported audio service")
    subprocess.run(["sudo", "-n", "/usr/bin/systemctl", action, unit],
                   check=True, timeout=20, capture_output=True)


class Player:
    def __init__(self, cfg, demo=False):
        self.cfg, self.demo = cfg, demo
        self.mpd = MPD(cfg["mpd_host"], cfg["mpd_port"])
        self.use_soloist = cfg.get("spotify_backend") == "soloist"
        if self.use_soloist:
            from .soloist import Soloist
            self.spotify = Soloist(cfg)
        else:
            self.spotify = Spotify(cfg)
        self.commands = queue.Queue(maxsize=8)
        self.stopping = threading.Event()
        self.lock = threading.Lock()
        self.data = {"source": "spotify", "state": "stopped", "title": "Wybierz KADIUS w Spotify",
                     "artist": "Spotify Connect • Premium", "cover_url": "", "art": None,
                     "station": 0, "volume": 50, "error": "", "weather": {},
                     "api": self.spotify.configured or demo, "busy": False}
        self.weather = Weather(cfg["weather"], Path(cfg["state_dir"]) / "weather.json")
        self.threads = []
        self.next_api = 0
        self.started_at = 0  # /run is cleared on boot; an active session survives UI restart.
        self.connect_enabled = True

    def snapshot(self):
        with self.lock:
            return dict(self.data)

    def source_service(self, action):
        if self.use_soloist:
            service(action, "kadius-soloist.service")
        else:
            service(action)

    def update(self, **kwargs):
        with self.lock:
            if "cover_url" in kwargs and kwargs["cover_url"] != self.data["cover_url"]:
                self.data["art"] = None
            self.data.update(kwargs)

    def start(self):
        if self.demo:
            self.update(title="A moment of calm", artist="KADIUS / demo interfejsu", state="playing",
                        weather={"temperature_2m": 8, "apparent_temperature": 6, "weather_code": 2,
                                 "wind_speed_10m": 11, "fetched_at": time.time()})
            return
        for target in (self.run, self.resources):
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            self.threads.append(thread)

    def close(self):
        self.stopping.set()
        for thread in self.threads:
            thread.join(timeout=1)

    def submit(self, action, value=None):
        if self.demo:
            if action == "station":
                station = self.cfg["stations"][value]
                self.update(source="radio", station=value, title=station["name"], artist="Radio internetowe", state="playing")
            elif action == "spotify":
                self.update(source="spotify", title="A moment of calm", artist="KADIUS / demo interfejsu")
            elif action == "toggle":
                self.update(state="paused" if self.snapshot()["state"] == "playing" else "playing")
            elif action == "volume":
                self.update(volume=max(0, min(100, self.snapshot()["volume"] + value)))
            elif action == "stop":
                self.update(state="stopped")
            return
        try:
            self.commands.put_nowait((action, value))
        except queue.Full:
            self.update(error="Poczekaj na wykonanie poleceń")

    def execute(self, action, value=None):
        state = self.snapshot()
        if action == "station":
            station = self.cfg["stations"][value]
            self.source_service("stop")  # Never play radio if Spotify could not be stopped.
            self.connect_enabled = False
            self.update(source="radio", station=value, state="stopped", title=station["name"],
                        artist="Radio internetowe", cover_url=station.get("cover", ""))
            self.mpd.station(station["url"], state["volume"])
            self.update(state="playing")
        elif action == "spotify":
            self.mpd.commands(("stop",))
            self.started_at = time.time()
            self.source_service("start")
            self.connect_enabled = True
            self.update(source="spotify", state="stopped", title="Wybierz KADIUS w Spotify",
                        artist="Spotify Connect • Premium", cover_url="")
            self.next_api = 0
        elif action == "stop":
            if state["source"] == "radio":
                self.mpd.commands(("stop",))
            else:
                self.source_service("stop")  # Spotify button re-enables discovery.
                self.connect_enabled = False
            self.update(state="stopped", title="Odtwarzanie zatrzymane", cover_url="")
        elif action == "toggle":
            if state["source"] == "radio":
                # Live streams have no meaningful pause/seek: stop and reconnect.
                if state["state"] == "playing":
                    self.mpd.commands(("stop",))
                else:
                    self.mpd.commands(("play",))
            else:
                self.spotify.control("pause" if state["state"] == "playing" else "play")
        elif action in ("next", "previous"):
            if state["source"] == "radio":
                offset = 1 if action == "next" else -1
                self.execute("station", (state["station"] + offset) % len(self.cfg["stations"]))
            else:
                self.spotify.control(action)
        elif action == "volume":
            volume = max(0, min(100, state["volume"] + value))
            if state["source"] == "radio":
                self.mpd.commands(("setvol", volume))
            else:
                self.spotify.control("volume", volume)
            self.update(volume=volume)
        else:
            raise ValueError("Nieznane polecenie")

    def poll(self):
        state = self.snapshot()
        if state["source"] == "radio":
            status, song = self.mpd.status()
            if status.get("error"):
                self.update(error="MPD: " + status["error"])
            station = self.cfg["stations"][state["station"]]
            self.update(state="playing" if status.get("state") == "play" else "stopped",
                        title=song.get("title") or station["name"],
                        artist=song.get("artist") or song.get("name") or station["name"],
                        volume=int(status.get("volume", state["volume"])))
            return
        if not self.connect_enabled:
            return
        event = {} if self.use_soloist else read_json(self.cfg["spotify_events"], {})
        # Ignore events left by the previous service invocation.
        if event and event.get("updated_at", 0) >= self.started_at:
            self.update(state=event.get("state", "stopped"),
                        title=event.get("title") or "Wybierz KADIUS w Spotify",
                        artist=event.get("artist") or "Spotify Connect • Premium",
                        cover_url=event.get("cover", ""), volume=event.get("volume", state["volume"]))
        if self.spotify.configured and time.monotonic() >= self.next_api:
            self.next_api = time.monotonic() + 5
            playback = self.spotify.playback()
            if playback:
                item = playback.get("item") or {}
                images = (item.get("album") or {}).get("images") or item.get("images") or []
                self.update(state="playing" if playback.get("is_playing") else "paused",
                            title=item.get("name", "Spotify"),
                            artist=", ".join(a["name"] for a in item.get("artists", [])) or
                                   (item.get("show") or {}).get("name", "Spotify"),
                            cover_url=images[-1]["url"] if images else "",
                            volume=(playback.get("device") or {}).get("volume_percent") or 0, error="")

    def run(self):
        # Restarting UI does not interrupt an active Connect session.
        while not self.stopping.is_set():
            try:
                try:
                    action, value = self.commands.get(timeout=1)
                except queue.Empty:
                    action = None
                if action:
                    self.update(busy=True, error="")
                    self.execute(action, value)
                self.poll()
            except Exception as exc:
                # Keep the clock alive after MPD/network/service failures. Never log token responses.
                log.warning("Player operation failed: %s", type(exc).__name__)
                message = str(exc) if isinstance(exc, (RuntimeError, ValueError)) else "Błąd połączenia / usługi audio"
                self.update(error=message[:160])
                self.stopping.wait(1)
            finally:
                self.update(busy=False)

    def resources(self):
        from PIL import Image, ImageOps
        self.update(weather=self.weather.value)
        next_weather, previous_cover = 0, None
        next_cover_retry = 0
        while not self.stopping.is_set():
            if time.monotonic() >= next_weather:
                next_weather = time.monotonic() + self.cfg["weather"]["interval"]
                try:
                    self.update(weather=self.weather.update())
                except Exception as exc:
                    log.warning("Weather unavailable: %s", type(exc).__name__)
                    next_weather = time.monotonic() + 60
            cover = self.snapshot()["cover_url"]
            if cover != previous_cover and time.monotonic() >= next_cover_retry:
                self.update(art=None)
                try:
                    if cover:
                        http_url(cover, https_only=True)
                        raw = fetch(cover, limit=4 * 1024 * 1024)
                        with Image.open(io.BytesIO(raw)) as img:
                            if img.width * img.height > 4_000_000:
                                raise ValueError("Cover dimensions too large")
                            thumbnail = ImageOps.fit(img.convert("RGB"), (192, 192))
                            output = io.BytesIO()
                            thumbnail.save(output, format="PNG")
                        if cover == self.snapshot()["cover_url"]:
                            self.update(art=output.getvalue())
                    previous_cover = cover
                except Exception as exc:
                    log.warning("Cover unavailable: %s", type(exc).__name__)
                    next_cover_retry = time.monotonic() + 60
            self.stopping.wait(1)
