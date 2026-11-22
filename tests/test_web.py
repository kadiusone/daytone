import copy
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer
from kadius_clock.core import atomic_json, load_config
from kadius_clock.preferences import Preferences, PreferencesConflict
from kadius_clock.web import create_app, password_record, verify_password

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

    async def login(self):
        response = await self.client.post('/api/login', json={'password': PASSWORD}, headers=self.headers)
        self.assertEqual(response.status, 200, await response.text())
        cookie = response.cookies['kadius-dev']
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Strict')
        self.headers.update(Cookie='kadius-dev=' + cookie.value, **{'X-CSRF-Token': (await response.json())['csrf']})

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
        response = await self.client.post('/api/login', json={'password': PASSWORD}, headers=self.headers)
        self.assertEqual(response.status, 429)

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
        store = Preferences(Path(self.temp.name) / 'display.json', self.cfg)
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
        ui.settings_path = Path(self.temp.name) / 'display.json'
        await self.login()
        response = await self.client.put('/api/settings', headers=self.headers,
            json=dict(revision=0, saver_seconds=120, night_mode='off', night_start='23:00'))
        self.assertEqual(response.status, 200)
        player.refresh_preferences()
        ui.render(datetime(2026, 11, 21, 23))
        self.assertFalse(ui.night)
        self.assertEqual(ui.display_settings['saver_seconds'], 120)
        self.assertIs(ui.night_override, False)
        response = await self.client.put('/api/settings', headers=self.headers,
            json=dict(revision=1, saver_seconds=300))
        self.assertEqual(response.status, 200)
        self.assertFalse(ui.save_preferences({'saver_seconds': 30}, 1))
        self.assertTrue(ui.settings_error)
        self.assertEqual(Preferences(ui.settings_path, self.cfg).read()['saver_seconds'], 300)
