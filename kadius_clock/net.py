"""Bounded network reads and a last-good weather cache."""
import asyncio
import ipaddress
import json
import os
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from aiohttp import ClientSession, ClientTimeout, DummyCookieJar, TCPConnector
from aiohttp.abc import AbstractResolver
from yarl import URL

from .core import atomic_json, read_json


PANEL_ENDPOINT_FILE = 'panel-endpoint.json'
_COVER_DNS = ThreadPoolExecutor(max_workers=2, thread_name_prefix='cover-dns')
_COVER_DNS_SLOTS = threading.BoundedSemaphore(2)
_IPV6_PUBLIC_UNICAST = ipaddress.IPv6Network('2000::/3')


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


def _require_public_ip(ip):
    if ip.version == 6 and ip.scope_id is not None:
        raise ValueError('Cover address must be public')
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if (not ip.is_global or ip.is_multicast or ip.is_reserved
            or (ip.version == 6 and (ip not in _IPV6_PUBLIC_UNICAST or ip.sixtofour or ip.teredo))):
        raise ValueError('Cover address must be public')


def _check_cover_url(url):
    host = url.raw_host
    if url.scheme != 'https' or not host or url.raw_user is not None or url.raw_password is not None:
        raise ValueError('Cover URL must use HTTPS without credentials')
    # aiohttp can bypass the resolver for IP literals; check those before connecting.
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if ':' in host or '%' in host:
            raise ValueError('Invalid cover host') from None
        try:
            socket.inet_aton(host.rstrip('.'))
        except OSError:
            return  # DNS names are validated by the connector's resolver.
        raise ValueError('Invalid cover IP literal') from None
    _require_public_ip(ip)


class _CoverResolver(AbstractResolver):
    async def resolve(self, host, port=0, family=socket.AF_UNSPEC):
        # A timed-out libc lookup cannot be interrupted. Keep it out of asyncio.run's
        # executor (which waits on shutdown), and cap the number of pending lookups.
        if not _COVER_DNS_SLOTS.acquire(blocking=False):
            raise OSError('Cover DNS resolver is busy')
        try:
            future = _COVER_DNS.submit(socket.getaddrinfo, host, port, family, socket.SOCK_STREAM)
        except BaseException:
            _COVER_DNS_SLOTS.release()
            raise
        future.add_done_callback(lambda _: _COVER_DNS_SLOTS.release())
        rows = await asyncio.wrap_future(future)
        addresses = []
        for af, _, proto, _, addr in rows:
            _require_public_ip(ipaddress.ip_address(addr[0]))
            if len(addr) == 4 and addr[3]:
                raise ValueError('Cover address must be public')
            # Connect to the validated numeric endpoint while retaining the URL host for TLS.
            addresses.append(dict(hostname=host, host=addr[0], port=addr[1], family=af,
                                  proto=proto, flags=socket.AI_NUMERICHOST))
        if not addresses:
            raise OSError('No cover addresses found')
        return addresses

    async def close(self):
        pass


class _CoverConnector(TCPConnector):
    def __init__(self, **kwargs):
        super().__init__(resolver=_CoverResolver(), use_dns_cache=False, **kwargs)
        self.transports = set()

    async def connect(self, req, traces, timeout):
        connection = await super().connect(req, traces, timeout)
        if connection.transport is not None:
            self.transports.add(connection.transport)
        return connection

    def abort_transports(self):
        # A TLS peer may never finish a graceful shutdown; the worker's loop is short-lived.
        for transport in self.transports:
            transport.abort()


async def _download_cover(url, limit):
    connector = _CoverConnector()
    async with ClientSession(connector=connector, timeout=ClientTimeout(total=None),
                             trust_env=False, cookie_jar=DummyCookieJar(), auto_decompress=False,
                             headers={'User-Agent': 'Daytone/1.0', 'Accept-Encoding': 'identity'}) as session:
        try:
            for hop in range(6):
                _check_cover_url(url)
                async with session.get(url, allow_redirects=False) as response:
                    if response.status in (301, 302, 303, 307, 308):
                        location = response.headers.get('Location')
                        if hop == 5 or not location:
                            raise ValueError('Invalid cover redirect or redirect limit reached')
                        url = url.join(URL(location))
                        continue
                    response.raise_for_status()
                    if not 200 <= response.status < 300:
                        raise ValueError('Unexpected cover response')
                    if response.content_length is not None and response.content_length > limit:
                        raise ValueError('Cover file too large (size limit)')
                    body = bytearray()
                    async for chunk in response.content.iter_chunked(16384):
                        if len(body) + len(chunk) > limit:
                            raise ValueError('Cover file too large (size limit)')
                        body.extend(chunk)
                    return bytes(body)
        finally:
            connector.abort_transports()


def fetch_cover(url, *, limit, timeout=6):
    """Download public HTTPS artwork with one deadline for DNS, redirects and reads."""
    async def download():
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        body = await asyncio.wait_for(_download_cover(URL(url), limit), deadline - loop.time())
        if loop.time() >= deadline:
            raise TimeoutError('Cover download timed out')
        return body

    try:
        return asyncio.run(download())
    except asyncio.TimeoutError as exc:
        raise TimeoutError('Cover download timed out') from exc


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
