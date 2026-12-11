"""LAN administration with optional password; separate from Pygame and audio."""
import argparse
import asyncio
import getpass
import hmac
import ipaddress
import json
import logging
import os
import secrets
import ssl
import subprocess
import time
from pathlib import Path

from aiohttp import ClientError, web
from .core import atomic_json, load_config, read_json
from .github_updates import CACHE_FILE, cached_update, download_package, is_newer, poll_releases
from .net import PANEL_ENDPOINT_FILE, lan_panel_authority
from .photos import AlbumFull, InvalidPhoto, MAX_BYTES, PhotoAlbum
from .playback_api import API_PREFIX, authorized_device, configure_token, player_request, valid_command
from .preferences import (COLOR_THEME_FILE, DISPLAY_FILE, SAVER_APPEARANCE_FILE, TOUCHSCREEN_LANGUAGE_FILE,
                          ColorTheme, Preferences, PreferencesConflict, SaverAppearance, TouchscreenLanguage)
from .radio_catalog import CatalogUnavailable, MAX_OFFSET, PAGE_SIZE, search_stations
from .stations import StationStore, StationConflict
from . import ota_client
from .web_access import AccessStore, AccessConflict, ITERATIONS, password_record, verify_password

VERSION = ota_client.APP_VERSION
COOKIE = '__Host-kadius'
ASSETS = Path(__file__).with_name('web_assets')


def http_problem(exception, code, text):
    problem = exception(text=text)
    problem.daytone_code = code
    return problem


def error_response(status, code, message):
    return web.json_response({'error': message, 'code': code}, status=status)


def service_states():
    units = ['kadius-clock', 'mpd', 'kadius-soloist']
    try:
        result = subprocess.run(['systemctl', 'is-active', *units], capture_output=True, text=True, timeout=3)
        values = result.stdout.splitlines()
        return {name: (values[i] if i < len(values) and values[i] in ('active', 'inactive', 'failed', 'activating')
                       else 'unknown') for i, name in enumerate(units)}
    except (OSError, subprocess.TimeoutExpired):
        return {name: 'unknown' for name in units}


