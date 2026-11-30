"""Bounded network reads and a last-good weather cache."""
import ipaddress
import json
import os
import socket
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .core import atomic_json, read_json


PANEL_ENDPOINT_FILE = 'panel-endpoint.json'


def lan_panel_authority(address, port):
    if not isinstance(address, str) or type(port) is not int or not 1 <= port <= 65535:
        return None
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return None
    if not ip.is_private or ip.is_loopback or ip.is_unspecified or ip.is_multicast:
        return None
    return f'[{ip}]:{port}' if ip.version == 6 else f'{ip}:{port}'


def read_panel_url(path):
    endpoint = read_json(path)
    if not isinstance(endpoint, dict):
        return None
    host, port = endpoint.get('host'), endpoint.get('port')
    pid, secure = endpoint.get('pid'), endpoint.get('secure')
    authority = lan_panel_authority(host, port)
    if not authority or type(pid) is not int or pid <= 0 or type(secure) is not bool:
        return None
    try:
        os.kill(pid, 0)
        with socket.create_connection((host, port), timeout=0.3, source_address=(host, 0)):
            return f"{'https' if secure else 'http'}://{authority}"
    except (OSError, OverflowError):
        return None


def fetch(url, *, method="GET", data=None, headers=None, limit=1024 * 1024):
    request = Request(url, data=data, method=method,
                      headers={"User-Agent": "Daytone/1.0", **(headers or {})})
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
