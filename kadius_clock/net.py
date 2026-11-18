"""Bounded network reads and a last-good weather cache."""
import json
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .core import atomic_json, read_json


def fetch(url, *, method="GET", data=None, headers=None, limit=1024 * 1024):
    request = Request(url, data=data, method=method,
                      headers={"User-Agent": "KADIUS-Music-Clock/1.0", **(headers or {})})
    with urlopen(request, timeout=6) as response:
        body = response.read(limit + 1)
        if len(body) > limit:
            raise ValueError("Odpowiedź sieciowa przekracza limit")
        return body


def fetch_json(url, **kwargs):
    body = fetch(url, **kwargs)
    return json.loads(body) if body else None


class Weather:
    def __init__(self, cfg, cache):
        self.cfg, self.cache = cfg, cache
        self.value = read_json(cache, {})

    def update(self):
        query = urlencode({"latitude": self.cfg["latitude"], "longitude": self.cfg["longitude"],
                           "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                           "timezone": "Europe/Warsaw"})
        current = fetch_json("https://api.open-meteo.com/v1/forecast?" + query)["current"]
        # Check required fields before replacing the last-good cache.
        for field in ("temperature_2m", "apparent_temperature", "weather_code", "wind_speed_10m"):
            if not isinstance(current[field], (int, float)):
                raise ValueError("Brak danych pogodowych")
        self.value = {**current, "fetched_at": time.time()}
        atomic_json(self.cache, self.value)
        return self.value