def create_app(cfg, allowed_hosts, secure=True, auth_record=None):
    state_dir = Path(cfg['state_dir'])
    update_path = state_dir / CACHE_FILE
    access = AccessStore(state_dir, auth_record)
    access.read()  # Invalid/missing policy must never silently open the panel.
    hosts = {host.lower() for host in allowed_hosts}
    cookie_name = COOKIE if secure else 'daytone-session'
    sessions, attempts = {}, {}
    login_gate = asyncio.Semaphore(2)
    upload_gate = asyncio.Semaphore(1)
    photo_gate = asyncio.Semaphore(1)
    photos = PhotoAlbum(state_dir)
    catalog_gate = asyncio.Semaphore(2)
    stations = StationStore(state_dir / 'stations.json', cfg['stations'])
    preferences = Preferences(state_dir / DISPLAY_FILE, cfg, legacy_path=state_dir / 'display.json')

    @web.middleware
    async def protection(request, handler):
        try:
            peer = ipaddress.ip_address(request.remote or '')
            if not (peer.is_private or peer.is_loopback) or request.host.lower() not in hosts:
                raise http_problem(web.HTTPForbidden, 'host_forbidden', 'Niedozwolony adres urządzenia')
            if secure and not request.secure:
                raise http_problem(web.HTTPForbidden, 'https_required', 'Wymagane HTTPS')
            if request.path in (API_PREFIX + "/status", API_PREFIX + "/command"):
                device = await asyncio.to_thread(authorized_device, state_dir, request.headers.get("Authorization", ""))
                if not device:
                    raise http_problem(web.HTTPUnauthorized, "token_required", "A valid playback token is required")
                request["playback_device"] = device
                return decorate(await handler(request))
            if request.method not in ('GET', 'HEAD'):
                if request.headers.get('Origin') != f'{request.scheme}://{request.host}':
                    raise http_problem(web.HTTPForbidden, 'origin_forbidden', 'Niedozwolone źródło żądania')
                expected_type = ('application/octet-stream' if request.path in ('/api/ota/install', '/api/photos')
                                 and request.method == 'POST' else 'application/json')
                if request.content_type != expected_type:
                    raise web.HTTPUnsupportedMediaType()
            now = time.monotonic()
            for token in list(sessions):
                if sessions[token]['expires'] <= now:
                    del sessions[token]
            policy = access.read()
            request['policy'] = policy
            session = sessions.get(request.cookies.get(cookie_name, ''))
            if session and (session['revision'] != policy['revision']
                            or (policy['password_required'] and not session['authenticated'])):
                session = None
            if request.path.startswith('/api/') and request.path != '/api/login':
                if request.path == '/api/session' and request.method == 'GET' and not policy['password_required']:
                    request['session'] = session
                    response = await handler(request)
                    return decorate(response)
                if not session:
                    raise http_problem(web.HTTPUnauthorized, 'session_required', 'Zaloguj się ponownie')
                if request.method not in ('GET', 'HEAD') and not hmac.compare_digest(
                        request.headers.get('X-CSRF-Token', ''), session['csrf']):
                    raise http_problem(web.HTTPForbidden, 'csrf_invalid', 'Nieprawidłowe potwierdzenie sesji')
                request['session'] = session
            response = await handler(request)
        except (StationConflict, PreferencesConflict, AccessConflict) as exc:
            response = error_response(409, 'settings_conflict', str(exc))
        except web.HTTPException as exc:
            if exc.status >= 500:
                response = error_response(exc.status, 'service_error', 'Błąd usługi')
            else:
                response = error_response(exc.status, getattr(exc, 'daytone_code', f'http_{exc.status}'), exc.text)
        except (ValueError, KeyError, TypeError):
            response = error_response(400, 'request_invalid', 'Sprawdź pola formularza i odczytaj aktualne dane.')
        except OSError:
            response = error_response(503, 'save_failed', 'Nie zapisano danych. Sprawdź dostępność urządzenia.')
        return decorate(response)

    def decorate(response):
        response.headers.update({'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                                 'Referrer-Policy': 'same-origin', 'X-Frame-Options': 'DENY',
                                 'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; "
                                 "img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
        return response

    app = web.Application(middlewares=[protection], client_max_size=16 * 1024)

    async def asset(request):
        name = {'/': 'index.html', '/app.js': 'app.js', '/app.css': 'app.css'}[request.path]
        content_type = {'index.html': 'text/html', 'app.js': 'application/javascript', 'app.css': 'text/css'}[name]
        return web.Response(body=(ASSETS / name).read_bytes(), content_type=content_type, charset='utf-8',
                            headers={'X-Daytone-Release': ota_client.release_id()})

    async def body(request):
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError('JSON object required')
        return data

    async def login(request):
        policy = request['policy']
        if not policy['password_required']:
            return new_session(policy, authenticated=False)
        now = time.monotonic()
        for peer in list(attempts):
            if attempts[peer][0] < now - 600:
                del attempts[peer]
        peer = request.remote
        window, count = attempts.get(peer, (now, 0))
        if count >= 8 or sum(v[1] for v in attempts.values()) >= 32 or login_gate.locked():
            raise http_problem(web.HTTPTooManyRequests, 'login_throttled', 'Za dużo prób. Spróbuj ponownie za 10 minut.')
        attempts[peer] = (window, count + 1)
        data = await body(request)
        async with login_gate:
            valid = await asyncio.to_thread(verify_password, data.get('password'), policy['password'])
        if not valid:
            raise http_problem(web.HTTPUnauthorized, 'password_invalid', 'Nieprawidłowe hasło')
        attempts.pop(peer, None)
        if access.read()['revision'] != policy['revision']:
            raise http_problem(web.HTTPConflict, 'access_changed', 'Dostęp zmienił się. Spróbuj ponownie.')
        return new_session(policy, authenticated=True)

    def new_session(policy, authenticated):
        if len(sessions) >= 32:
            del sessions[next(iter(sessions))]
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        sessions[token] = dict(csrf=csrf, expires=time.monotonic() + 8 * 3600,
                               revision=policy['revision'], authenticated=authenticated)
        response = web.json_response({'csrf': csrf, 'password_required': policy['password_required']})
        response.set_cookie(cookie_name, token, secure=secure, httponly=True, samesite='Strict', path='/', max_age=8*3600)
        return response

    async def session(request):
        if request['session'] is None:
            return new_session(request['policy'], authenticated=False)
        return web.json_response({'csrf': request['session']['csrf'],
                                  'password_required': request['policy']['password_required']})

    async def access_settings(request):
        if request.method == 'GET':
            return web.json_response(dict(access.public(request['policy']), transport=request.scheme))
        data = await body(request)
        revision = data.pop('revision')
        result = await asyncio.to_thread(access.save, data, revision)
        sessions.clear()
        response = web.json_response(dict(access.public(result), transport=request.scheme))
        response.del_cookie(cookie_name, path='/', secure=secure, httponly=True, samesite='Strict')
        return response

    async def logout(request):
        sessions.pop(request.cookies.get(cookie_name, ''), None)
        response = web.json_response({'ok': True})
        response.del_cookie(cookie_name, path='/', secure=secure, httponly=True, samesite='Strict')
        return response

    async def station_list(request):
        return web.json_response(await asyncio.to_thread(stations.read))

    async def station_search(request):
        name = request.query.get('q', '').strip()
        country = request.query.get('country', 'PL')
        offset = int(request.query.get('offset', '0'))
        if (not 2 <= len(name) <= 100 or any(ord(char) < 32 for char in name)
                or country not in ('PL', '') or not 0 <= offset <= MAX_OFFSET or offset % PAGE_SIZE):
            raise http_problem(web.HTTPBadRequest, 'catalog_query_invalid', 'Wpisz nazwę stacji od 2 do 100 znaków i wybierz poprawny kraj.')
        if catalog_gate.locked():
            raise http_problem(web.HTTPTooManyRequests, 'catalog_busy', 'Trwa wyszukiwanie. Spróbuj za chwilę.')
        async with catalog_gate:
            try:
                result = await search_stations(name, country, offset, f'Daytone/{VERSION}')
            except CatalogUnavailable:
                return error_response(502, 'catalog_unavailable',
                                      'Katalog jest chwilowo niedostępny. Spróbuj ponownie lub dodaj stację ręcznie.')
        return web.json_response(result)

    async def station_order(request):
        data = await body(request)
        if set(data) != {'revision', 'ids'}:
            raise ValueError('fields')
        return web.json_response(await asyncio.to_thread(stations.reorder, data['ids'], data['revision']))

    async def station_change(request):
        data = await body(request)
        revision = data.get('revision')
        if type(revision) is not int or revision < 1:
            raise ValueError('revision')
        if request.method == 'POST':
            if set(data) - {'revision', 'name', 'url', 'cover'}:
                raise ValueError('fields')
            result = await asyncio.to_thread(stations.add, data['name'], data['url'], data.get('cover', ''), revision)
        elif request.method == 'PATCH':
            fields = {k: v for k, v in data.items() if k != 'revision'}
            if fields.keys() == {'favorite'}:
                result = await asyncio.to_thread(stations.set_favorite, request.match_info['id'], fields['favorite'], revision)
            else:
                result = await asyncio.to_thread(stations.edit, request.match_info['id'], fields, revision)
        else:
            if set(data) != {'revision', 'confirm'}:
                raise ValueError('confirmation')
            result = await asyncio.to_thread(stations.delete, request.match_info['id'],
                                             data['confirm'] == request.match_info['id'], revision)
        return web.json_response(result)

    async def settings(request):
        if request.method == 'GET':
            return web.json_response(await asyncio.to_thread(preferences.read))
        data = await body(request)
        revision = data.pop('revision')
        return web.json_response(await asyncio.to_thread(preferences.save, data, revision))

    async def saver_appearance(request):
        store = SaverAppearance(state_dir / SAVER_APPEARANCE_FILE, cfg)
        if request.method == 'GET':
            return web.json_response(await asyncio.to_thread(store.read))
        data = await body(request)
        revision = data.pop('revision')
        return web.json_response(await asyncio.to_thread(store.save, data, revision))

    async def color_theme(request):
        store = ColorTheme(state_dir / COLOR_THEME_FILE, cfg)
        if request.method == 'GET':
            return web.json_response(await asyncio.to_thread(store.read))
        data = await body(request)
        if set(data) != {'revision', 'theme'}:
            raise ValueError('fields')
        return web.json_response(await asyncio.to_thread(store.save, {'theme': data['theme']}, data['revision']))

    async def touchscreen_language(request):
        store = TouchscreenLanguage(state_dir / TOUCHSCREEN_LANGUAGE_FILE, cfg)
        if request.method == 'GET':
            return web.json_response(await asyncio.to_thread(store.read))
        data = await body(request)
        if set(data) != {'revision', 'language'}:
            raise ValueError('fields')
        return web.json_response(await asyncio.to_thread(
            store.save, {'language': data['language']}, data['revision']))

    async def status(request):
        raw = await asyncio.to_thread(read_json, state_dir / 'status.json', {})
        if not isinstance(raw, dict):
            raw = {}
        safe = {k: raw.get(k) for k in ('source', 'state', 'title', 'title_key', 'artist', 'artist_key',
                                             'volume', 'station_id', 'updated_at', 'wifi')}
        safe.update(version=ota_client.version(VERSION), fresh=isinstance(raw.get('updated_at'), (float, int))
                    and 0 <= time.time() - raw['updated_at'] < 15,
                    services=await asyncio.to_thread(service_states))
        return web.json_response(safe)

    async def playback(request):
        data = {"action": "status"}
        if request.method == "POST":
            if request.content_type != "application/json":
                raise web.HTTPUnsupportedMediaType()
            data = await body(request)
            if not valid_command(data):
                raise ValueError("Invalid playback command")
        try:
            result = await asyncio.to_thread(player_request, state_dir, data)
        except (OSError, ValueError):
            return error_response(503, "player_unavailable", "Daytone player is unavailable")
        if request.method != "POST":
            return web.json_response({"device_id": request["playback_device"], **result})
        outcome = result["result"]
        if outcome == "unknown_station":
            return error_response(404, outcome, "Unknown station")
        if outcome in ("busy", "unsupported"):
            return error_response(409, outcome, "The player cannot accept this command now")
        return web.json_response({"accepted": True}, status=202)

    async def photo_list(request):
        return web.json_response({'ids': await asyncio.to_thread(photos.ids)})

    def photo_too_large(size):
        error = web.HTTPRequestEntityTooLarge(max_size=MAX_BYTES, actual_size=size,
                                             text='Zdjęcie może mieć maksymalnie 8 MiB.')
        error.daytone_code = 'photo_too_large'
        return error

    async def photo_upload(request):
        if request.headers.get('Content-Encoding', 'identity').lower() != 'identity':
            raise web.HTTPUnsupportedMediaType()
        crop = request.query.get('fit', 'contain')
        if crop not in ('contain', 'cover'):
            raise ValueError('fit')
        if photo_gate.locked():
            raise http_problem(web.HTTPConflict, 'photo_busy', 'Trwa dodawanie zdjęcia. Spróbuj ponownie.')
        if request.content_length is not None and request.content_length > MAX_BYTES:
            raise photo_too_large(request.content_length)
        async def receive_photo():
            data = bytearray()
            async for chunk in request.content.iter_chunked(64 * 1024):
                size = len(data) + len(chunk)
                if size > MAX_BYTES:
                    raise photo_too_large(size)
                data.extend(chunk)
            return data

        async with photo_gate:
            try:
                data = await asyncio.wait_for(receive_photo(), timeout=30)
            except asyncio.TimeoutError:
                raise http_problem(web.HTTPRequestTimeout, 'photo_timeout', 'Przesyłanie zdjęcia trwało zbyt długo.')
            try:
                photo_id = await asyncio.to_thread(photos.add, data, crop == 'cover')
            except InvalidPhoto:
                raise http_problem(web.HTTPBadRequest, 'photo_invalid', 'Wybierz poprawny JPEG lub PNG do 16 megapikseli.')
            except AlbumFull:
                raise http_problem(web.HTTPConflict, 'photo_album_full', 'Album mieści 50 zdjęć. Usuń jedno, aby dodać kolejne.')
        return web.json_response({'id': photo_id}, status=201)

    async def photo_item(request):
        photo_id = request.match_info['id']
        try:
            path = photos.path(photo_id)
            if request.method == 'DELETE':
                if await body(request) != {'confirm': photo_id}:
                    raise ValueError('confirmation')
                await asyncio.to_thread(path.unlink)
                return web.json_response({'ok': True})
            data = await asyncio.to_thread(path.read_bytes)
        except FileNotFoundError:
            raise http_problem(web.HTTPNotFound, 'photo_missing', 'Tego zdjęcia nie ma już w albumie.')
        return web.Response(body=data, content_type='image/jpeg')

    async def ota_state():
        try:
            result = await asyncio.to_thread(ota_client.request, 'status')
        except OSError:
            result = dict(available=False, busy=False, can_rollback=False, phase='unavailable',
                          message='Aktualizacje wymagają pierwszej instalacji mechanizmu na urządzeniu.')
        return result

    async def ota_status(request):
        result = await ota_state()
        update = cached_update(update_path, ota_client.version())
        result['busy'] = result['busy'] or upload_gate.locked()
        result['github'] = dict(status=update['status'], tag=update.get('tag'))
        return web.json_response(result)

    def verify_upload_idle():
        if upload_gate.locked():
            raise http_problem(web.HTTPConflict, 'upload_busy', 'Trwa inna operacja aktualizacji.')

    async def ota_install_github(request):
        data = await body(request)
        tag = data.get('tag')
        if set(data) != {'tag'} or not isinstance(tag, str):
            raise ValueError('Potwierdzenie wersji')
        verify_upload_idle()
        async with upload_gate:
            installed = ota_client.version()
            offer = cached_update(update_path, installed)
            if offer['status'] != 'available' or tag != offer['tag'] or not is_newer(tag, installed):
                raise http_problem(web.HTTPConflict, 'github_offer_changed', 'Oferta aktualizacji się zmieniła. Sprawdź najnowszą wersję.')
            state = await ota_state()
            if not state['available'] or state['busy']:
                raise http_problem(web.HTTPConflict, 'upload_busy', 'Aktualizator jest teraz niedostępny.')
            try:
                package = await download_package(offer)
            except (ClientError, asyncio.TimeoutError, ValueError):
                return error_response(502, 'github_download_failed', 'Nie udało się pobrać paczki z GitHuba. Spróbuj ponownie.')
            result = await asyncio.to_thread(ota_client.request, 'install', package)
        return web.json_response(result, status=202)

    async def ota_install(request):
        verify_upload_idle()
        if request.content_length is not None and request.content_length > ota_client.MAX_PACKAGE:
            raise web.HTTPRequestEntityTooLarge(max_size=ota_client.MAX_PACKAGE,
                                                actual_size=request.content_length)
        async with upload_gate:
            data = bytearray()
            async def receive():
                async for chunk in request.content.iter_chunked(64 * 1024):
                    if len(data) + len(chunk) > ota_client.MAX_PACKAGE:
                        raise web.HTTPRequestEntityTooLarge(max_size=ota_client.MAX_PACKAGE,
                                                            actual_size=len(data) + len(chunk))
                    data.extend(chunk)
            try:
                await asyncio.wait_for(receive(), timeout=60)
            except asyncio.TimeoutError:
                raise http_problem(web.HTTPRequestTimeout, 'upload_timeout', 'Przesyłanie paczki trwało zbyt długo.')
            if not data:
                raise ValueError('Pusta paczka')
            result = await asyncio.to_thread(ota_client.request, 'install', bytes(data))
        return web.json_response(result, status=202)

    async def ota_rollback(request):
        data = await body(request)
        if set(data) != {'confirm'} or not isinstance(data['confirm'], str) or not data['confirm']:
            raise ValueError('Potwierdzenie przywracania')
        verify_upload_idle()
        async with upload_gate:
            result = await asyncio.to_thread(ota_client.request, 'rollback', expected=data['confirm'])
        return web.json_response(result, status=202)

    app.add_routes([web.get(API_PREFIX + '/status', playback), web.post(API_PREFIX + '/command', playback),
                    web.get('/', asset), web.get('/app.js', asset), web.get('/app.css', asset),
                    web.post('/api/login', login), web.get('/api/session', session), web.post('/api/logout', logout),
                    web.get('/api/stations', station_list), web.post('/api/stations', station_change),
                    web.get('/api/station-search', station_search),
                    web.put('/api/stations/order', station_order),
                    web.patch('/api/stations/{id}', station_change), web.delete('/api/stations/{id}', station_change),
                    web.get('/api/photos', photo_list), web.post('/api/photos', photo_upload),
                    web.get('/api/photos/{id}', photo_item), web.delete('/api/photos/{id}', photo_item),
                    web.get('/api/saver-appearance', saver_appearance), web.put('/api/saver-appearance', saver_appearance),
                    web.get('/api/color-theme', color_theme), web.put('/api/color-theme', color_theme),
                    web.get('/api/touchscreen-language', touchscreen_language),
                    web.put('/api/touchscreen-language', touchscreen_language),
                    web.get('/api/settings', settings), web.put('/api/settings', settings), web.get('/api/status', status),
                    web.get('/api/ota', ota_status), web.post('/api/ota/install', ota_install),
                    web.post('/api/ota/install-github', ota_install_github),
                    web.post('/api/ota/rollback', ota_rollback),
                    web.get('/api/access', access_settings), web.put('/api/access', access_settings)])
    return app


async def publish_panel_endpoint(_app, path, endpoint):
    published = False
    try:
        atomic_json(path, endpoint)
        published = True
    except OSError:
        logging.getLogger(__name__).warning('Could not publish the LAN panel address', exc_info=True)
    try:
        yield
    finally:
        if published and read_json(path) == endpoint:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                logging.getLogger(__name__).warning('Could not remove the LAN panel address', exc_info=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', default='/etc/kadius/clock.json')
    parser.add_argument('--set-password', action='store_true')
    parser.add_argument('--disable-password', action='store_true', help='Explicit local administrator action')
    playback_token = parser.add_mutually_exclusive_group()
    playback_token.add_argument('--create-playback-token', action='store_true', help='Create or replace the Home Assistant token')
    playback_token.add_argument('--revoke-playback-token', action='store_true', help='Disable playback API access')
    parser.add_argument('--bind', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--hosts', nargs='+', default=['localhost:8080', '127.0.0.1:8080'])
    parser.add_argument('--https', action='store_true', help='Use the existing local certificate')
    parser.add_argument('--cert', default='/var/lib/kadius/web/tls.crt')
    parser.add_argument('--key', default='/var/lib/kadius/web/tls.key')
    parser.add_argument('--dev-http', action='store_true', help='Local development only')
    args = parser.parse_args()
    cfg = load_config(args.config)
    if args.create_playback_token or args.revoke_playback_token:
        token = configure_token(cfg["state_dir"], args.create_playback_token)
        print(token if token else "Playback token revoked.")
        return
    if args.set_password or args.disable_password:
        if args.set_password and args.disable_password:
            parser.error('Wybierz ustawienie lub wyłączenie hasła.')
        store = AccessStore(cfg['state_dir'])
        try:
            revision = store.read()['revision']
        except FileNotFoundError:
            revision = 0
        if args.disable_password:
            store.save(dict(password_required=False), revision)
            print('Logowanie wyłączone. Dostęp do panelu ma sieć lokalna.')
            return
        first = getpass.getpass('Nowe hasło panelu (minimum 12 znaków): ')
        second = getpass.getpass('Powtórz hasło: ')
        if first != second:
            parser.error('Hasła nie są jednakowe')
        store.save(dict(password_required=True, password=first, password_confirm=second), revision)
        print('Hasło zapisane. Zrestartuj kadius-web, jeśli panel już działa.')
        return
    if args.dev_http and args.bind != '127.0.0.1':
        parser.error('Tryb HTTP jest dostępny wyłącznie na 127.0.0.1')
    try:
        bind = ipaddress.ip_address(args.bind)
        if not (bind.is_private or bind.is_loopback) or bind.is_unspecified or bind.is_multicast:
            raise ValueError('LAN address required')
    except ValueError:
        parser.error('Wymagany konkretny adres IP sieci lokalnej lub loopback.')
    context = None
    if args.https and not args.dev_http:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(args.cert, args.key)
    secure = context is not None
    app = create_app(cfg, args.hosts, secure=secure)
    update_path = Path(cfg['state_dir']) / CACHE_FILE
    app.cleanup_ctx.append(lambda app: poll_releases(app, update_path, ota_client.version()))
    authority = lan_panel_authority(args.bind, args.port)
    if authority and authority.lower() in {host.lower() for host in args.hosts}:
        endpoint_path = Path(cfg['state_dir']) / PANEL_ENDPOINT_FILE
        endpoint = dict(host=args.bind, port=args.port, secure=secure, pid=os.getpid())
        app.cleanup_ctx.append(lambda app: publish_panel_endpoint(app, endpoint_path, endpoint))
    web.run_app(app, host=args.bind, port=args.port, ssl_context=context,
                access_log=None, keepalive_timeout=15, shutdown_timeout=10)


if __name__ == '__main__':
    main()
