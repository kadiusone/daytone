"""Serialized source switching and background services; Pygame never waits for I/O."""
import io
import logging
import queue
import subprocess
import threading
import time
from typing import NamedTuple
from pathlib import Path

from . import ota_client
from .core import atomic_json, http_url, read_json
from .github_updates import CACHE_FILE, cached_update
from .preferences import (COLOR_THEME_FILE, DISPLAY_FILE, SAVER_APPEARANCE_FILE, TOUCHSCREEN_LANGUAGE_FILE,
                          ColorTheme, Preferences, SaverAppearance, TouchscreenLanguage, defaults)
from .mpd import MPD
from .playback_api import serve_player
from .net import PANEL_ENDPOINT_FILE, Weather, fetch_cover, read_panel_url
from .spotify import Spotify, SpotifyError, web_playback_commands
from .stations import StationStore, StationConflict, seed_stations

log = logging.getLogger(__name__)
AUDIO_ACTIONS = frozenset(('station', 'spotify', 'toggle', 'stop', 'next', 'previous', 'volume', 'seek', 'play', 'pause', 'volume_set'))
TRANSPORT_ACTIONS = frozenset(("toggle", "next", "previous", "volume"))
PLAYBACK_TRANSPORT_ACTIONS = TRANSPORT_ACTIONS | {"play", "pause", "volume_set"}
SPOTIFY_COMMANDS = frozenset(("play", "pause", "next", "previous", "volume", "seek"))
PLAYBACK_FRESH_SECONDS = 15
EMPTY_SPOTIFY_SAMPLE = dict(playback_progress=None, spotify_commands=frozenset(), spotify_sampled_at=None)


def transport_allowed(state, action, now):
    if action == "seek":
        sample = state["playback_progress"]
        return (state["source"] == "spotify" and state["api"] and "seek" in state["spotify_commands"]
                and sample is not None and sample.position(now) is not None)
    if action not in PLAYBACK_TRANSPORT_ACTIONS:
        return True
    if state["source"] == "radio":
        return bool(state["stations"])
    sampled = state["spotify_sampled_at"]
    if not state["api"] or (sampled is not None and not 0 <= now - sampled <= PLAYBACK_FRESH_SECONDS):
        return False
    if action == "toggle":
        action = "pause" if state["state"] == "playing" else "play"
    if action == "volume_set":
        action = "volume"
    return action in state["spotify_commands"]


def media_id(value):
    return value.rsplit(":", 1)[-1] if isinstance(value, str) and value else ""


class PlaybackProgress(NamedTuple):
    item_id: str
    device_id: str
    progress_ms: int
    duration_ms: int
    playing: bool
    sampled_at: float
    speed: float = 1.0

    def position(self, now):
        age = now - self.sampled_at
        if not 0 <= age <= PLAYBACK_FRESH_SECONDS:
            return None
        elapsed = age * 1000 * self.speed if self.playing else 0
        return int(min(self.duration_ms, max(0, self.progress_ms + elapsed)))


