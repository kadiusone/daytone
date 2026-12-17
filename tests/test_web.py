import copy
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import call, patch

from aiohttp.test_utils import TestClient, TestServer
from aiohttp import web
from kadius_clock.core import atomic_json, load_config
from kadius_clock.github_updates import CACHE_FILE, find_update, package_url
from kadius_clock.net import PANEL_ENDPOINT_FILE, read_panel_url
from kadius_clock.preferences import DISPLAY_FILE, Preferences, PreferencesConflict
from kadius_clock.web import create_app, password_record, publish_panel_endpoint, verify_password
from kadius_clock.web_access import AccessStore

BASE = Path(__file__).resolve().parents[1]
PASSWORD = 'local-test-password-123'
AUTH = password_record(PASSWORD)


class WebTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.cfg = load_config(BASE / 'config/clock.json')
        self.cfg['state_dir'] = self.temp.name
        self.client = TestClient(TestServer(create_app(self.cfg, ['kadius.test'], secure=False, auth_record=AUTH)))
        await self.client.start_server()
        self.headers = {'Host': 'kadius.test', 'Origin': 'http://kadius.test'}

    async def asyncTearDown(self):
        await self.client.close()
        self.temp.cleanup()

    async def test_photo_transition_is_shared_with_touchscreen(self):
        from datetime import datetime
        from kadius_clock.app import UI
        from kadius_clock.player import Player

        await self.login()
        path = '/api/settings'
        current = await (await self.client.get(path, headers=self.headers)).json()
        for before, after in (('none', 'crossfade'), ('crossfade', 'none')):
            with self.subTest(web=before, touchscreen=after):
                response = await self.client.put(path, headers=self.headers, json=dict(
                    revision=current['revision'], saver_mode='photos', photo_transition=before,
                ))
                self.assertEqual(response.status, 200, await response.text())
                document = await (await self.client.get(path, headers=self.headers)).json()
                self.assertEqual(document['photo_transition'], before)
                cfg = dict(self.cfg, backlight=dict(self.cfg['backlight'], path=''))
                with patch.dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy'):
                    ui = UI(cfg, Player(cfg), windowed=True)
                    try:
                        now = datetime(2026, 11, 23, 12)
                        ui.render(now)
                        for action, value in (('settings', None), ('photo_transition', after), ('settings_save', None)):
                            if action == 'photo_transition':
                                self.assertEqual(ui.settings_draft['photo_transition'], before)
                            button = next(rect for rect, name, arg in ui.buttons if name == action and arg == value)
                            ui.touch(button.center)
                            ui.render(now)
                    finally:
                        ui.pg.quit()
                current = await (await self.client.get(path, headers=self.headers)).json()
                self.assertEqual(current['photo_transition'], after)

    async def test_photo_transition_duration_migrates_and_validates_through_api(self):
        legacy = Path(self.temp.name) / 'display-v5.json'
        old = dict(revision=7, saver_mode='photos', photo_transition='none', photo_interval=15, photo_shuffle=True)
        atomic_json(legacy, old)
        await self.login()
        path = '/api/settings'

        async def read():
            return await (await self.client.get(path, headers=self.headers)).json()

        current = await read()
        self.assertEqual(current['photo_transition_seconds'], 0.6)
        self.assertEqual({key: current[key] for key in old}, old)
        for seconds in (0.1, 1.25, 5):
            with self.subTest(valid=seconds):
                response = await self.client.put(path, headers=self.headers, json=dict(
                    revision=current['revision'], photo_transition_seconds=seconds,
                ))
                self.assertEqual(response.status, 200, await response.text())
                current = await read()
                self.assertEqual(current, await response.json())
                self.assertEqual(current['photo_transition_seconds'], seconds)
        self.assertEqual(json.loads(legacy.read_text()), old)
        for invalid in (0, 0.09, 5.01, '1.5', True, None, float('nan'), float('inf')):
            with self.subTest(invalid=invalid):
                response = await self.client.put(path, headers=self.headers, json=dict(
                    revision=current['revision'], photo_transition_seconds=invalid,
                ))
                self.assertEqual(response.status, 400, await response.text())
                self.assertEqual(await read(), current)

    async def test_photo_album_requires_session_and_csrf_and_limits_streamed_uploads(self):
        import io
        from PIL import Image
        from kadius_clock.photos import MAX_BYTES

        path = '/api/photos'
        self.assertEqual((await self.client.get(path, headers=self.headers)).status, 401)
        await self.login()
        jpeg = io.BytesIO()
        Image.new('RGB', (32, 24), 'blue').save(jpeg, 'PNG')
        headers = dict(self.headers, **{'Content-Type': 'application/octet-stream'})
        self.assertEqual((await self.client.post(path, data=jpeg.getvalue(),
                         headers=dict(headers, **{'X-CSRF-Token': 'wrong'}))).status, 403)

        async def oversized_stream():
            for _ in range(MAX_BYTES // (64 * 1024)):
                yield bytes(64 * 1024)
            yield b'x'

        for data in (io.BytesIO(bytes(MAX_BYTES + 1)), oversized_stream()):
            response = await self.client.post(path, data=data, headers=headers)
            self.assertEqual(response.status, 413, await response.text())
            self.assertEqual((await response.json())['code'], 'photo_too_large')

        response = await self.client.post(path, data=jpeg.getvalue(), headers=headers)
        self.assertEqual(response.status, 201, await response.text())
        photo_id = (await response.json())['id']
        self.assertEqual(await (await self.client.get(path, headers=self.headers)).json(), {'ids': [photo_id]})
        item = f'{path}/{photo_id}'
        response = await self.client.get(item, headers=self.headers)
        self.assertEqual(response.content_type, 'image/jpeg')
        self.assertEqual(Image.open(io.BytesIO(await response.read())).size, (32, 24))
        self.assertEqual((await self.client.delete(item, json={'confirm': 'other'}, headers=self.headers)).status, 400)
        self.assertEqual((await self.client.delete(item, json={'confirm': photo_id}, headers=self.headers)).status, 200)
        self.assertEqual((await self.client.get(item, headers=self.headers)).status, 404)

    async def test_touchscreen_panel_endpoint_lifecycle(self):
        path = Path(self.temp.name) / PANEL_ENDPOINT_FILE
        endpoint = dict(host='192.168.1.64', port=8088, secure=True, pid=os.getpid())
        service = publish_panel_endpoint(None, path, endpoint)
        await service.__anext__()
        try:
            with patch('kadius_clock.net.socket.create_connection') as connect:
                self.assertEqual(read_panel_url(path), 'https://192.168.1.64:8088')
                connect.assert_called_once_with(('192.168.1.64', 8088), timeout=0.3,
                                                source_address=('192.168.1.64', 0))
                connect.side_effect = OSError('address no longer assigned')
                self.assertIsNone(read_panel_url(path))
        finally:
            await service.aclose()
        self.assertIsNone(read_panel_url(path))
        atomic_json(path, dict(endpoint, host='127.0.0.1'))
        with patch('kadius_clock.net.socket.create_connection') as connect:
            self.assertIsNone(read_panel_url(path))
            connect.assert_not_called()

    async def login(self):
        response = await self.client.post('/api/login', json={'password': PASSWORD}, headers=self.headers)
        self.assertEqual(response.status, 200, await response.text())
        cookie = response.cookies['daytone-session']
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Strict')
        self.headers.update(Cookie='daytone-session=' + cookie.value, **{'X-CSRF-Token': (await response.json())['csrf']})

    async def test_catalog_search_filters_results_and_reuses_station_save(self):
        path = '/api/station-search'
        query = {'q': 'Próba & radio', 'offset': '0'}
        response = await self.client.get(path, params=query, headers=self.headers)
        self.assertEqual(response.status, 401)
        await self.login()
        state_file = Path(self.temp.name) / 'stations.json'
        upstream_requests = []

        async def catalog(request):
            upstream_requests.append(request)
            if request.query['name'] == 'Awaria':
                raise web.HTTPServiceUnavailable()
            if request.query['offset'] == '12':
                return web.json_response([])
            return web.json_response([
                {'name': ' Próba FM ', 'url_resolved': 'http://example.com/live.mp3',
                 'favicon': 'https://example.com:invalid/logo.png', 'codec': 'MP3', 'bitrate': 128,
                 'countrycode': 'PL'},
                {'name': 'Błędna', 'url': 'file:///tmp/audio'},
                *[None] * 11,
            ])

        provider = web.Application()
        provider.router.add_get('/search', catalog)
        async with TestServer(provider) as server:
            with patch('kadius_clock.radio_catalog.SEARCH_URL', str(server.make_url('/search'))):
                result = await self.client.get(path, params=query, headers=self.headers)
                self.assertEqual(result.status, 200, await result.text())
                page = await result.json()
                self.assertEqual(page['next_offset'], 12)
                self.assertEqual(page['stations'], [
                    {'name': 'Próba FM', 'url': 'http://example.com/live.mp3', 'cover': '',
                     'codec': 'MP3', 'bitrate': 128, 'country': 'PL', 'host': 'example.com'},
                ])
                self.assertFalse(state_file.exists())
                self.assertEqual(dict(upstream_requests[0].query),
                                 {'name': 'Próba & radio', 'offset': '0', 'limit': '13', 'hidebroken': 'true',
                                  'order': 'clickcount', 'reverse': 'true', 'countrycode': 'PL'})
                self.assertTrue(upstream_requests[0].headers['User-Agent'].startswith('Daytone/'))
                result = await self.client.get(path, params=dict(query, offset='12', country=''),
                                               headers=self.headers)
                self.assertEqual(await result.json(), {'stations': [], 'next_offset': None})
                self.assertNotIn('countrycode', upstream_requests[-1].query)
                result = await self.client.get(path, params=dict(query, offset='1'), headers=self.headers)
                self.assertEqual(result.status, 400)
                self.assertEqual(len(upstream_requests), 2)
                result = await self.client.get(path, params={'q': 'Awaria'}, headers=self.headers)
                self.assertEqual(result.status, 502)
                payload = await result.json()
                self.assertEqual(payload['code'], 'catalog_unavailable')
                self.assertIn('dodaj stację ręcznie', payload['error'])

        station = {key: page['stations'][0][key] for key in ('name', 'url', 'cover')}
        result = await self.client.post('/api/stations', json=dict(station, revision=1),
                                        headers=dict(self.headers, **{'X-CSRF-Token': 'wrong'}))
        self.assertEqual(result.status, 403)
        result = await self.client.post('/api/stations', json=dict(station, revision=1), headers=self.headers)
        self.assertEqual(result.status, 200, await result.text())
        saved = await result.json()
        result = await self.client.post('/api/stations', json=dict(station, revision=saved['revision']),
                                        headers=self.headers)
        self.assertEqual(result.status, 400)
        self.assertEqual(json.loads(state_file.read_text())['stations'][-1]['url'], station['url'])

    async def anonymous_session(self):
        response = await self.client.get('/api/session', headers=self.headers)
        self.assertEqual(response.status, 200, await response.text())
        data = await response.json()
        self.assertFalse(data['password_required'])
        cookie = response.cookies['daytone-session']
        self.assertFalse(cookie['secure'])
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Strict')
        self.headers.update(Cookie='daytone-session=' + cookie.value, **{'X-CSRF-Token': data['csrf']})

    async def test_touchscreen_language_is_shared_and_revisioned(self):
        from kadius_clock.player import Player

        path = "/api/touchscreen-language"
        response = await self.client.get(path, headers=self.headers)
        self.assertEqual(response.status, 401)
        await self.login()
        player = Player(self.cfg)
        self.assertEqual(player.snapshot()["touchscreen_language"], {"language": "pl", "revision": 0})
        response = await self.client.put(path, json={"language": "en", "revision": 0}, headers=self.headers)
        self.assertEqual(response.status, 200, await response.text())
        player.refresh_preferences()
        self.assertEqual(player.snapshot()["touchscreen_language"], {"language": "en", "revision": 1})

        player.touchscreen_language_store.save({"language": "pl"}, 1)
        response = await self.client.put(path, json={"language": "en", "revision": 1}, headers=self.headers)
        self.assertEqual(response.status, 409)
        response = await self.client.get(path, headers=self.headers)
        self.assertEqual(await response.json(), {"language": "pl", "revision": 2})
        response = await self.client.put(path, json={"language": "de", "revision": 2}, headers=self.headers)
        self.assertEqual(response.status, 400)

    async def test_color_theme_is_shared_and_survives_restart(self):
        from kadius_clock.player import Player

        path = '/api/color-theme'
        await self.login()
        response = await self.client.get('/', headers=self.headers)
        self.assertIn('<option value="light_blue" data-en="Light Blue">Błękitny</option>', await response.text())
        player = Player(self.cfg)
        self.addCleanup(player.close)
        response = await self.client.get(path, headers=self.headers)
        self.assertEqual(await response.json(), {'theme': 'dark', 'revision': 0})
        response = await self.client.put(path, json={'theme': 'light_blue', 'revision': 0}, headers=self.headers)
        self.assertEqual(response.status, 200, await response.text())
        player.refresh_preferences()
        saved = {'theme': 'light_blue', 'revision': 1}
        self.assertEqual(player.snapshot()['color_theme'], saved)
        for theme, revision, status in (('future', 1, 400), ('light', 0, 409)):
            response = await self.client.put(path, json={'theme': theme, 'revision': revision}, headers=self.headers)
            self.assertEqual(response.status, status)
        restarted = Player(self.cfg)
        self.addCleanup(restarted.close)
        self.assertEqual(restarted.snapshot()['color_theme'], saved)

    async def test_clock_appearance_is_shared_and_preserves_legacy_display_settings(self):
        from kadius_clock.preferences import SAVER_APPEARANCE_FILE, SaverAppearance

        await self.login()
        old = Preferences(Path(self.temp.name) / DISPLAY_FILE, self.cfg)
        baseline = old.save({"day_percent": 71}, 0)
        original = old.path.read_bytes()
        appearance = SaverAppearance(Path(self.temp.name) / SAVER_APPEARANCE_FILE, self.cfg)
        self.assertEqual(appearance.read()["style"], "classic")
        response = await self.client.put("/api/saver-appearance",
                        json={"revision": 0, "style": "retro", "night_amber": True}, headers=self.headers)
        self.assertEqual(response.status, 200, await response.text())
        self.assertEqual(await response.json(), appearance.read())
        self.assertEqual(old.path.read_bytes(), original)
        self.assertEqual(old.read(), baseline)
        response = await self.client.put("/api/saver-appearance",
                        json={"revision": 0, "style": "minimal"}, headers=self.headers)
        self.assertEqual(response.status, 409)
        self.assertEqual(appearance.read()["style"], "retro")

    async def test_shared_favorites_survive_reorder_and_reject_deleted_station(self):
        from kadius_clock.stations import StationStore

        await self.login()
        store = StationStore(Path(self.temp.name) / "stations.json", self.cfg["stations"])
        before = store.read()
        raw = store.path.read_bytes()
        identifier = before["stations"][0]["id"]
        url = f"/api/stations/{identifier}"
        response = await self.client.patch(url, json={"revision": before["revision"], "favorite": True},
                                           headers=self.headers)
        self.assertEqual(response.status, 200, await response.text())
        self.assertTrue((await response.json())["stations"][0]["favorite"])
        self.assertEqual(store.path.read_bytes(), raw)
        ids = [station["id"] for station in reversed(before["stations"])]
        reordered = store.reorder(ids, before["revision"])
        self.assertTrue(reordered["stations"][-1]["favorite"])
        removed = store.delete(identifier, True, reordered["revision"])
        response = await self.client.patch(url, json={"revision": reordered["revision"], "favorite": False},
                                           headers=self.headers)
        self.assertEqual(response.status, 409)
        self.assertFalse(any(station.get("favorite") for station in removed["stations"]))
        self.assertEqual(store.read(), removed)

    async def test_password_disable_invalidates_old_session_and_keeps_csrf(self):
        await self.login()
        response = await self.client.put('/api/access', json={'revision': 0, 'password_required': False}, headers=self.headers)
        self.assertEqual(response.status, 200, await response.text())
        self.assertFalse((await response.json())['password_required'])
        response = await self.client.get('/api/stations', headers=self.headers)
        self.assertEqual(response.status, 401)
        await self.anonymous_session()
        response = await self.client.get('/api/stations', headers=self.headers)
        self.assertEqual(response.status, 200)
        for replacement in ({'Origin': 'http://attacker.test'}, {'X-CSRF-Token': 'wrong'}):
            response = await self.client.put('/api/access', json={'revision': 1, 'password_required': True},
                                             headers=dict(self.headers, **replacement))
            self.assertEqual(response.status, 403)
        response = await self.client.post('/api/stations', json={'revision': 1, 'name': 'Anonymous station',
                                                               'url': 'https://example.com/new-radio'}, headers=self.headers)
        self.assertEqual(response.status, 200, await response.text())
        with patch('kadius_clock.web.ota_client.request', return_value={'accepted': True}) as worker:
            response = await self.client.post('/api/ota/install', data=b'signed-package',
                headers=dict(self.headers, **{'Content-Type': 'application/octet-stream'}))
            self.assertEqual(response.status, 202)
            worker.assert_called_once_with('install', b'signed-package')

    async def test_password_can_be_reenabled_using_retained_hash(self):
        store = AccessStore(self.temp.name, AUTH)
        store.save({'password_required': False}, 0)
        await self.anonymous_session()
        response = await self.client.put('/api/access', json={'revision': 1, 'password_required': True}, headers=self.headers)
        self.assertEqual(response.status, 200)
        response = await self.client.get('/api/session', headers=self.headers)
        self.assertEqual(response.status, 401)
        response = await self.client.get('/api/stations', headers=self.headers)
        self.assertEqual(response.status, 401)
        await self.login()
        self.assertTrue(store.read()['password_required'])

    async def test_password_change_is_atomic_hashed_and_requires_new_login(self):
        await self.login()
        new_password = 'a-new-local-password-456'
        response = await self.client.put('/api/access', json={'revision': 0, 'password_required': True,
            'password': new_password, 'password_confirm': new_password}, headers=self.headers)
        self.assertEqual(response.status, 200, await response.text())
        self.assertNotIn(new_password, await response.text())
        self.assertNotIn('digest', await response.text())
        raw = (Path(self.temp.name) / 'web-access.json').read_text()
        self.assertNotIn(new_password, raw)
        response = await self.client.get('/api/session', headers=self.headers)
        self.assertEqual(response.status, 401)
        response = await self.client.post('/api/login', json={'password': PASSWORD}, headers=self.headers)
        self.assertEqual(response.status, 401)
        response = await self.client.post('/api/login', json={'password': new_password}, headers=self.headers)
        self.assertEqual(response.status, 200)

    async def test_access_conflict_validation_and_write_failure_preserve_policy(self):
        await self.login()
        for body, expected in [({'revision': 10, 'password_required': False}, 409),
                               ({'revision': 0, 'password_required': 'false'}, 400),
                               ({'revision': 0, 'password_required': True, 'password': 'short', 'password_confirm': 'short'}, 400),
                               ({'revision': 0, 'password_required': True, 'password': PASSWORD, 'password_confirm': 'different'}, 400)]:
            response = await self.client.put('/api/access', json=body, headers=self.headers)
            self.assertEqual(response.status, expected, await response.text())
        with patch('kadius_clock.web_access.atomic_json', side_effect=OSError('disk full')):
            response = await self.client.put('/api/access', json={'revision': 0, 'password_required': False}, headers=self.headers)
            self.assertEqual(response.status, 503)
        response = await self.client.get('/api/access', headers=self.headers)
        self.assertEqual(response.status, 200)
        data = await response.json()
        self.assertTrue(data['password_required'])
        self.assertEqual(data['revision'], 0)

    async def test_disabled_policy_survives_application_restart(self):
        AccessStore(self.temp.name, AUTH).save({'password_required': False}, 0)
        restarted = TestClient(TestServer(create_app(self.cfg, ['kadius.test'], secure=False)))
        await restarted.start_server()
        try:
            response = await restarted.get('/api/session', headers=self.headers)
            self.assertEqual(response.status, 200)
            self.assertFalse((await response.json())['password_required'])
        finally:
            await restarted.close()

    async def test_invalid_policy_never_falls_back_to_password_free_access(self):
        atomic_json(Path(self.temp.name) / 'web-access.json', {'password_required': False})
        with self.assertRaises(ValueError):
            create_app(self.cfg, ['kadius.test'], secure=False, auth_record=AUTH)

    async def test_access_policy_change_during_password_check_rejects_login(self):
        store = AccessStore(self.temp.name, AUTH)
        def change_access(*_):
            store.save({'password_required': False}, 0)
            return True
        with patch('kadius_clock.web.verify_password', side_effect=change_access):
            response = await self.client.post('/api/login', json={'password': PASSWORD}, headers=self.headers)
            self.assertEqual(response.status, 409)

    def test_main_defaults_to_http_and_refuses_public_or_unspecified_bind(self):
        import io
        from kadius_clock.web import main
        AccessStore(self.temp.name, AUTH).save({'password_required': False}, 0)
        with patch('kadius_clock.web.load_config', return_value=self.cfg), \
                patch('sys.argv', ['web', '--bind', '192.168.1.64']), \
                patch('kadius_clock.web.web.run_app') as run:
            main()
            self.assertIsNone(run.call_args.kwargs['ssl_context'])
            self.assertEqual(run.call_args.kwargs['port'], 8080)
        for address in ('0.0.0.0', '8.8.8.8', '224.0.0.1'):
            with self.subTest(address=address), patch('kadius_clock.web.load_config', return_value=self.cfg), \
                    patch('sys.argv', ['web', '--bind', address]), patch('sys.stderr', io.StringIO()), \
                    self.assertRaises(SystemExit):
                main()

    def test_local_admin_can_initialize_explicitly_without_password(self):
        import io
        from kadius_clock.web import main
        with patch('kadius_clock.web.load_config', return_value=self.cfg), \
                patch('sys.argv', ['web', '--disable-password']), patch('sys.stdout', io.StringIO()):
            main()
        store = AccessStore(self.temp.name)
        self.assertFalse(store.read()['password_required'])
        self.assertIsNone(store.read()['password'])
        with self.assertRaises(ValueError):
            store.save({'password_required': True}, 1)

    async def test_auth_host_origin_csrf_and_logout(self):
        response = await self.client.get('/api/stations', headers=self.headers)
        self.assertEqual(response.status, 401)
        response = await self.client.get('/', headers={'Host': 'attacker.test'})
        self.assertEqual(response.status, 403)
        await self.login()
        for replacement in ({'Origin': 'http://attacker.test'}, {'X-CSRF-Token': 'wrong'}):
            headers = dict(self.headers, **replacement)
            response = await self.client.post('/api/stations', json={}, headers=headers)
            self.assertEqual(response.status, 403)
        response = await self.client.post('/api/logout', json={}, headers=self.headers)
        self.assertEqual(response.status, 200)
        response = await self.client.get('/api/session', headers=self.headers)
        self.assertEqual(response.status, 401)

    async def test_login_rate_limit_and_invalid_body(self):
        for _ in range(8):
            response = await self.client.post('/api/login', json={'password': 'wrong'}, headers=self.headers)
            self.assertEqual(response.status, 401)
            self.assertEqual(await response.json(),
                             {'error': 'Nieprawidłowe hasło', 'code': 'password_invalid'})
        response = await self.client.post('/api/login', json={'password': PASSWORD}, headers=self.headers)
        self.assertEqual(response.status, 429)
        self.assertEqual((await response.json())['code'], 'login_throttled')

    async def test_station_crud_revision_and_confirmation(self):
        await self.login()
        response = await self.client.get('/api/stations', headers=self.headers)
        before = await response.json()
        response = await self.client.post('/api/stations', headers=self.headers,
                                         json=dict(revision=before['revision'], name='Żółć i Łódź', url='https://example.com/radio'))
        self.assertEqual(response.status, 200)
        added = await response.json();identifier = added['stations'][-1]['id']
        response = await self.client.patch('/api/stations/' + identifier, headers=self.headers,
                                          json=dict(revision=before['revision'], name='stale'))
        self.assertEqual(response.status, 409)
        response = await self.client.patch('/api/stations/' + identifier, headers=self.headers,
                                          json=dict(revision=added['revision'], name='Nowa nazwa'))
        edited = await response.json()
        self.assertEqual(edited['stations'][-1]['name'], 'Nowa nazwa')
        response = await self.client.delete('/api/stations/' + identifier, headers=self.headers,
                                           json=dict(revision=edited['revision'], confirm='wrong'))
        self.assertEqual(response.status, 400)
        response = await self.client.delete('/api/stations/' + identifier, headers=self.headers,
                                           json=dict(revision=edited['revision'], confirm=identifier))
        self.assertEqual(len((await response.json())['stations']), len(before['stations']))

    async def test_settings_conflict_with_touchscreen_preserves_night(self):
        await self.login()
        response = await self.client.get('/api/settings', headers=self.headers)
        before = await response.json()
        store = Preferences(Path(self.temp.name) / DISPLAY_FILE, self.cfg, legacy_path=Path(self.temp.name) / 'display.json')
        store.save({'saver_seconds': 120}, before['revision'])
        response = await self.client.put('/api/settings', headers=self.headers,
                                         json=dict(revision=before['revision'], night_start='23:00'))
        self.assertEqual(response.status, 409)
        current = store.read()
        response = await self.client.put('/api/settings', headers=self.headers,
                                         json=dict(revision=current['revision'], night_start='23:00', night_mode='off'))
        self.assertEqual(response.status, 200)
        result = store.read()
        self.assertEqual(result['saver_seconds'], 120)
        self.assertEqual(result['night_start'], '23:00')
        with self.assertRaises(PreferencesConflict):
            store.save({'saver_enabled': False}, current['revision'])
        response = await self.client.put('/api/settings', headers=self.headers,
                                         json=dict(revision=result['revision'], night_start='99:00'))
        self.assertEqual(response.status, 400)
        self.assertEqual(store.read(), result)

    async def test_station_layout_settings_api(self):
        atomic_json(Path(self.temp.name) / 'display.json', {'saver_seconds': 120})  # old file without station_layout
        await self.login()
        response = await self.client.get('/api/settings', headers=self.headers)
        before = await response.json()
        self.assertEqual(before['station_layout'], 'list')
        for layout in ('list', 'tiles', 'dense'):
            response = await self.client.put('/api/settings', headers=self.headers,
                                             json=dict(revision=before['revision'], station_layout=layout))
            self.assertEqual(response.status, 200, await response.text())
            before = await response.json()
            self.assertEqual(before['station_layout'], layout)
        for value in ('grid', '', 3, None, True, ['list']):
            response = await self.client.put('/api/settings', headers=self.headers,
                                             json=dict(revision=before['revision'], station_layout=value))
            self.assertEqual(response.status, 400, await response.text())
        response = await self.client.get('/api/settings', headers=self.headers)
        self.assertEqual((await response.json())['station_layout'], 'dense')
        response = await self.client.put('/api/settings', headers=self.headers,
                                         json=dict(revision=before['revision'] - 1, station_layout='list'))
        self.assertEqual(response.status, 409)
        store = Preferences(Path(self.temp.name) / DISPLAY_FILE, self.cfg, legacy_path=Path(self.temp.name) / 'display.json')
        store.save({'station_layout': 'tiles'}, before['revision'])
        response = await self.client.get('/api/settings', headers=self.headers)
        refreshed = await response.json()
        self.assertEqual(refreshed['station_layout'], 'tiles')
        response = await self.client.put('/api/settings', headers=self.headers,
                                         json=dict(revision=before['revision'], station_layout='dense'))
        self.assertEqual(response.status, 409)
        response = await self.client.put('/api/settings', headers=self.headers,
                                         json=dict(revision=refreshed['revision'], station_layout='dense'))
        self.assertEqual(response.status, 200, await response.text())
        self.assertEqual((await response.json())['station_layout'], 'dense')

    async def test_request_limits_and_sanitized_status(self):
        await self.login()
        response = await self.client.post('/api/stations', json=[], headers=self.headers)
        self.assertEqual(response.status, 400)
        response = await self.client.post('/api/stations', json={'large': 'x' * 17000}, headers=self.headers)
        self.assertEqual(response.status, 413)
        response = await self.client.post('/api/stations', data='{}', headers=self.headers)
        self.assertEqual(response.status, 415)
        atomic_json(Path(self.temp.name) / 'status.json', dict(source='spotify',state='playing',title='Example',
                    updated_at=time.time(),token='never-return',secret='never-return'))
        with patch('kadius_clock.web.service_states', return_value={'kadius-clock': 'active'}):
            response = await self.client.get('/api/status', headers=self.headers)
        status = await response.json()
        self.assertTrue(status['fresh'])
        self.assertNotIn('token', status)
        self.assertNotIn('secret', status)

    async def test_static_security_headers_and_https_requirement(self):
        response = await self.client.get('/', headers=self.headers)
        self.assertEqual(response.status, 200)
        self.assertIn("frame-ancestors 'none'", response.headers['Content-Security-Policy'])
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        secure_client = TestClient(TestServer(create_app(self.cfg, ['kadius.test'], secure=True, auth_record=AUTH)))
        await secure_client.start_server()
        try:
            response = await secure_client.post('/api/login', json={'password': PASSWORD}, headers=self.headers)
            self.assertEqual(response.status, 403)
        finally:
            await secure_client.close()

    def test_password_hash_and_legacy_preferences(self):
        self.assertNotIn(PASSWORD, json.dumps(AUTH))
        self.assertTrue(verify_password(PASSWORD, AUTH))
        self.assertFalse(verify_password('not-the-password', AUTH))
        path = Path(self.temp.name) / 'display.json'
        atomic_json(path, {'saver_enabled': False, 'saver_seconds': 300})
        store = Preferences(path, self.cfg)
        self.assertEqual(store.read()['revision'], 0)
        result = store.save({'night_end': '08:00'}, 0)
        self.assertFalse(result['saver_enabled'])
        self.assertEqual(result['saver_seconds'], 300)
        self.assertEqual(result['revision'], 1)

    async def test_brightness_settings_validation_and_legacy_defaults(self):
        await self.login()
        store = Preferences(Path(self.temp.name) / DISPLAY_FILE, self.cfg, legacy_path=Path(self.temp.name) / 'display.json')
        atomic_json(store.path, {'saver_enabled': False, 'saver_seconds': 300})
        self.assertEqual(store.read()['night_percent'], self.cfg['backlight']['night_percent'])
        response = await self.client.put('/api/settings', headers=self.headers,
                                        json=dict(revision=0, day_percent=70, night_percent=4))
        self.assertEqual(response.status, 200)
        self.assertEqual(store.read()['day_percent'], 70)
        self.assertFalse(store.read()['saver_enabled'])
        for value in (0, 101, True, '10', 4.5):
            response = await self.client.put('/api/settings', headers=self.headers,
                                            json=dict(revision=1, night_percent=value))
            self.assertEqual(response.status, 400)
        self.assertEqual(store.read()['night_percent'], 4)
        self.assertEqual(store.read()['revision'], 1)

    async def test_saver_api_preserves_old_format_for_ota_rollback(self):
        await self.login()
        legacy = Path(self.temp.name) / 'display.json'
        atomic_json(legacy, dict(revision=7, saver_enabled=True, saver_seconds=60,
                                day_percent=63, night_percent=8))
        original = legacy.read_bytes()
        response = await self.client.get('/api/settings', headers=self.headers)
        before = await response.json()
        self.assertEqual(before['saver_day_percent'], 63)
        self.assertEqual(before['saver_night_percent'], 8)
        response = await self.client.put('/api/settings', headers=self.headers, json=dict(
            revision=7, protection_enabled=True, saver_day_percent=45, saver_night_percent=3, blank_after_minutes=15))
        self.assertEqual(response.status, 200, await response.text())
        saved = await response.json()
        self.assertEqual(saved['revision'], 8)
        self.assertTrue(saved['protection_enabled'])
        self.assertEqual(legacy.read_bytes(), original)
        self.assertTrue((Path(self.temp.name) / DISPLAY_FILE).exists())
        for fields in ({'protection_enabled': 'yes'}, {'blank_after_minutes': 1},
                       {'saver_day_percent': 0}, {'saver_night_percent': True}):
            response = await self.client.put('/api/settings', headers=self.headers, json=dict(revision=8, **fields))
            self.assertEqual(response.status, 400)
        response = await self.client.get('/api/settings', headers=self.headers)
        self.assertEqual(await response.json(), saved)

    async def test_ota_requires_session_origin_and_csrf_before_reading_upload(self):
        headers = dict(self.headers, **{'Content-Type': 'application/octet-stream'})
        response = await self.client.post('/api/ota/install', data=b'package', headers=headers)
        self.assertEqual(response.status, 401)
        await self.login()
        for replacement in ({'Origin': 'http://attacker.test'}, {'X-CSRF-Token': 'wrong'}):
            headers = dict(self.headers, **replacement, **{'Content-Type': 'application/octet-stream'})
            response = await self.client.post('/api/ota/install', data=b'package', headers=headers)
            self.assertEqual(response.status, 403)

    async def test_ota_upload_and_rollback_use_narrow_service_protocol(self):
        await self.login()
        headers = dict(self.headers, **{'Content-Type': 'application/octet-stream'})
        with patch('kadius_clock.web.ota_client.request', return_value={'accepted': True}) as worker:
            response = await self.client.post('/api/ota/install', data=b'signed-package', headers=headers)
            self.assertEqual(response.status, 202, await response.text())
            worker.assert_called_once_with('install', b'signed-package')
        with patch('kadius_clock.web.ota_client.request', return_value={'accepted': True}) as worker:
            response = await self.client.post('/api/ota/rollback', json={'confirm': '1.1.0-old'}, headers=self.headers)
            self.assertEqual(response.status, 202)
            worker.assert_called_once_with('rollback', expected='1.1.0-old')
        response = await self.client.post('/api/ota/rollback', json={}, headers=self.headers)
        self.assertEqual(response.status, 400)

    async def test_github_update_requires_confirmation_and_uses_ota_worker(self):
        path = '/api/ota/install-github'
        tag = 'v1.10.0'
        asset = dict(name='daytone-1.10.0.daytone', state='uploaded',
                     browser_download_url=package_url(tag), size=7, digest=None)
        release = dict(tag_name=tag, draft=False, prerelease=False, assets=[asset])
        candidate = find_update(release, '1.9.9')
        self.assertEqual(candidate['status'], 'available')
        self.assertEqual(find_update(release, '1.10.0')['status'], 'current')
        self.assertEqual(find_update(dict(release, prerelease=True), '1.9.9')['status'], 'no_package')
        self.assertEqual(find_update(dict(release, assets=[]), '1.9.9')['status'], 'no_package')
        self.assertEqual(find_update(dict(release, assets=[dict(asset, size=17 * 1024 * 1024)]),
                                     '1.9.9')['status'], 'no_package')
        atomic_json(Path(self.temp.name) / CACHE_FILE, dict(candidate, installed='1.9.9', checked=time.time()))
        with patch('kadius_clock.web.ota_client.version', return_value='1.9.9'), \
                patch('kadius_clock.web.download_package', return_value=b'package') as download, \
                patch('kadius_clock.web.ota_client.request',
                      side_effect=[{'available': True, 'busy': False}] * 2 + [{'accepted': True}]) as worker:
            response = await self.client.post(path, json={'tag': tag}, headers=self.headers)
            self.assertEqual(response.status, 401)
            await self.login()
            response = await self.client.get('/api/ota', headers=self.headers)
            self.assertEqual((await response.json())['github'], dict(status='available', tag=tag))
            response = await self.client.post(path, json={'tag': tag},
                                              headers=dict(self.headers, **{'X-CSRF-Token': 'wrong'}))
            self.assertEqual(response.status, 403)
            response = await self.client.post(path, json={'tag': 'v1.11.0'}, headers=self.headers)
            self.assertEqual(response.status, 409)
            download.assert_not_awaited()
            response = await self.client.post(path, json={'tag': tag}, headers=self.headers)
            self.assertEqual(response.status, 202, await response.text())
            download.assert_awaited_once()
            self.assertEqual(worker.call_args_list, [call('status'), call('status'), call('install', b'package')])

    async def test_ota_size_limits_empty_upload_and_unavailable_service(self):
        await self.login()
        headers = dict(self.headers, **{'Content-Type': 'application/octet-stream'})
        with patch('kadius_clock.web.ota_client.request', side_effect=OSError('absent')):
            response = await self.client.get('/api/ota', headers=self.headers)
            self.assertFalse((await response.json())['available'])
            response = await self.client.post('/api/ota/install', data=b'package', headers=headers)
            self.assertEqual(response.status, 503)
        response = await self.client.post('/api/ota/install', data=b'', headers=headers)
        self.assertEqual(response.status, 400)
        with patch('kadius_clock.web.ota_client.MAX_PACKAGE', 5):
            response = await self.client.post('/api/ota/install', data=b'123456', headers=headers)
            self.assertEqual(response.status, 413)
            async def chunks():
                yield b'123'
                yield b'456'
            response = await self.client.post('/api/ota/install', data=chunks(), headers=headers)
            self.assertEqual(response.status, 413)
        response = await self.client.post('/api/stations', data=b'package', headers=headers)
        self.assertEqual(response.status, 415)

    async def test_touchscreen_receives_web_settings_and_rejects_stale_save(self):
        import os
        from datetime import datetime
        from kadius_clock.app import UI
        from kadius_clock.player import Player
        os.environ['SDL_VIDEODRIVER'] = 'dummy'
        player = Player(self.cfg, demo=True)
        player.start()
        ui = UI(self.cfg, player, windowed=True)
        self.addCleanup(ui.pg.quit)
        ui.settings_path = Path(self.temp.name) / DISPLAY_FILE
        await self.login()
        response = await self.client.put('/api/settings', headers=self.headers,
            json=dict(revision=0, saver_seconds=120, night_mode='off', night_start='23:00', photo_shuffle=True))
        self.assertEqual(response.status, 200)
        player.refresh_preferences()
        ui.render(datetime(2026, 11, 21, 23))
        self.assertFalse(ui.night)
        self.assertEqual(ui.display_settings['saver_seconds'], 120)
        self.assertTrue(ui.preferences_document['photo_shuffle'])
        self.assertIs(ui.night_override, False)
        response = await self.client.put('/api/settings', headers=self.headers,
            json=dict(revision=1, saver_seconds=300))
        self.assertEqual(response.status, 200)
        self.assertFalse(ui.save_preferences({'saver_seconds': 30}, 1))
        self.assertTrue(ui.settings_error)
        self.assertEqual(Preferences(ui.settings_path, self.cfg).read()['saver_seconds'], 300)
