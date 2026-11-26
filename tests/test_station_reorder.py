import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from aiohttp.test_utils import TestClient, TestServer

from kadius_clock.core import atomic_json, load_config
from kadius_clock.player import Player
from kadius_clock.stations import StationConflict, StationError, StationStore
from kadius_clock.web import create_app, password_record

BASE = Path(__file__).resolve().parents[1]
SEED = [dict(name=f'Radio {i}', url=f'https://example.com/{i}', cover='') for i in range(3)]
PASSWORD = 'station-order-test-password'
AUTH = password_record(PASSWORD)


class StationReorderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cfg = load_config(BASE / 'config/clock.json')
        self.cfg.update(state_dir=self.temp.name, stations=SEED)
        self.store = StationStore(Path(self.temp.name) / 'stations.json', SEED)
        self.before = self.store.read()
        self.ids = [s['id'] for s in self.before['stations']]

    def test_full_permutation_persists_records_and_previous_document(self):
        result = self.store.reorder(self.ids[::-1], 1)
        self.assertEqual(result['revision'], 2)
        self.assertEqual(result['stations'], self.before['stations'][::-1])
        self.assertEqual(StationStore(self.store.path).read(), result)
        previous = StationStore(str(self.store.path) + '.previous').read()
        self.assertEqual(previous, self.before)
        empty = StationStore(Path(self.temp.name) / 'empty.json')
        self.assertEqual(empty.reorder([], 1)['stations'], [])

    def test_invalid_permutations_and_required_revision_preserve_file(self):
        raw = self.store.path.read_bytes()
        for invalid in (None, {}, tuple(self.ids), 'abc', [], self.ids[:-1],
                        self.ids + [self.ids[0]], [self.ids[0]] * 3,
                        ['f' * 32, *self.ids[1:]], [None, *self.ids[1:]],
                        [[], *self.ids[1:]], [1, *self.ids[1:]]):
            with self.subTest(ids=invalid), self.assertRaises(StationError):
                self.store.reorder(invalid, 1)
            self.assertEqual(self.store.path.read_bytes(), raw)
        for revision in (None, False, '1', 0, -1, 1.0):
            with self.subTest(revision=revision), self.assertRaises(StationError):
                self.store.reorder(self.ids, revision)
            self.assertEqual(self.store.path.read_bytes(), raw)

    def test_conflict_after_other_edit_preserves_latest_document(self):
        latest = self.store.add('New', 'https://example.com/new', expected_revision=1)
        raw = self.store.path.read_bytes()
        with self.assertRaises(StationConflict):
            self.store.reorder(self.ids[::-1], 1)
        self.assertEqual(self.store.path.read_bytes(), raw)
        self.assertEqual(self.store.read(), latest)

    def test_failed_atomic_write_keeps_current_document(self):
        raw = self.store.path.read_bytes()
        def fail_current(path, data):
            if Path(path) == self.store.path:
                raise OSError('disk full')
            return atomic_json(path, data)
        with patch('kadius_clock.stations.atomic_json', side_effect=fail_current):
            with self.assertRaises(OSError):
                self.store.reorder(self.ids[::-1], 1)
        self.assertEqual(self.store.path.read_bytes(), raw)
        self.assertEqual(self.store.read(), self.before)

    def test_player_keeps_active_id_without_audio_and_uses_new_neighbors(self):
        player = Player(self.cfg)
        player.mpd = Mock()
        with patch('kadius_clock.player.service'):
            player.execute('station', self.ids[1])
        player.mpd.reset_mock()
        # Move the active station from the middle to the first slot.
        self.store.reorder([self.ids[1], self.ids[0], self.ids[2]], 1)
        with patch('kadius_clock.player.service') as service:
            player.refresh_stations()
            player.mpd.assert_not_called()
            self.assertEqual(player.mpd.mock_calls, [])
            service.assert_not_called()
        self.assertEqual(player.snapshot()['station_id'], self.ids[1])
        self.assertEqual(player.snapshot()['station'], 0)
        self.assertEqual(player.snapshot()['state'], 'playing')
        with patch('kadius_clock.player.service'):
            player.execute('next')
            self.assertEqual(player.snapshot()['station_id'], self.ids[0])
            player.execute('previous')
            self.assertEqual(player.snapshot()['station_id'], self.ids[1])
            player.execute('previous')
            self.assertEqual(player.snapshot()['station_id'], self.ids[2])


class StationReorderApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.cfg = load_config(BASE / 'config/clock.json')
        self.cfg.update(state_dir=self.temp.name, stations=SEED)
        self.store = StationStore(Path(self.temp.name) / 'stations.json', SEED)
        self.before = self.store.read()
        self.ids = [s['id'] for s in self.before['stations']]
        self.client = TestClient(TestServer(create_app(self.cfg, ['kadius.test'], secure=False, auth_record=AUTH)))
        await self.client.start_server()
        self.headers = {'Host': 'kadius.test', 'Origin': 'http://kadius.test'}

    async def asyncTearDown(self):
        await self.client.close()
        self.temp.cleanup()

    async def login(self):
        response = await self.client.post('/api/login', json={'password': PASSWORD}, headers=self.headers)
        self.assertEqual(response.status, 200)
        self.headers.update(Cookie='daytone-session=' + response.cookies['daytone-session'].value,
                            **{'X-CSRF-Token': (await response.json())['csrf']})

    async def test_auth_csrf_origin_and_valid_order(self):
        body = {'revision': 1, 'ids': self.ids[::-1]}
        response = await self.client.put('/api/stations/order', json=body, headers=self.headers)
        self.assertEqual(response.status, 401)
        await self.login()
        for replacement in ({'X-CSRF-Token': 'wrong'}, {'Origin': 'http://attacker.test'}):
            response = await self.client.put('/api/stations/order', json=body,
                                             headers=dict(self.headers, **replacement))
            self.assertEqual(response.status, 403)
            self.assertEqual(self.store.read(), self.before)
        response = await self.client.put('/api/stations/order', json=body, headers=self.headers)
        self.assertEqual(response.status, 200, await response.text())
        result = await response.json()
        self.assertEqual(result['revision'], 2)
        self.assertEqual(result['stations'], self.before['stations'][::-1])
        self.assertEqual(self.store.read(), result)
        response = await self.client.put('/api/stations/order', json=body, headers=self.headers)
        self.assertEqual(response.status, 409)
        self.assertEqual(self.store.read(), result)

    async def test_bad_requests_and_write_failure_preserve_document(self):
        await self.login()
        for body in ({'ids': self.ids}, {'revision': None, 'ids': self.ids},
                     {'revision': True, 'ids': self.ids}, {'revision': 1, 'ids': self.ids[:-1]},
                     {'revision': 1, 'ids': self.ids, 'extra': 1},
                     {'revision': 1, 'ids': [self.ids[0]] * 3}):
            response = await self.client.put('/api/stations/order', json=body, headers=self.headers)
            self.assertEqual(response.status, 400, await response.text())
            self.assertEqual(self.store.read(), self.before)
        with patch('kadius_clock.stations.atomic_json', side_effect=OSError('disk full')):
            response = await self.client.put('/api/stations/order',
                json={'revision': 1, 'ids': self.ids[::-1]}, headers=self.headers)
            self.assertEqual(response.status, 503)
        self.assertEqual(self.store.read(), self.before)