def playback_progress(playback, item, device, sampled_at):
    progress = playback.get("progress_ms")
    duration = item.get("duration_ms")
    identity = media_id(item.get("uri") or item.get("id"))
    device_id = device.get("id")
    playing = playback.get("is_playing")
    if (type(progress) is not int or progress < 0 or type(duration) is not int or not 0 < duration < 2**53
            or not identity or not isinstance(device_id, str) or not device_id or type(playing) is not bool
            or device.get("is_active") is not True):
        return None
    progress = min(progress, duration)
    speed = 1.0
    if "position_timestamp_ms" in playback and playing:
        anchor = playback["position_timestamp_ms"]
        speed = playback.get("position_speed")
        wall_ms = time.time() * 1000
        if type(anchor) is not int or not 0 < anchor <= wall_ms or speed is None:
            return None
        # Soloist reports the anchor, not the current value at polling time.
        progress = int(min(duration, progress + (wall_ms - anchor) * speed))
    return PlaybackProgress(identity, device_id, progress, duration, playing, sampled_at, speed)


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
                     "title_key": "spotify_select", "artist": "Spotify Connect • Premium", "artist_key": None, "cover_url": "", "art": None, "art_color": None,
                     "station": 0 if stations else None, "stations": stations, "stations_error": station_error,
                     "volume": 50, "error": "", "poll_error": "", "weather": {},
                     "station_play_error": "", "station_retry": None, "stations_pending": False,
                     "api": self.spotify.configured or demo, "busy": False, "audio_pending": False,
                     "quiet_audio_pending": False, "stations_revision": self.station_revision, "reorder_pending": False, "reorder_error": "",
                     "favorite_pending": False, "favorite_error": "",
                     "wifi": {"state": "unknown", "signal": None}, "panel_url": None,
                     "app_version": ota_client.version(), "update_tag": None}
        self.data.update(EMPTY_SPOTIFY_SAMPLE)
        if demo:
            self.data["spotify_commands"] = SPOTIFY_COMMANDS
        self.preferences = Preferences(Path(cfg["state_dir"]) / DISPLAY_FILE, cfg,
                                       legacy_path=Path(cfg["state_dir"]) / "display.json")
        self.saver_appearance_store = SaverAppearance(Path(cfg["state_dir"]) / SAVER_APPEARANCE_FILE, cfg)
        self.color_theme_store = ColorTheme(Path(cfg["state_dir"]) / COLOR_THEME_FILE, cfg)
        self.data["color_theme"] = self.color_theme_store.default_values(cfg)
        self.data["color_theme_error"] = ""
        self.touchscreen_language_store = TouchscreenLanguage(Path(cfg["state_dir"]) / TOUCHSCREEN_LANGUAGE_FILE, cfg)
        self.data["touchscreen_language"] = self.touchscreen_language_store.default_values(cfg)
        self.data["saver_appearance"] = self.saver_appearance_store.default_values(cfg)
        self.data["saver_appearance_error"] = ""
        self.data["display_settings"] = defaults(cfg)
        self.data["preferences_error"] = ""
        if not demo:
            self.refresh_preferences()
        self.next_status = 0
        self.weather = Weather(cfg["weather"], Path(cfg["state_dir"]) / "weather.json")
        self.threads = []
        self.next_api = 0
        self.started_at = 0  # /run is cleared on boot; an active session survives UI restart.
        self.last_connect_event = None
        self.connect_enabled = True
        self.error_action = None

    def snapshot(self):
        with self.lock:
            result = dict(self.data)
            index = result["station"]
            result["station_id"] = (result["stations"][index]["id"]
                                    if index is not None and 0 <= index < len(result["stations"]) else None)
            return result

    def refresh_preferences(self):
        try:
            self.update(color_theme=self.color_theme_store.read(), color_theme_error="")
        except (ValueError, OSError):
            self.update(color_theme_error="Nie odczytano motywu.")
        try:
            self.update(touchscreen_language=self.touchscreen_language_store.read())
        except (ValueError, OSError):
            pass  # Keep the last readable language.
        try:
            self.update(saver_appearance=self.saver_appearance_store.read(), saver_appearance_error="")
        except (ValueError, OSError):
            self.update(saver_appearance_error="Nie odczytano wyglądu zegara.")
        try:
            self.update(display_settings=self.preferences.read(), preferences_error="")
        except (ValueError, OSError):
            self.update(preferences_error="Nie odczytano ustawień ekranu. Zachowano poprzednie.")

    def publish_status(self):
        if self.demo or time.monotonic() < self.next_status:
            return
        self.next_status = time.monotonic() + 3
        state = self.snapshot()
        safe = {key: state[key] for key in ("source", "state", "title", "title_key", "artist", "artist_key", "volume", "station_id")}
        safe['wifi'] = state['wifi']
        safe.update(updated_at=time.time(), version=state["app_version"])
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
                               "Brak stacji radiowych",
                               title_key=None if new else "radio_select" if stations else "radio_empty",
                               artist="", cover_url=new.get("cover", "") if new else "")
            else:
                changes["cover_url"] = new.get("cover", "")
                if state["title"] == old["name"]:
                    changes["title"] = new["name"]
                if state["artist"] == old["name"]:
                    changes["artist"] = new["name"]
        elif state["source"] == "radio":
            changes.update(state="stopped", title="Wybierz stację" if stations else "Brak stacji radiowych",
                           title_key="radio_select" if stations else "radio_empty", artist="", cover_url="")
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
                self.data.update(art=None, art_color=None)
            if "source" in kwargs and kwargs["source"] != self.data["source"]:
                self.data.update(EMPTY_SPOTIFY_SAMPLE)
                if self.demo:
                    self.data["spotify_commands"] = SPOTIFY_COMMANDS
            for field in ("title", "artist"):
                if field in kwargs:
                    kwargs.setdefault(field + "_key", None)
            self.data.update(kwargs)

    def start(self):
        if self.demo:
            self.update(title="A moment of calm", title_key=None, artist="Daytone / demo interfejsu", artist_key="demo_artist", state="playing",
                        weather={"temperature_2m": 8, "apparent_temperature": 6, "weather_code": 2,
                                 "wind_speed_10m": 11, "fetched_at": time.time()})
            return
        for target in (self.run, self.resources, self.wifi_resources, self.serve_integration):
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            self.threads.append(thread)

    def close(self):
        self.stopping.set()
        for thread in self.threads:
            thread.join(timeout=1)

    def serve_integration(self):
        try:
            serve_player(self)
        except OSError as exc:
            log.warning("Playback API unavailable: %s", type(exc).__name__)

    def integration_status(self):
        state = self.snapshot()
        tick = time.monotonic()
        observed_at = time.time()
        source = state["source"]
        radio = source == "radio"
        sampled = state["spotify_sampled_at"]
        if not radio and state["api"] and (sampled is None or not 0 <= tick - sampled <= PLAYBACK_FRESH_SECONDS):
            playback = "idle"
        else:
            playback = state["state"] if state["state"] in ("playing", "paused") else "idle"
        actions = ["stop"] if playback != "idle" else []
        if radio and state["stations"]:
            actions.append("play")
        elif not radio:
            actions.extend(action for action in ("play", "pause") if transport_allowed(state, action, tick))
        volume = state["volume"]
        if type(volume) is int and 0 <= volume <= 100 and transport_allowed(state, "volume", tick):
            actions.append("volume")
        sample = state["playback_progress"]
        position = None
        if not radio and sample is not None and playback == ("playing" if sample.playing else "paused"):
            position = sample.position(tick)
        cover = None
        cover_url = state["cover_url"]
        if playback != "idle" and isinstance(cover_url, str) and cover_url:
            try:
                cover = http_url(cover_url, https_only=True)
            except ValueError:
                pass
        return dict(source=source, state=playback, station_id=state["station_id"] if radio else None,
                    title=state["title"] if playback != "idle" else None,
                    artist=state["artist"] if playback != "idle" else None,
                    cover_url=cover, volume=volume if "volume" in actions else None,
                    item_id=sample.item_id if position is not None else None,
                    position_ms=position, duration_ms=sample.duration_ms if position is not None else None,
                    position_at=observed_at if position is not None else None, actions=actions,
                    stations=[{"id": station["id"], "name": station["name"]} for station in state["stations"]])

    def integration_command(self, action, value):
        state = self.snapshot()
        if action == "play" and state["source"] == "radio":
            action, value = "station", state["station_id"] or next(
                (station["id"] for station in state["stations"]), None)
        if action == "station":
            if not any(station["id"] == value for station in state["stations"]):
                return "unknown_station"
            if (state["source"] == "radio" and state["station_id"] == value and state["state"] == "playing"
                    and not state["busy"] and not state["audio_pending"]):
                return "accepted"
        if action == "volume":
            action = "volume_set"
        if state["source"] == "radio" and action == "pause":
            return "unsupported"
        if not transport_allowed(state, action, time.monotonic()):
            return "unsupported"
        return "accepted" if self.submit(action, value) else "busy"

    def wifi_resources(self):
        from .wifi import read_wifi
        panel_path = Path(self.cfg["state_dir"]) / PANEL_ENDPOINT_FILE
        update_path = panel_path.with_name(CACHE_FILE)
        installed = self.snapshot()["app_version"]
        while not self.stopping.is_set():
            try:
                status = read_wifi()
            except Exception:
                status = {'state': 'unknown', 'signal': None}
            update = cached_update(update_path, installed)
            self.update(wifi=status, panel_url=read_panel_url(panel_path), update_tag=update.get("tag"))
            self.stopping.wait(5)

    def submit(self, action, value=None):
        if action == "favorite":
            if self.snapshot()["favorite_pending"]:
                return
            if self.demo:
                self.execute(action, value)
                return
            self.update(favorite_pending=True, favorite_error="")
        if action == 'reorder':
            if self.snapshot()['reorder_pending']:
                return
            self.update(reorder_pending=True, reorder_error='')
            if self.demo:
                self.reorder_stations(*value)
                return
        retry_station = action == "retry_station"
        if action == "retry_stations":
            with self.lock:
                if (not self.data["stations_error"] or self.data["stations_pending"]
                        or self.data["busy"] or self.data["audio_pending"] or self.data["reorder_pending"]):
                    return
                self.data["stations_pending"] = True
            if self.demo:
                self.update(stations_error="", stations_pending=False)
                return
        if action == "station" or retry_station:
            try:
                state = self.snapshot()
                value = state["stations"][self.station_index(value, state)]["id"]
            except ValueError:
                if not retry_station:
                    self.update(station_play_error="Stacja nie istnieje. Wybierz inną.", station_retry=None)
                return
        if self.demo:
            if not transport_allowed(self.snapshot(), action, time.monotonic()):
                return
            if retry_station:
                state = self.snapshot()
                if value != state["station_retry"] or state["busy"] or state["audio_pending"]:
                    return
                action = "station"
            if action == "station":
                state = self.snapshot()
                index = self.station_index(value, state)
                station = state["stations"][index]
                self.update(source="radio", station=index, title=station["name"], title_key=None, artist="Radio internetowe", artist_key="internet_radio",
                            state="playing", station_play_error="", station_retry=None)
            elif action == "spotify":
                self.update(source="spotify", title="A moment of calm", title_key=None, artist="Daytone / demo interfejsu", artist_key="demo_artist")
            elif action == "toggle":
                self.update(state="paused" if self.snapshot()["state"] == "playing" else "playing")
            elif action == "seek":
                sample = self.snapshot()["playback_progress"]
                position = self.seek_position(sample, value)
                if position is not None:
                    self.update(playback_progress=sample._replace(progress_ms=position, sampled_at=time.monotonic()))
            elif action == "volume":
                self.update(volume=max(0, min(100, self.snapshot()["volume"] + value)))
            elif action == "stop":
                self.update(state="stopped", playback_progress=None)
            return
        if action in AUDIO_ACTIONS or retry_station:
            with self.lock:
                if (self.data["audio_pending"] or self.data["busy"] or self.data["stations_pending"]
                        or (self.data["source"] == "spotify" and not transport_allowed(self.data, action, time.monotonic()))):
                    return
                if retry_station and (value != self.data["station_retry"]
                                      or not any(s["id"] == value for s in self.data["stations"])):
                    return
                self.data.update(audio_pending=True, quiet_audio_pending=action in ("volume", "volume_set", "seek"))
                if retry_station:
                    action = "station"
        try:
            self.commands.put_nowait((action, value))
            return True
        except queue.Full:
            if action == "favorite":
                self.update(favorite_pending=False, favorite_error="Poczekaj na wykonanie poleceń.")
                return
            if action == "retry_stations":
                self.update(stations_pending=False)
                return
            if action in AUDIO_ACTIONS:
                self.update(audio_pending=False, quiet_audio_pending=False)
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

    @staticmethod
    def seek_position(sample, target):
        item, device, duration, position = target
        if ((item, device, duration) == (sample.item_id, sample.device_id, sample.duration_ms)
                and type(position) is int and 0 <= position < duration):
            return position
        return None

    def execute(self, action, value=None):
        if action == "favorite":
            identifier, enabled, revision = value
            if self.demo:
                stations = [dict(station, favorite=enabled) if station["id"] == identifier else station
                            for station in self.snapshot()["stations"]]
                self.update(stations=stations, favorite_error="")
                return
            try:
                self.station_store.set_favorite(identifier, enabled, revision)
                self.refresh_stations()
            except StationConflict:
                self.update(favorite_error="Lista stacji zmieniła się. Spróbuj ponownie.")
            except (OSError, ValueError, RuntimeError):
                self.update(favorite_error="Nie udało się zapisać lub odczytać ulubionych.")
            return
        if action == 'reorder':
            self.reorder_stations(*value)
            return
        state = self.snapshot()
        tick = time.monotonic()
        if state["source"] == "spotify" and not transport_allowed(state, action, tick):
            return False
        if action == "station":
            try:
                index = self.station_index(value, state)
            except ValueError:
                self.update(station_play_error="Stacja nie istnieje. Wybierz inną.", station_retry=None)
                raise
            station = state["stations"][index]
            try:
                self.source_service("stop")  # Never play radio if Spotify could not be stopped.
                self.connect_enabled = False
                self.update(source="radio", station=index, state="stopped", title=station["name"], title_key=None,
                            artist="Radio internetowe", artist_key="internet_radio", cover_url=station.get("cover", ""),
                            **EMPTY_SPOTIFY_SAMPLE)
                self.mpd.station(station["url"], state["volume"])
            except (OSError, RuntimeError, subprocess.SubprocessError, ValueError):
                self.update(station_play_error="Nie udało się połączyć ze stacją.", station_retry=station["id"])
                raise
            self.update(state="playing", station_play_error="", station_retry=None, poll_error="")
        elif action == "spotify":
            self.mpd.commands(("stop",))
            self.started_at = time.time()
            self.last_connect_event = None
            self.source_service("start")
            self.connect_enabled = True
            self.update(source="spotify", state="stopped", title="Wybierz Daytone w Spotify", title_key="spotify_select",
                        artist="Spotify Connect • Premium", artist_key=None, cover_url="", station_play_error="", station_retry=None, poll_error="",
                        **EMPTY_SPOTIFY_SAMPLE)
            self.next_api = 0
        elif action == "stop":
            if state["source"] == "radio":
                self.mpd.commands(("stop",))
            else:
                self.source_service("stop")  # Spotify button re-enables discovery.
                self.connect_enabled = False
            self.update(state="stopped", title="Odtwarzanie zatrzymane", title_key="playback_stopped", cover_url="", **EMPTY_SPOTIFY_SAMPLE)
        elif action == "toggle":
            if state["source"] == "radio":
                # Live streams have no meaningful pause/seek: stop and reconnect.
                if state["state"] == "playing":
                    self.mpd.commands(("stop",))
                else:
                    # Reload the selected URL: it may have been edited since STOP.
                    self.execute("station", state["station_id"] or (0 if state["stations"] else None))
            else:
                pause = state["state"] == "playing"
                self.spotify.control("pause" if pause else "play")
                self.update(playback_progress=self.frozen_progress(state["playback_progress"]) if pause else None)
        elif action in ("next", "previous"):
            if state["source"] == "radio":
                offset = 1 if action == "next" else -1
                if not state["stations"]:
                    raise ValueError("Brak stacji radiowych")
                index = (state["station"] + offset) % len(state["stations"]) if state["station"] is not None else 0
                self.execute("station", state["stations"][index]["id"])
            else:
                self.spotify.control(action)
                self.update(playback_progress=None)
        elif action == "seek":
            if not transport_allowed(state, action, tick) or self.seek_position(state["playback_progress"], value) is None:
                return False
            playback = self.spotify.playback()
            if not playback:
                return False
            self.update_spotify_playback(playback)
            fresh = self.snapshot()
            if not transport_allowed(fresh, action, time.monotonic()):
                return False
            position = self.seek_position(fresh["playback_progress"], value)
            if position is None:
                return False
            self.spotify.control("seek", position)
            self.next_api = 0
        elif action in ("play", "pause"):
            self.spotify.control(action)
            sample = self.frozen_progress(state["playback_progress"]) if action == "pause" else None
            self.update(state="paused" if action == "pause" else "playing", playback_progress=sample)
            self.next_api = 0
        elif action in ("volume", "volume_set"):
            volume = value if action == "volume_set" else max(0, min(100, state["volume"] + value))
            if state["source"] == "radio":
                self.mpd.commands(("setvol", volume))
            else:
                self.spotify.control("volume", volume)
            self.update(volume=volume)
        else:
            raise ValueError("Nieznane polecenie")

    @staticmethod
    def frozen_progress(sample):
        position = sample.position(time.monotonic()) if sample else None
        return sample._replace(progress_ms=position, playing=False) if position is not None else None

    def poll(self):
        state = self.snapshot()
        if state["source"] == "radio":
            if state["station_id"] is None:
                self.update(poll_error="")
                return
            status, song = self.mpd.status()
            self.update(poll_error="Nie można odtworzyć radia." if status.get("error") else "")
            station = state["stations"][state["station"]]
            self.update(state="playing" if status.get("state") == "play" else "stopped",
                        title=song.get("title") or station["name"], title_key=None,
                        artist=song.get("artist") or song.get("name") or station["name"], artist_key=None,
                        volume=int(status.get("volume", state["volume"])))
            return
        if not self.connect_enabled:
            self.update(poll_error="")
            return
        event = {} if self.use_soloist else read_json(self.cfg["spotify_events"], {})
        stamp = event.get("updated_at", 0)
        # Apply each local event once. An older file must not overwrite a newer API snapshot.
        if event and stamp >= self.started_at and stamp != self.last_connect_event:
            self.last_connect_event = stamp
            event_state = event.get("state", "stopped")
            sample = state["playback_progress"]
            fields = dict(state=event_state, title=event.get("title") or "Wybierz Daytone w Spotify",
                          title_key=None if event.get("title") else "spotify_select",
                          artist=event.get("artist") or "Spotify Connect • Premium", artist_key=None,
                          cover_url=event.get("cover", ""), volume=event.get("volume", state["volume"]))
            event_item = media_id(event.get("track_id"))
            if (event_state in ("stopped", "unavailable", "session_disconnected")
                    or (sample and event.get("event") == "track_changed" and event_item != sample.item_id)):
                fields.update(EMPTY_SPOTIFY_SAMPLE)
            elif sample and event_state == "paused" and sample.playing:
                fields["playback_progress"] = self.frozen_progress(sample)
            elif sample and event_state == "playing" and not sample.playing:
                fields["playback_progress"] = None
            self.update(**fields)
        configured = self.spotify.configured
        if not configured and state["api"]:
            self.update(api=False, **EMPTY_SPOTIFY_SAMPLE)
        elif configured and not state["api"]:
            self.update(api=True)
        if configured and time.monotonic() >= self.next_api:
            self.next_api = time.monotonic() + 5
            playback = self.spotify.playback()
            if playback:
                self.update_spotify_playback(playback)
            else:
                self.update(**EMPTY_SPOTIFY_SAMPLE)
            self.update(poll_error="")
            if self.error_action is None:
                self.update(error="")

    def update_spotify_playback(self, playback):
        item = playback.get("item")
        item = item if isinstance(item, dict) else {}
        device = playback.get("device")
        device = device if isinstance(device, dict) else {}
        album = item.get("album")
        images = (album.get("images") if isinstance(album, dict) else None) or item.get("images")
        image = images[-1] if isinstance(images, list) and images else None
        artists = item.get("artists")
        artists = artists if isinstance(artists, list) else []
        names = [a["name"] for a in artists if isinstance(a, dict) and isinstance(a.get("name"), str)]
        show = item.get("show")
        fields = dict(state="playing" if playback.get("is_playing") is True else "paused",
                      title=item.get("name") or "Spotify", title_key=None,
                      artist=", ".join(names) or (show.get("name") if isinstance(show, dict) else None) or "Spotify",
                      artist_key=None,
                      cover_url=image.get("url", "") if isinstance(image, dict) else "")
        volume = device.get("volume_percent")
        if type(volume) is int and 0 <= volume <= 100:
            fields["volume"] = volume
        tick = time.monotonic()
        commands = playback.get("commands", frozenset()) if self.use_soloist else web_playback_commands(playback)
        self.update(**fields, playback_progress=playback_progress(playback, item, device, tick),
                    spotify_commands=commands, spotify_sampled_at=tick)

    def run(self):
        # Restarting UI does not interrupt an active Connect session.
        while not self.stopping.is_set():
            try:
                action, value = self.commands.get(timeout=1)
            except queue.Empty:
                action, value = None, None
            try:
                self.refresh_preferences()
                action_blocked = False
                try:
                    self.refresh_stations()
                except (OSError, ValueError, RuntimeError):
                    self.update(stations_error="Nie odczytano listy stacji. Zachowano poprzednią.")
                    action_blocked = action == "station" or (self.snapshot()["source"] == "radio"
                                                              and action in ("next", "previous", "toggle"))
                if action and action != "retry_stations" and not action_blocked:
                    if action not in ("volume", "volume_set", "seek", "favorite"):
                        self.update(busy=True)
                    state = self.snapshot()
                    starts_radio = action == "station" or (state["source"] == "radio" and state["stations"]
                        and (action in ("previous", "next") or (action == "toggle" and state["state"] != "playing")))
                    try:
                        executed = self.execute(action, value)
                    except Exception as exc:
                        log.warning("Player command failed: %s", type(exc).__name__)
                        if state["source"] == "spotify" and action in PLAYBACK_TRANSPORT_ACTIONS:
                            self.update(spotify_commands=frozenset())
                        if not (starts_radio and self.snapshot()["station_play_error"]):
                            self.error_action = action
                            self.update(error=str(exc) if isinstance(exc, SpotifyError) else "Nie wykonano polecenia audio.")
                    else:
                        if executed is not False and self.error_action == action:
                            self.error_action = None
                            self.update(error="")
                try:
                    self.poll()
                except Exception as exc:
                    # Never expose raw provider responses or URLs.
                    log.warning("Player status failed: %s", type(exc).__name__)
                    if self.snapshot()["source"] == "spotify":
                        self.update(spotify_commands=frozenset())
                    self.update(poll_error=str(exc) if isinstance(exc, SpotifyError) else "Nie odczytano stanu odtwarzania.")
                    self.stopping.wait(1)
            except Exception as exc:
                log.warning("Player update failed: %s", type(exc).__name__)
                self.update(poll_error="Nie odświeżono stanu odtwarzacza.")
                self.stopping.wait(1)
            finally:
                if action in AUDIO_ACTIONS:
                    self.update(audio_pending=False, quiet_audio_pending=False)
                elif action == "retry_stations":
                    self.update(stations_pending=False)
                elif action == "favorite":
                    self.update(favorite_pending=False)
                self.update(busy=False)
                self.publish_status()

    def resources(self):
        from PIL import Image, ImageOps
        self.update(weather=self.weather.value)
        next_weather = 0
        weather_failed = False
        cover_retry = {}
        while not self.stopping.is_set():
            if time.monotonic() >= next_weather:
                next_weather = time.monotonic() + self.cfg["weather"]["interval"]
                try:
                    self.update(weather=self.weather.update())
                    weather_failed = False
                except Exception as exc:
                    log.warning("Weather unavailable: %s", type(exc).__name__)
                    next_weather = time.monotonic() + 60
                    if not weather_failed:
                        weather_failed = True
                        try:
                            subprocess.run(['/usr/local/lib/daytone-local/recovery', 'probe', 'weather-first-failure'],
                                           timeout=18, check=True)
                        except FileNotFoundError:
                            pass  # The host-side diagnostics are optional and installed outside OTA.
                        except (OSError, subprocess.SubprocessError) as probe_error:
                            log.warning("Wi-Fi probe unavailable: %s", type(probe_error).__name__)
            state = self.snapshot()
            cover = state["cover_url"]
            if (isinstance(cover, str) and cover and state["art"] is None
                    and time.monotonic() >= cover_retry.get(cover, 0)):
                cover_retry.pop(cover, None)
                try:
                    raw = fetch_cover(cover, limit=4 * 1024 * 1024)
                    with Image.open(io.BytesIO(raw)) as img:
                        if img.width * img.height > 4_000_000:
                            raise ValueError("Cover dimensions too large")
                        thumbnail = ImageOps.contain(img.convert("RGB"), (384, 384))
                        output = io.BytesIO()
                        thumbnail.save(output, format="PNG")
                        sample = thumbnail.resize((32, 32), Image.BOX).quantize(colors=5)
                        _, index = max(sample.getcolors())
                        color = tuple(sample.getpalette()[index * 3:index * 3 + 3])
                    with self.lock:
                        if cover == self.data["cover_url"]:
                            self.data.update(art=output.getvalue(), art_color=color)
                except Exception as exc:
                    log.warning("Cover unavailable: %s", type(exc).__name__)
                    cover_retry[cover] = time.monotonic() + 60
                    if len(cover_retry) > 128:
                        del cover_retry[next(iter(cover_retry))]
            self.stopping.wait(1)
