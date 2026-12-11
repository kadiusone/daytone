"""Discover official packages in the web service and share the result with the touchscreen."""
import asyncio
import hashlib
import json
import logging
import re
import time
from contextlib import suppress

from aiohttp import ClientError, ClientSession, ClientTimeout
from yarl import URL

from .core import atomic_json, read_json
from .ota_client import MAX_PACKAGE

REPO = 'kadiusone/daytone'
LATEST = f'https://api.github.com/repos/{REPO}/releases/latest'
CACHE_FILE = 'github-update.json'
CHECK_INTERVAL = 6 * 60 * 60
RETRY_INTERVAL = 15 * 60
VERSION = r'(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})'
STABLE_TAG = re.compile('v' + VERSION)
INSTALLED_VERSION = re.compile(VERSION + r'(-[a-z0-9.-]{1,32})?')


def is_newer(tag, installed):
    candidate = STABLE_TAG.fullmatch(tag)
    current = INSTALLED_VERSION.fullmatch(installed)
    if not candidate or not current:
        return False
    release_number = tuple(map(int, candidate.groups()))
    installed_number = tuple(map(int, current.groups()[:3]))
    return (release_number, True) > (installed_number, current.group(4) is None)


def package_url(tag):
    return f'https://github.com/{REPO}/releases/download/{tag}/daytone-{tag[1:]}.daytone'


def find_update(release, installed):
    if not isinstance(release, dict):
        raise ValueError('Invalid release metadata')
    tag = release.get('tag_name', '')
    if not isinstance(tag, str) or not STABLE_TAG.fullmatch(tag) or release.get('draft') or release.get('prerelease'):
        return {'status': 'no_package'}
    if not is_newer(tag, installed):
        return {'status': 'current'}
    for asset in release.get('assets', []):
        if (asset.get('name') == f'daytone-{tag[1:]}.daytone'
                and asset.get('state') == 'uploaded'
                and type(asset.get('size')) is int and 0 < asset['size'] <= MAX_PACKAGE):
            digest = asset.get('digest')
            if digest is not None and not (isinstance(digest, str) and re.fullmatch(r'sha256:[0-9a-f]{64}', digest)):
                continue
            return dict(status='available', tag=tag, size=asset['size'], digest=digest)
    return {'status': 'no_package'}


def cached_update(path, installed):
    cached = read_json(path)
    if isinstance(cached, dict) and cached.get('installed') == installed:
        checked = cached.get('checked')
        if type(checked) in (float, int) and 0 <= time.time() - checked < CHECK_INTERVAL + 2 * RETRY_INTERVAL:
            return cached
    return {'status': 'checking'}


async def bounded_read(response, limit):
    if response.content_length is not None and response.content_length > limit:
        raise ValueError('Response too large')
    data = bytearray()
    async for chunk in response.content.iter_chunked(64 * 1024):
        if len(data) + len(chunk) > limit:
            raise ValueError('Response too large')
        data.extend(chunk)
    return bytes(data)


async def discover(session, installed):
    async with session.get(LATEST, allow_redirects=False, headers={'Accept': 'application/vnd.github+json'}) as response:
        if response.status == 404:
            return {'status': 'no_package'}
        if response.status != 200:
            raise ValueError('GitHub release lookup failed')
        return find_update(json.loads(await bounded_read(response, 256 * 1024)), installed)


async def poll_releases(_app, path, installed):
    async def poll():
        async with ClientSession(timeout=ClientTimeout(total=10), headers={'User-Agent': 'Daytone'}) as session:
            while True:
                try:
                    result = await discover(session, installed)
                except (ClientError, asyncio.TimeoutError, ValueError, TypeError, AttributeError):
                    result = {'status': 'offline'}
                result.update(installed=installed, checked=time.time())
                try:
                    await asyncio.to_thread(atomic_json, path, result)
                except OSError:
                    logging.getLogger(__name__).warning('Could not write GitHub update status', exc_info=True)
                await asyncio.sleep(RETRY_INTERVAL if result['status'] == 'offline' else CHECK_INTERVAL)

    task = asyncio.create_task(poll())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


async def download_package(offer):
    async with ClientSession(timeout=ClientTimeout(total=60), headers={'User-Agent': 'Daytone'}) as session:
        url = package_url(offer['tag'])
        async with session.get(url, allow_redirects=False) as response:
            if response.status in (301, 302, 303, 307, 308):
                location = URL(response.headers.get('Location', ''))
                if (location.scheme != 'https' or location.port != 443 or location.user is not None
                        or location.host not in ('release-assets.githubusercontent.com', 'objects.githubusercontent.com')):
                    raise ValueError('Unexpected GitHub download redirect')
            elif response.status == 200:
                location = None
                data = await bounded_read(response, offer['size'])
            else:
                raise ValueError('GitHub download failed')
        if location is not None:
            async with session.get(location, allow_redirects=False) as response:
                if response.status != 200:
                    raise ValueError('GitHub asset download failed')
                data = await bounded_read(response, offer['size'])
    if len(data) != offer['size'] or (offer['digest'] and offer['digest'] != 'sha256:' + hashlib.sha256(data).hexdigest()):
        raise ValueError('Package differs from GitHub release metadata')
    return data
