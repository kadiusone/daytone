"""Authenticated LAN administration; separate from Pygame and audio services."""
import argparse
import asyncio
import getpass
import hashlib
import hmac
import ipaddress
import json
import secrets
import ssl
import subprocess
import time
from pathlib import Path

from aiohttp import web
from .core import atomic_json, load_config, read_json
from .preferences import Preferences, PreferencesConflict
from .stations import StationStore, StationConflict

VERSION = '1.1.0'
COOKIE = '__Host-kadius'
ITERATIONS = 600_000
ASSETS = Path(__file__).with_name('web_assets')


def password_record(password):
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        raise ValueError('Hasło musi mieć od 12 do 128 znaków')
    salt = secrets.token_bytes(16)
    return dict(salt=salt.hex(), iterations=ITERATIONS,
                digest=hashlib.pbkdf2_hmac('sha256', password.encode(), salt, ITERATIONS).hex())


def verify_password(password, record):
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        return False
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(record['salt']), record['iterations'])
    return hmac.compare_digest(digest.hex(), record['digest'])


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
    auth = auth_record or read_json(state_dir / 'web-auth.json')
    if (not isinstance(auth, dict) or set(auth) != {'salt', 'iterations', 'digest'}
            or auth.get('iterations') != ITERATIONS or len(auth.get('salt', '')) != 32
            or len(auth.get('digest', '')) != 64):
        raise ValueError('Najpierw ustaw hasło lokalnie: python3 -m kadius_clock.web --set-password')
    bytes.fromhex(auth['salt']); bytes.fromhex(auth['digest'])
    hosts = {host.lower() for host in allowed_hosts}
    cookie_name = COOKIE if secure else 'kadius-dev'
    sessions, attempts = {}, {}
    login_gate = asyncio.Semaphore(2)
    stations = StationStore(state_dir / 'stations.json', cfg['stations'])
    preferences = Preferences(state_dir / 'display.json', cfg)

    @web.middleware
    async def protection(request, handler):
        try:
            peer = ipaddress.ip_address(request.remote or '')
            if not (peer.is_private or peer.is_loopback) or request.host.lower() not in hosts:
                raise web.HTTPForbidden(text='Niedozwolony adres urządzenia')
            if secure and not request.secure:
                raise web.HTTPForbidden(text='Wymagane HTTPS')
            if request.method not in ('GET', 'HEAD'):
                if request.headers.get('Origin') != f'{request.scheme}://{request.host}':
                    raise web.HTTPForbidden(text='Niedozwolone źródło żądania')
                if request.content_type != 'application/json':
                    raise web.HTTPUnsupportedMediaType()
            now = time.monotonic()
            for token in list(sessions):
                if sessions[token]['expires'] <= now:
                    del sessions[token]
            session = sessions.get(request.cookies.get(cookie_name, ''))
            if request.path.startswith('/api/') and request.path != '/api/login':
                if not session:
                    raise web.HTTPUnauthorized(text='Zaloguj się ponownie')
                if request.method not in ('GET', 'HEAD') and not hmac.compare_digest(
                        request.headers.get('X-CSRF-Token', ''), session['csrf']):
                    raise web.HTTPForbidden(text='Nieprawidłowe potwierdzenie sesji')
                request['session'] = session
            response = await handler(request)
        except (StationConflict, PreferencesConflict) as exc:
            response = web.json_response({'error': str(exc)}, status=409)
        except web.HTTPException as exc:
            response = web.json_response({'error': exc.text if exc.status < 500 else 'Błąd usługi'}, status=exc.status)
        except (ValueError, KeyError, TypeError):
            response = web.json_response({'error': 'Sprawdź pola formularza i odczytaj aktualne dane.'}, status=400)
        except OSError:
            response = web.json_response({'error': 'Nie zapisano danych. Sprawdź dostępność urządzenia.'}, status=503)
        response.headers.update({'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                                 'Referrer-Policy': 'same-origin', 'X-Frame-Options': 'DENY',
                                 'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; "
                                 "img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
        return response

    app = web.Application(middlewares=[protection], client_max_size=16 * 1024)

    async def asset(request):
        name = {'/': 'index.html', '/app.js': 'app.js', '/app.css': 'app.css'}[request.path]
        content_type = {'index.html': 'text/html', 'app.js': 'application/javascript', 'app.css': 'text/css'}[name]
        return web.Response(body=(ASSETS / name).read_bytes(), content_type=content_type, charset='utf-8')

    async def body(request):
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError('JSON object required')
        return data

    async def login(request):
        now = time.monotonic()
        for peer in list(attempts):
            if attempts[peer][0] < now - 600:
                del attempts[peer]
        peer = request.remote
        window, count = attempts.get(peer, (now, 0))
        if count >= 8 or sum(v[1] for v in attempts.values()) >= 32 or login_gate.locked():
            raise web.HTTPTooManyRequests(text='Za dużo prób. Spróbuj ponownie za 10 minut.')
        attempts[peer] = (window, count + 1)
        data = await body(request)
        async with login_gate:
            valid = await asyncio.to_thread(verify_password, data.get('password'), auth)
        if not valid:
            raise web.HTTPUnauthorized(text='Nieprawidłowe hasło')
        attempts.pop(peer, None)
        if len(sessions) >= 32:
            del sessions[next(iter(sessions))]
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        sessions[token] = dict(csrf=csrf, expires=now + 8 * 3600)
        response = web.json_response({'csrf': csrf})
        response.set_cookie(cookie_name, token, secure=secure, httponly=True, samesite='Strict', path='/', max_age=8*3600)
        return response

    async def session(request):
        return web.json_response({'csrf': request['session']['csrf']})

    async def logout(request):
        sessions.pop(request.cookies.get(cookie_name, ''), None)
        response = web.json_response({'ok': True})
        response.del_cookie(cookie_name, path='/', secure=secure, httponly=True, samesite='Strict')
        return response

    async def station_list(request):
        return web.json_response(await asyncio.to_thread(stations.read))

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

    async def status(request):
        raw = await asyncio.to_thread(read_json, state_dir / 'status.json', {})
        if not isinstance(raw, dict):
            raw = {}
        safe = {k: raw.get(k) for k in ('source', 'state', 'title', 'artist', 'volume', 'station_id', 'updated_at')}
        safe.update(version=VERSION, fresh=isinstance(raw.get('updated_at'), (float, int))
                    and 0 <= time.time() - raw['updated_at'] < 15,
                    services=await asyncio.to_thread(service_states))
        return web.json_response(safe)

    app.add_routes([web.get('/', asset), web.get('/app.js', asset), web.get('/app.css', asset),
                    web.post('/api/login', login), web.get('/api/session', session), web.post('/api/logout', logout),
                    web.get('/api/stations', station_list), web.post('/api/stations', station_change),
                    web.patch('/api/stations/{id}', station_change), web.delete('/api/stations/{id}', station_change),
                    web.get('/api/settings', settings), web.put('/api/settings', settings), web.get('/api/status', status)])
    return app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', default='/etc/kadius/clock.json')
    parser.add_argument('--set-password', action='store_true')
    parser.add_argument('--bind', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8443)
    parser.add_argument('--hosts', nargs='+', default=['localhost:8443', '127.0.0.1:8443'])
    parser.add_argument('--cert', default='/var/lib/kadius/web/tls.crt')
    parser.add_argument('--key', default='/var/lib/kadius/web/tls.key')
    parser.add_argument('--dev-http', action='store_true', help='Local development only')
    args = parser.parse_args()
    cfg = load_config(args.config)
    if args.set_password:
        first = getpass.getpass('Nowe hasło panelu (minimum 12 znaków): ')
        second = getpass.getpass('Powtórz hasło: ')
        if first != second:
            parser.error('Hasła nie są jednakowe')
        atomic_json(Path(cfg['state_dir']) / 'web-auth.json', password_record(first))
        print('Hasło zapisane. Zrestartuj kadius-web, jeśli panel już działa.')
        return
    if args.dev_http and args.bind != '127.0.0.1':
        parser.error('Tryb HTTP jest dostępny wyłącznie na 127.0.0.1')
    context = None
    if not args.dev_http:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(args.cert, args.key)
    web.run_app(create_app(cfg, args.hosts, secure=not args.dev_http), host=args.bind, port=args.port,
                ssl_context=context, access_log=None, keepalive_timeout=15, shutdown_timeout=10)


if __name__ == '__main__':
    main()
