"""Serialized source switching and background services; Pygame never waits for I/O."""
import io
import logging
import queue
import subprocess
import threading
import time
from pathlib import Path

from .core import atomic_json, http_url, read_json
from .preferences import DISPLAY_FILE, Preferences, defaults
from .mpd import MPD
from .net import Weather, fetch
from .spotify import Spotify
from .stations import StationStore, StationConflict, seed_stations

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
        self.station_store = None if demo else StationStore(Path(cfg["state_dir"]) / "stations.json", cfg["stations"])
        stations, station_error = seed_stations(cfg["stations"]), ""
        self.station_revision = 0
        if self.station_store:
            try:
                document = self.station_store.read()
                stations, self.station_revision = document["stations"], document["revision"]
            except (OSError, ValueError):
                station_error = "Nie można odczytać listy stacji. Zachowano konfigurację."
        self.data = {"source": "spotify", "state": "stopped", "title": "Wybierz Daytone w Spotify",
                     "artist": "Spotify Connect • Premium", "cover_url": "", "art": None,
                     "station": 0 if stations else None, "stations": stations, "stations_error": station_error,
                     "volume": 50, "error": "", "weather": {},
                     "api": self.spotify.configured or demo, "busy": False,
                     "stations_revision": self.station_revision, "reorder_pending": False, "reorder_error": "",
                     "wifi": {"state": "unknown", "signal": None}}
        self.preferences = Preferences(Path(cfg["state_dir"]) / DISPLAY_FILE, cfg,
                                       legacy_path=Path(cfg["state_dir"]) / "display.json")
        self.data["display_settings"] = defaults(cfg)
        self.data["preferences_error"] = ""
        if not demo:
            self.refresh_preferences()
        self.next_status = 0
        self.weather = Weather(cfg["weather"], Path(cfg["state_dir"]) / "weather.json")
        self.threads = []
        self.next_api = 0
        self.started_at = 0  # /run is cleared on boot; an active session survives UI restart.
        self.connect_enabled = True

    def snapshot(self):
        with self.lock:
            result = dict(self.data)
            index = result["station"]
            result["station_id"] = (result["stations"][index]["id"]
                                    if index is not None and 0 <= index < len(result["stations"]) else None)
            return result

    def refresh_preferences(self):
        try:
            self.update(display_settings=self.preferences.read(), preferences_error="")
        except (ValueError, OSError):
            self.update(preferences_error="Nie odczytano ustawień ekranu. Zachowano poprzednie.")

    def publish_status(self):
        if self.demo or time.monotonic() < self.next_status:
            return
        self.next_status = time.monotonic() + 3
        state = self.snapshot()
        safe = {key: state[key] for key in ("source", "state", "title", "artist", "volume", "station_id")}
        safe['wifi'] = state['wifi']
        safe.update(updated_at=time.time(), version="1.1.0")
        try:
            atomic_json(Path(self.cfg["state_dir"]) / "status.json", safe)
        except OSError:
            pass

    def station_index(self, value, state):
        stations = state["stations"]
        if isinstance(value, str):
            for index, station in enumerate(stations):
                if station["id"] == value:
                    return index
        elif type(value) is int and 0 <= value < len(stations):
            return value
        raise ValueError("Stacja nie istnieje. Wybierz ją ponownie.")

    def refresh_stations(self):
        if self.station_store is None:
            return
        document = self.station_store.read()
        state = self.snapshot()
        stations = document["stations"]
        if self.station_revision == document["revision"] and stations == state["stations"]:
            self.update(stations_error="")
            return
        selected = next((i for i, s in enumerate(stations) if s["id"] == state["station_id"]), None)
        changes = dict(stations=stations, station=selected, stations_error="", stations_revision=document['revision'])
        if state["source"] == "radio" and state["station_id"] is not None:
            old = state["stations"][state["station"]]
            new = stations[selected] if selected is not None else None
            if new is None or new["url"] != old["url"]:
                # Publish new indices only after the old stream has safely stopped.
                if not self.demo:
                    self.mpd.commands(("stop",))
                changes.update(state="stopped", title=new["name"] if new else "Wybierz stację" if stations else
                               "Brak stacji radiowych", artist="", cover_url=new.get("cover", "") if new else "")
            else:
                changes["cover_url"] = new.get("cover", "")
                if state["title"] == old["name"]:
                    changes["title"] = new["name"]
                if state["artist"] == old["name"]:
                    changes["artist"] = new["name"]
        elif state["source"] == "radio":
            changes.update(state="stopped", title="Wybierz stację" if stations else "Brak stacji radiowych",
                           artist="", cover_url="")
        elif selected is None:
            changes["station"] = 0 if stations else None
        self.update(**changes)
        self.station_revision = document["revision"]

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
            self.update(title="A moment of calm", artist="Daytone / demo interfejsu", state="playing",
                        weather={"temperature_2m": 8, "apparent_temperature": 6, "weather_code": 2,
                                 "wind_speed_10m": 11, "fetched_at": time.time()})
            return
        for target in (self.run, self.resources, self.wifi_resources):
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            self.threads.append(thread)

    def close(self):
        self.stopping.set()
        for thread in self.threads:
            thread.join(timeout=1)

    def wifi_resources(self):
        from .wifi import read_wifi
        while not self.stopping.is_set():
            try:
                status = read_wifi()
            except Exception:
                status = {'state': 'unknown', 'signal': None}
            self.update(wifi=status)
            self.stopping.wait(5)

    def submit(self, action, value=None):
        if action == 'reorder':
            if self.snapshot()['reorder_pending']:
                return
            self.update(reorder_pending=True, reorder_error='')
            if self.demo:
                self.reorder_stations(*value)
                return
        if action == "station":
            try:
                state = self.snapshot()
                value = state["stations"][self.station_index(value, state)]["id"]
            except ValueError as exc:
                self.update(error=str(exc))
                return
        if self.demo:
            if action == "station":
                state = self.snapshot()
                index = self.station_index(value, state)
                station = state["stations"][index]
                self.update(source="radio", station=index, title=station["name"], artist="Radio internetowe", state="playing")
            elif action == "spotify":
                self.update(source="spotify", title="A moment of calm", artist="Daytone / demo interfejsu")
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
            if action == 'reorder':
                self.update(reorder_pending=False, reorder_error='Poczekaj na wykonanie poleceń')
                return
            self.update(error="Poczekaj na wykonanie poleceń")

    def reorder_stations(self, identifiers, revision):
        # Split the write from the refresh so each failure reports honestly:
        # a failed refresh after a successful write must not say "not saved".
        try:
            if self.station_store:
                self.station_store.reorder(identifiers, revision)
            else:
                state = self.snapshot()
                if revision != state['stations_revision']:
                    raise StationConflict('Lista stacji zmieniła się. Spróbuj ponownie.')
                records = {s['id']: s for s in state['stations']}
                if len(identifiers) != len(records) or set(identifiers) != set(records):
                    raise ValueError('Nieprawidłowa kolejność stacji')
                ordered = [records[identifier] for identifier in identifiers]
                self.update(stations=ordered, stations_revision=revision + 1,
                            station=identifiers.index(state['station_id']) if state['station_id'] else None)
        except StationConflict:
            try:
                self.refresh_stations()
            except (OSError, ValueError, RuntimeError):
                self.update(reorder_error='Lista została zmieniona. Nie odświeżono danych; spróbuj ponownie.')
            else:
                self.update(reorder_error='Lista została zmieniona. Odświeżono dane; spróbuj ponownie.')
        except (OSError, ValueError):
            self.update(reorder_error='Nie zapisano kolejności. Spróbuj ponownie.')
        else:
            try:
                self.refresh_stations()
            except (OSError, ValueError, RuntimeError):
                self.update(reorder_error='Zapisano kolejność, ale nie odświeżono listy. Spróbuj ponownie.')
        finally:
            self.update(reorder_pending=False)

    def execute(self, action, value=None):
        if action == 'reorder':
            self.reorder_stations(*value)
            return
        state = self.snapshot()
        if action == "station":
            index = self.station_index(value, state)
            station = state["stations"][index]
            self.source_service("stop")  # Never play radio if Spotify could not be stopped.
            self.connect_enabled = False
            self.update(source="radio", station=index, state="stopped", title=station["name"],
                        artist="Radio internetowe", cover_url=station.get("cover", ""))
            self.mpd.station(station["url"], state["volume"])
            self.update(state="playing")
        elif action == "spotify":
            self.mpd.commands(("stop",))
            self.started_at = time.time()
            self.source_service("start")
            self.connect_enabled = True
            self.update(source="spotify", state="stopped", title="Wybierz Daytone w Spotify",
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
                    # Reload the selected URL: it may have been edited since STOP.
                    self.execute("station", state["station_id"] or (0 if state["stations"] else None))
            else:
                self.spotify.control("pause" if state["state"] == "playing" else "play")
        elif action in ("next", "previous"):
            if state["source"] == "radio":
                offset = 1 if action == "next" else -1
                if not state["stations"]:
                    raise ValueError("Brak stacji radiowych")
                index = (state["station"] + offset) % len(state["stations"]) if state["station"] is not None else 0
                self.execute("station", state["stations"][index]["id"])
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
            if state["station_id"] is None:
                return
            status, song = self.mpd.status()
            if status.get("error"):
                self.update(error="MPD: " + status["error"])
            station = state["stations"][state["station"]]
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
                        title=event.get("title") or "Wybierz Daytone w Spotify",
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
                self.refresh_preferences()
                try:
                    self.refresh_stations()
                except (OSError, ValueError, RuntimeError):
                    self.update(stations_error="Nie odświeżono listy stacji. Sprawdź plik lub zatrzymanie radia.")
                    if action == "station" or (self.snapshot()["source"] == "radio" and action in ("next", "previous", "toggle")):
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
                self.publish_status()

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
                            thumbnail = ImageOps.contain(img.convert("RGB"), (384, 384))
                            output = io.BytesIO()
                            thumbnail.save(output, format="PNG")
                        if cover == self.snapshot()["cover_url"]:
                            self.update(art=output.getvalue())
                    previous_cover = cover
                except Exception as exc:
                    log.warning("Cover unavailable: %s", type(exc).__name__)
                    next_cover_retry = time.monotonic() + 60
            self.stopping.wait(1)
