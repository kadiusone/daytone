import copy
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

from kadius_clock.core import load_config
from kadius_clock.player import Player
from kadius_clock.stations import StationStore, StationError, StationConflict

BASE = Path(__file__).resolve().parents[1]


class StationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cfg = load_config(BASE / 'config/clock.json')
        self.cfg['state_dir'] = self.temp.name
        self.store = StationStore(Path(self.temp.name) / 'stations.json', self.cfg['stations'])

    def test_migration_empty_list_and_stable_ids_survive_reload(self):
        first = self.store.read()
        self.assertEqual(first['revision'], 1)
        self.assertEqual(first, StationStore(self.store.path, []).read())
        for station in first['stations']:
            self.store.delete(station['id'], confirmed=True)
        self.assertEqual(StationStore(self.store.path, self.cfg['stations']).read()['stations'], [])
        player = Player(self.cfg)
        self.assertEqual(player.snapshot()['stations'], [])
        self.assertIsNone(player.snapshot()['station'])
        self.assertIsNone(player.snapshot()['station_id'])

    def test_add_edit_confirmation_and_conflict(self):
        first = self.store.read()
        added = self.store.add('Polskie radio', 'https://example.com/radio', expected_revision=first['revision'])
        identifier = added['stations'][-1]['id']
        edited = self.store.edit(identifier, {'name': 'Żółć i Łódź'}, added['revision'])
        self.assertEqual(edited['stations'][-1]['id'], identifier)
        self.assertEqual(edited['stations'][-1]['name'], 'Żółć i Łódź')
        with self.assertRaises(StationConflict):
            self.store.edit(identifier, {'name': 'Stara zmiana'}, first['revision'])
        with self.assertRaises(StationError):
            self.store.delete(identifier)
        self.assertEqual(self.store.read(), edited)
        self.store.delete(identifier, confirmed=True, expected_revision=edited['revision'])
        self.assertEqual(len(self.store.read()['stations']), len(first['stations']))

    def test_validation_limit_and_failed_write_preserve_file(self):
        self.store.read()
        before = self.store.path.read_bytes()
        for name, url, cover in (('', 'https://example.com/r', ''),
                                 ('Radio', self.cfg['stations'][0]['url'], ''),
                                 ('Radio', 'file:///etc/passwd', ''),
                                 ('Radio', 'https://user:pass@example.com/r', ''),
                                 ('Radio', 'https://example.com/r', 'http://example.com/logo'),
                                 ('Radio\nstop', 'https://example.com/r', '')):
            with self.assertRaises(ValueError):
                self.store.add(name, url, cover)
            self.assertEqual(self.store.path.read_bytes(), before)
        with patch('kadius_clock.stations.atomic_json', side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                self.store.add('Radio', 'https://example.com/r')
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual(os.stat(self.store.path).st_mode & 0o777, 0o600)
        seed = [{'name': str(i), 'url': f'https://example.com/{i}'} for i in range(100)]
        store = StationStore(Path(self.temp.name) / 'full.json', seed)
        store.read()
        with self.assertRaises(StationError):
            store.add('101', 'https://example.com/101')
        self.assertEqual(len(store.read()['stations']), 100)

    def test_parallel_adds_do_not_lose_updates(self):
        self.store.read()
        def add(index):
            StationStore(self.store.path).add(str(index), f'https://example.com/{index}')
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(add, range(8)))
        result = self.store.read()
        self.assertEqual(len(result['stations']), len(self.cfg['stations']) + 8)
        self.assertEqual(result['revision'], 9)

    def test_corrupt_file_preserved_and_player_keeps_last_valid_list(self):
        player = Player(self.cfg)
        before = copy.deepcopy(player.snapshot()['stations'])
        self.store.path.write_text('{broken')
        with self.assertRaises(StationError):
            player.refresh_stations()
        self.assertEqual(player.snapshot()['stations'], before)
        again = Player(self.cfg)
        self.assertTrue(again.snapshot()['stations_error'])
        self.assertEqual(self.store.path.read_text(), '{broken')

    def test_deleting_other_station_preserves_selected_stream_and_queued_id(self):
        player = Player(self.cfg)
        player.mpd = Mock()
        with patch('kadius_clock.player.service'):
            player.execute('station', 2)
        selected = player.snapshot()['station_id']
        player.submit('station', 2)
        queued = player.commands.get_nowait()
        first = player.snapshot()['stations'][0]['id']
        self.store.delete(first, confirmed=True)
        player.mpd.reset_mock()
        player.refresh_stations()
        player.mpd.commands.assert_not_called()
        self.assertEqual(player.snapshot()['station_id'], selected)
        self.assertEqual(player.snapshot()['station'], 1)
        with patch('kadius_clock.player.service'):
            player.execute(*queued)
        self.assertEqual(player.snapshot()['station_id'], selected)
        self.store.delete(selected, confirmed=True)
        player.refresh_stations()
        player.mpd.commands.assert_called_with(('stop',))
        self.assertEqual(player.snapshot()['state'], 'stopped')
        self.assertIsNone(player.snapshot()['station_id'])
        with self.assertRaises(ValueError):
            player.execute(*queued)

    def test_edit_active_url_stops_and_resume_uses_new_url(self):
        player = Player(self.cfg)
        player.mpd = Mock()
        with patch('kadius_clock.player.service'):
            player.execute('station', 0)
        identifier = player.snapshot()['station_id']
        self.store.edit(identifier, {'name': 'Nowa nazwa'})
        player.mpd.reset_mock()
        player.refresh_stations()
        player.mpd.commands.assert_not_called()
        self.assertEqual(player.snapshot()['title'], 'Nowa nazwa')
        self.store.edit(identifier, {'url': 'https://example.com/new'})
        player.refresh_stations()
        player.mpd.commands.assert_called_once_with(('stop',))
        self.assertEqual(player.snapshot()['state'], 'stopped')
        with patch('kadius_clock.player.service'):
            player.execute('toggle')
        player.mpd.station.assert_called_with('https://example.com/new', 50)

    def test_failed_stop_does_not_publish_new_indices(self):
        player = Player(self.cfg)
        player.mpd = Mock()
        with patch('kadius_clock.player.service'):
            player.execute('station', 1)
        before = player.snapshot()
        self.store.delete(before['station_id'], confirmed=True)
        player.mpd.commands.side_effect = RuntimeError('stop failed')
        with self.assertRaises(RuntimeError):
            player.refresh_stations()
        self.assertEqual(player.snapshot()['station_id'], before['station_id'])
        self.assertEqual(player.snapshot()['stations'], before['stations'])
        player.mpd.commands.side_effect = None
        player.refresh_stations()
        self.assertIsNone(player.snapshot()['station_id'])
        self.assertEqual(player.snapshot()['state'], 'stopped')

    def test_ui_empty_radio_keeps_spotify_available(self):
        os.environ['SDL_VIDEODRIVER'] = 'dummy'
        os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
        from kadius_clock.app import UI
        cfg = copy.deepcopy(self.cfg)
        cfg['stations'] = []
        player = Player(cfg, demo=True)
        player.start()
        player.update(source='radio', state='stopped', title='Brak stacji radiowych', artist='')
        ui = UI(cfg, player, windowed=True)
        self.addCleanup(ui.pg.quit)
        ui.render(datetime(2026, 11, 21, 12))
        actions = [action for _, action, _ in ui.buttons]
        self.assertNotIn('toggle', actions)
        self.assertNotIn('previous', actions)
        self.assertNotIn('next', actions)
        self.assertIn('spotify', actions)
        ui.station_list = True
        ui.render(datetime(2026, 11, 21, 12))
        self.assertEqual(ui.page, 0)

    def test_cli_crud_and_failed_confirmation(self):
        import subprocess
        import sys
        config = Path(self.temp.name) / 'clock.json'
        config.write_text(json.dumps(self.cfg))
        prefix = [sys.executable, '-m', 'kadius_clock.stations', '--config', str(config)]
        result = subprocess.run(prefix + ['add', '--name', 'Test CLI', '--url', 'https://example.com/cli'],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads(result.stdout)['stations'][-1]
        bad = subprocess.run(prefix + ['delete', record['id'], '--confirm', 'wrong'], capture_output=True)
        self.assertEqual(bad.returncode, 1)
        self.assertEqual(self.store.read()['stations'][-1]['id'], record['id'])
        good = subprocess.run(prefix + ['delete', record['id'], '--confirm', record['id']], capture_output=True)
        self.assertEqual(good.returncode, 0, good.stderr)

    def test_background_worker_refreshes_before_processing_station_id(self):
        player = Player(self.cfg)
        added = self.store.add('Nowa', 'https://example.com/new')
        identifier = added['stations'][-1]['id']
        # A future web panel may enqueue a stable id before the UI has refreshed.
        player.commands.put(('station', identifier))
        player.mpd = Mock()
        player.poll = Mock(side_effect=player.stopping.set)
        with patch('kadius_clock.player.service'):
            player.run()
        self.assertEqual(player.snapshot()['station_id'], identifier)
        player.mpd.station.assert_called_once_with('https://example.com/new', 50)
