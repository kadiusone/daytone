"""Configuration and small, hardware independent building blocks."""
import json
import os
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlparse
from zoneinfo import ZoneInfo


def atomic_json(path, data, mode=0o600):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
            name = f.name
            os.chmod(name, mode)
            json.dump(data, f, ensure_ascii=False)
        os.replace(name, path)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


SAVER_TIMEOUTS = (30, 60, 120, 300)


def load_display_settings(path):
    settings = read_json(path, {}) if path is not None else {}
    if not isinstance(settings, dict):
        settings = {}
    enabled = settings.get("saver_enabled", True)
    timeout = settings.get("saver_seconds", 60)
    return {"saver_enabled": enabled if isinstance(enabled, bool) else True,
            "saver_seconds": timeout if type(timeout) is int and timeout in SAVER_TIMEOUTS else 60}


def minutes(value):
    parsed = datetime.strptime(value, "%H:%M")
    return parsed.hour * 60 + parsed.minute


def is_night(now, start, end):
    a, b = minutes(start), minutes(end)
    current = now.hour * 60 + now.minute
    if a == b:
        return False  # Equal endpoints explicitly disable the schedule.
    return a <= current < b if a < b else current >= a or current < b


def http_url(value, https_only=False):
    parsed = urlparse(value)
    if parsed.scheme not in (("https",) if https_only else ("http", "https")) or not parsed.hostname:
        raise ValueError("Wymagany pełny adres HTTP(S)")
    if parsed.username or parsed.password or any(c in value for c in "\r\n"):
        raise ValueError("Nieprawidłowy adres URL")
    return value


def load_config(path):
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    ZoneInfo(cfg["timezone"])
    if cfg.get("spotify_backend", "raspotify") not in ("raspotify", "soloist"):
        raise ValueError("spotify_backend musi być raspotify lub soloist")
    minutes(cfg["night"]["start"])
    minutes(cfg["night"]["end"])
    if not isinstance(cfg["stations"], list) or len(cfg["stations"]) > 100:
        raise ValueError("Skonfiguruj od 0 do 100 stacji")
    for station in cfg["stations"]:
        if not station["name"].strip():
            raise ValueError("Stacja musi mieć nazwę")
        http_url(station["url"])
        if station.get("cover"):
            http_url(station["cover"], https_only=True)
    weather = cfg["weather"]
    if not (-90 <= weather["latitude"] <= 90 and -180 <= weather["longitude"] <= 180):
        raise ValueError("Nieprawidłowe współrzędne")
    if weather["interval"] < 60 or not 1 <= cfg["mpd_port"] <= 65535:
        raise ValueError("Nieprawidłowy interwał lub port")
    backlight = cfg["backlight"]
    if not all(0 <= backlight[k] <= 100 for k in ("day_percent", "night_percent")):
        raise ValueError("Jasność poza zakresem 0–100")
    return cfg


def weather_description(code):
    if code == 0:
        return "Bezchmurnie"
    if code in (1, 2, 3):
        return "Zachmurzenie"
    if code in (45, 48):
        return "Mgła"
    if code in (51, 53, 55, 56, 57):
        return "Mżawka"
    if code in (61, 63, 65, 66, 67, 80, 81, 82):
        return "Deszcz"
    if code in (71, 73, 75, 77, 85, 86):
        return "Śnieg"
    if code in (95, 96, 99):
        return "Burza"
    return "Pogoda"


class Backlight:
    def __init__(self, cfg):
        self.cfg = cfg
        self.original = None
        self.previous = None

    def set_night(self, night, percent=None):
        if not self.cfg["path"]:
            return False
        if percent is None:
            percent = self.cfg["night_percent" if night else "day_percent"]
        if type(percent) is not int or not 0 <= percent <= 100:
            raise ValueError('Brightness must be an integer from 0 to 100')
        target = (night, percent)
        if self.previous == target:
            return True
        path = Path(self.cfg["path"])
        if self.original is None:
            self.original = path.read_text().strip()
        maximum = int((path.parent / "max_brightness").read_text())
        path.write_text(str(0 if percent == 0 else max(1, round(maximum * percent / 100))))
        self.previous = target
        return True

    def restore(self):
        if self.original is not None:
            Path(self.cfg["path"]).write_text(self.original)
