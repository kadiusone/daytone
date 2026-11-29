"""Read-only Radio Browser station search."""
import asyncio
import json
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout

from .core import http_url

SEARCH_URL = 'https://all.api.radio-browser.info/json/stations/search'
PAGE_SIZE = 12
MAX_OFFSET = 120
MAX_RESPONSE = 256 * 1024


class CatalogUnavailable(Exception):
    pass


def catalog_url(value, https_only=False):
    if not isinstance(value, str) or not value or len(value) > 2048:
        return ''
    if any(char.isspace() or ord(char) < 32 or char == '\\' for char in value):
        return ''
    try:
        http_url(value, https_only=https_only)
        urlsplit(value).port  # Reject malformed ports.
    except ValueError:
        return ''
    return value


def normalize_station(entry):
    if not isinstance(entry, dict) or not isinstance(entry.get('name'), str):
        return None
    name = ' '.join(entry['name'].split())[:100].rstrip()
    url = catalog_url(entry.get('url_resolved')) or catalog_url(entry.get('url'))
    if not name or any(ord(char) < 32 for char in name) or not url:
        return None
    codec = entry.get('codec')
    bitrate = entry.get('bitrate')
    country = entry.get('countrycode')
    return {
        'name': name,
        'url': url,
        'cover': catalog_url(entry.get('favicon'), https_only=True),
        'host': urlsplit(url).hostname,
        'country': country if isinstance(country, str) and len(country) == 2 else '',
        'codec': codec[:12] if isinstance(codec, str) and codec != 'UNKNOWN' else '',
        'bitrate': bitrate if type(bitrate) is int and 0 < bitrate <= 10000 else 0,
    }


async def search_stations(name, country, offset, user_agent):
    params = {'name': name, 'offset': offset, 'limit': PAGE_SIZE + 1,
              'hidebroken': 'true', 'order': 'clickcount', 'reverse': 'true'}
    if country:
        params['countrycode'] = country
    try:
        async with ClientSession(timeout=ClientTimeout(total=5), auto_decompress=False,
                                 headers={'User-Agent': user_agent, 'Accept-Encoding': 'identity'}) as client:
            async with client.get(SEARCH_URL, params=params, allow_redirects=False) as response:
                if response.status != 200:
                    raise CatalogUnavailable
                try:
                    await response.content.readexactly(MAX_RESPONSE + 1)
                except asyncio.IncompleteReadError as eof:
                    entries = json.loads(eof.partial)
                else:
                    raise CatalogUnavailable
        if not isinstance(entries, list) or len(entries) > PAGE_SIZE + 1:
            raise CatalogUnavailable
    except (ClientError, asyncio.TimeoutError, ValueError, RecursionError) as exc:
        raise CatalogUnavailable from exc

    matches = [station for entry in entries[:PAGE_SIZE] if (station := normalize_station(entry))]
    next_offset = offset + PAGE_SIZE
    return {'stations': matches,
            'next_offset': next_offset if len(entries) > PAGE_SIZE and next_offset <= MAX_OFFSET else None}
