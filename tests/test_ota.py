import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tarfile
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kadius_clock.ota import (MAX_PACKAGE, REQUIRED, RUNTIME, TARGET, Handler, Server, UpdateError,
                              Updater, bootstrap, bounded_json, healthy_services, save_json, verify_package)
from kadius_clock.ota_client import mark_frame, release_id, request

OPENSSL = '/opt/homebrew/opt/openssl@3/bin/openssl' if Path('/opt/homebrew/opt/openssl@3/bin/openssl').exists() else 'openssl'


class OtaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = tempfile.TemporaryDirectory()
        cls.key = Path(cls.keys.name) / 'signing.pem'
        cls.public = Path(cls.keys.name) / 'public.pem'
        subprocess.run([OPENSSL, 'genpkey', '-algorithm', 'ED25519', '-out', str(cls.key)], check=True)
        os.chmod(cls.key, 0o600)
        subprocess.run([OPENSSL, 'pkey', '-in', str(cls.key), '-pubout', '-out', str(cls.public)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.keys.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / 'ota'
        self.root.mkdir()
        (self.root / 'releases').mkdir()
        self.old = self.root / 'releases' / '1.1.0-old'
        self.old.mkdir()
        (self.old / 'unchanged').write_text('old code')
        self.root.joinpath('current').symlink_to(self.old)
        self.restart_calls = []
        self.updater = Updater(self.root, self.public, restart=lambda: self.restart_calls.append(True),
                               healthy=lambda *_: True, openssl=OPENSSL, timeout=1)
        save_json(self.updater.journal, dict(current=self.old.name, previous=None, pending=None))

    def package(self, *, overrides=None, contents=None, extra=(), signature_key=None):
        contents = contents or {name: b'# release content\n' for name in REQUIRED}
        manifest = dict(protocol=1, version='1.2.0', target=TARGET, runtime=RUNTIME, python='>=3.9',
                        files={name: hashlib.sha256(value).hexdigest() for name, value in contents.items()})
        manifest.update(overrides or {})
        raw = json.dumps(manifest, sort_keys=True).encode()
        source, signature = Path(self.temp.name) / 'manifest', Path(self.temp.name) / 'signature'
        source.write_bytes(raw)
        subprocess.run([OPENSSL, 'pkeyutl', '-sign', '-rawin', '-inkey', str(signature_key or self.key),
                        '-in', str(source), '-out', str(signature)], check=True)
        output = io.BytesIO()
        with tarfile.open(fileobj=output, mode='w') as archive:
            for name, data in [('manifest.json', raw), ('manifest.sig', signature.read_bytes()), *contents.items()]:
                member = tarfile.TarInfo(name)
                member.size = len(data)
                archive.addfile(member, io.BytesIO(data))
            for member, data in extra:
                archive.addfile(member, io.BytesIO(data))
        return output.getvalue()

    def test_signed_release_verifies_and_tampered_payload_is_rejected(self):
        package = self.package()
        identifier, manifest, files, *_ = verify_package(package, self.public, OPENSSL)
        self.assertTrue(identifier.startswith('1.2.0-'))
        self.assertEqual(set(files), REQUIRED)
        corrupted = package.replace(b'# release content\n', b'# corrupt content\n', 1)
        with self.assertRaises(UpdateError):
            verify_package(corrupted, self.public, OPENSSL)

    def test_wrong_signature_missing_manifest_and_oversize(self):
        other = Path(self.temp.name) / 'other.pem'
        subprocess.run([OPENSSL, 'genpkey', '-algorithm', 'ED25519', '-out', str(other)], check=True)
        for package in (self.package(signature_key=other), b'not a tar', b'', b'x' * (MAX_PACKAGE + 1)):
            with self.subTest(size=len(package)), self.assertRaises(UpdateError):
                verify_package(package, self.public, OPENSSL)

    def test_signed_incompatible_manifests_rejected(self):
        for override in ({'target': 'arm64'}, {'protocol': 2}, {'runtime': 'apt-install'},
                         {'python': '>=3.14'}, {'version': '../../outside'}, {'files': {}},
                         {'script': 'run-me'}, {'version': True}):
            with self.subTest(override=override), self.assertRaises(UpdateError):
                verify_package(self.package(overrides=override), self.public, OPENSSL)

    def test_paths_links_devices_and_duplicate_entries_rejected(self):
        for name, kind in [('../escape', tarfile.REGTYPE), ('/etc/shadow', tarfile.REGTYPE),
                           ('kadius_clock/app.py', tarfile.SYMTYPE),
                           ('kadius_clock/app.py', tarfile.LNKTYPE),
                           ('kadius_clock/app.py', tarfile.CHRTYPE),
                           ('kadius_clock/app.py', tarfile.REGTYPE),
                           ('kadius_clock/../app.py', tarfile.REGTYPE)]:
            member = tarfile.TarInfo(name)
            member.type, member.linkname = kind, '/etc/shadow'
            with self.subTest(name=name, kind=kind), self.assertRaises(UpdateError):
                verify_package(self.package(extra=[(member, b'')]), self.public, OPENSSL)
        self.assertFalse((Path(self.temp.name) / 'escape').exists())

    def test_install_checks_ready_then_commits_and_preserves_previous(self):
        def healthy(release, started):
            self.assertEqual(self.root.joinpath('current').resolve(), release)
            self.assertEqual(self.updater.state()['pending']['previous'], self.old.name)
            return True
        self.updater.healthy = healthy
        self.updater.timeout = 10
        with patch('kadius_clock.ota.time.sleep'):
            self.updater.run('install', self.package())
        state = self.updater.state()
        self.assertEqual(state['phase'], 'success')
        self.assertEqual(state['previous'], self.old.name)
        self.assertIsNone(state['pending'])
        self.assertEqual((self.old / 'unchanged').read_text(), 'old code')
        self.assertEqual(len(self.restart_calls), 1)
        self.assertTrue(self.updater.status()['can_rollback'])

    def test_failed_readiness_restores_known_good_release(self):
        self.updater.timeout = 0
        self.updater.run('install', self.package())
        self.assertEqual(self.root.joinpath('current').resolve(), self.old)
        self.assertEqual(self.updater.state()['phase'], 'rolled_back')
        self.assertIsNone(self.updater.state()['pending'])
        self.assertEqual(len(self.restart_calls), 2)

    def test_retry_reuses_only_verified_unmodified_release(self):
        package = self.package()
        identifier = self.updater.stage(package)
        self.assertEqual(self.updater.stage(package), identifier)
        (self.updater.release(identifier) / 'kadius_clock/app.py').write_text('changed')
        with self.assertRaises(UpdateError):
            self.updater.stage(package)

    def test_restart_error_rolls_back_and_boot_can_retry_failed_restore(self):
        self.updater.restart = lambda: (_ for _ in ()).throw(OSError('service failed'))
        self.updater.run('install', self.package())
        self.assertIsNotNone(self.updater.state()['pending'])
        self.assertEqual(self.root.joinpath('current').resolve(), self.old)
        self.updater.recover()
        self.assertIsNone(self.updater.state()['pending'])
        self.assertEqual(self.updater.state()['phase'], 'rolled_back')

    def test_power_loss_before_and_after_symlink_change_recovers_on_boot(self):
        target = self.updater.stage(self.package())
        for switched in (False, True):
            save_json(self.updater.journal, dict(current=self.old.name, previous=None,
                      pending=dict(previous=self.old.name, target=target)))
            if switched:
                self.updater.point_to(target)
            self.updater.recover()
            self.assertEqual(self.root.joinpath('current').resolve(), self.old)
            self.assertEqual(self.updater.state()['current'], self.old.name)
            self.assertIsNone(self.updater.state()['pending'])

    def test_manual_rollback_and_return_to_ota_release(self):
        self.updater.timeout = 10
        with patch('kadius_clock.ota.time.sleep'):
            self.updater.run('install', self.package())
            new = self.updater.state()['current']
            self.updater.run('rollback')
            self.assertEqual(self.updater.state()['current'], self.old.name)
            self.assertEqual(self.updater.state()['previous'], new)
            self.updater.run('rollback')
        self.assertEqual(self.updater.state()['current'], new)

    def test_disk_guard_and_failed_package_do_not_switch_code(self):
        with patch('kadius_clock.ota.shutil.disk_usage', return_value=SimpleNamespace(free=0)):
            self.updater.run('install', self.package())
        self.assertEqual(self.updater.state()['phase'], 'error')
        self.assertEqual(self.root.joinpath('current').resolve(), self.old)
        self.assertEqual(self.restart_calls, [])
        self.updater.run('install', b'invalid')
        self.assertEqual(self.root.joinpath('current').resolve(), self.old)

    def test_bootstrap_keeps_original_and_data_outside_releases(self):
        root = Path(self.temp.name) / 'bootstrap'
        legacy = Path(self.temp.name) / 'legacy' / 'kadius_clock'
        legacy.mkdir(parents=True)
        (legacy / 'app.py').write_text('original')
        private_data = Path(self.temp.name) / 'settings.json'
        private_data.write_text('untouched')
        updater = Updater(root, self.public)
        bootstrap(updater, legacy)
        self.assertTrue(legacy.is_symlink())
        self.assertEqual((legacy / 'app.py').read_text(), 'original')
        self.assertEqual(private_data.read_text(), 'untouched')
        self.assertEqual(len(list(legacy.parent.glob('kadius_clock.pre-ota-*'))), 1)
        with self.assertRaises(UpdateError):
            bootstrap(updater, legacy)

    def test_ready_marker_identifies_actual_process_and_release(self):
        mark_frame(self.temp.name)
        ready = json.loads((Path(self.temp.name) / 'ota-ready.json').read_text())
        self.assertEqual(ready['pid'], os.getpid())
        self.assertEqual(ready['release'], release_id())

    def test_health_json_rejects_symlinks_and_large_files(self):
        path = Path(self.temp.name) / 'health'
        path.symlink_to(self.updater.journal)
        with self.assertRaises(OSError):
            bounded_json(path)
        path.unlink()
        path.write_bytes(b'x' * 4097)
        with self.assertRaises(ValueError):
            bounded_json(path)

    def test_readiness_rejects_stale_wrong_process_and_wrong_release_markers(self):
        now = time.time()
        good = dict(pid=123, release=str(self.old), updated_at=now)
        for replacement in ({'pid': 999}, {'release': '/old-code'}, {'updated_at': now - 100}):
            with self.subTest(replacement=replacement), \
                    patch('kadius_clock.ota.subprocess.run', return_value=SimpleNamespace(stdout='123')), \
                    patch('kadius_clock.ota.bounded_json', return_value=dict(good, **replacement)):
                self.assertFalse(healthy_services(self.old, now - 1))

    def test_ready_ui_alone_is_not_enough_without_new_web_release(self):
        from unittest.mock import MagicMock
        now = time.time()
        ready = dict(pid=123, release=str(self.old), updated_at=now)
        opener = MagicMock()
        response = opener.open.return_value.__enter__.return_value
        response.status = 200
        response.headers = {'X-Daytone-Release': '/old-code'}
        with patch('kadius_clock.ota.subprocess.run', return_value=SimpleNamespace(stdout='123')), \
                patch('kadius_clock.ota.bounded_json', return_value=ready), \
                patch('kadius_clock.ota.Path.read_text', return_value='KADIUS_WEB_BIND=192.168.1.64'), \
                patch('kadius_clock.ota.ssl.create_default_context'), \
                patch('kadius_clock.ota.urllib.request.build_opener', return_value=opener):
            self.assertFalse(healthy_services(self.old, now - 1))
            response.headers = {'X-Daytone-Release': str(self.old)}
            self.assertTrue(healthy_services(self.old, now - 1))

    def test_real_http_and_legacy_https_health_probes(self):
        import http.server
        import ssl
        now = time.time()
        release = str(self.old)
        class WebHealth(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header('X-Daytone-Release', release)
                self.end_headers()
            def log_message(self, *_):
                pass
        cert, key = Path(self.temp.name) / 'tls.crt', Path(self.temp.name) / 'tls.key'
        subprocess.run([OPENSSL, 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                        '-keyout', str(key), '-out', str(cert), '-subj', '/CN=localhost',
                        '-addext', 'subjectAltName=IP:127.0.0.1'], check=True, capture_output=True)
        trusted = ssl.create_default_context(cafile=str(cert))
        for secure in (False, True):
            with self.subTest(secure=secure), http.server.HTTPServer(('127.0.0.1', 0), WebHealth) as server:
                if secure:
                    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                    context.load_cert_chain(str(cert), str(key))
                    server.socket = context.wrap_socket(server.socket, server_side=True)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    env = 'KADIUS_WEB_BIND=127.0.0.1\nKADIUS_WEB_PORT=' + str(server.server_port)
                    with patch('kadius_clock.ota.subprocess.run', return_value=SimpleNamespace(stdout='123')), \
                            patch('kadius_clock.ota.bounded_json', return_value=dict(pid=123, release=release, updated_at=now)), \
                            patch('kadius_clock.ota.Path.read_text', return_value=env), \
                            patch('kadius_clock.ota.ssl.create_default_context', return_value=trusted):
                        self.assertTrue(healthy_services(self.old, now - 1))
                finally:
                    server.shutdown()
                    thread.join(timeout=5)

    def test_builder_round_trip(self):
        import runpy
        build = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/build-release.py'))['build']
        destination = Path(self.temp.name) / 'release.daytone'
        build('1.2.0', self.key, self.public, destination, OPENSSL)
        package = destination.read_bytes()
        identifier, _, files, *_ = verify_package(package, self.public, OPENSSL)
        self.assertTrue(REQUIRED <= files.keys())
        self.assertNotIn('signing.pem', ''.join(files))
        self.assertIn(b'daytone-local-restart.service', files['kadius_clock/app.py'])
        self.assertIn(b'daytone-wifi-reconnect.service', files['kadius_clock/app.py'])
        self.assertIn(b'weather-first-failure', files['kadius_clock/player.py'])
        self.assertTrue(all(name.startswith('kadius_clock/') for name in files))
        self.updater.timeout = 4
        self.updater.run('install', package)
        self.assertEqual(self.updater.state()['current'], identifier)
        self.assertEqual(self.updater.state()['previous'], self.old.name)
        self.assertEqual((self.root / 'current/kadius_clock/app.py').read_bytes(), files['kadius_clock/app.py'])

    def test_socket_protocol_busy_guard_partial_upload_and_peer_denial(self):
        path = str(Path(self.temp.name) / 'control.sock')
        self.updater.timeout = 10
        with Server(path, Handler) as server, patch('kadius_clock.ota.peer_uid', return_value=123):
            server.updater, server.allowed_uid = self.updater, 123
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                self.assertTrue(request('status', socket_path=path)['available'])
                with socket.socket(socket.AF_UNIX) as connection:
                    connection.connect(path)
                    connection.sendall(b'{"operation":"install","size":10,"expected":null}\n123')
                    connection.shutdown(socket.SHUT_WR)
                    self.assertIn(b'error', connection.recv(8192))
                self.assertFalse(self.updater.status()['busy'])
                with patch('kadius_clock.ota.peer_uid', return_value=999):
                    # A denied peer is rejected before reading any request bytes.
                    with socket.socket(socket.AF_UNIX) as connection:
                        connection.connect(path)
                        denied = json.loads(connection.makefile('rb').readline())
                        self.assertIn('użytkownik', denied['error'])
                self.assertTrue(request('install', self.package(), socket_path=path)['accepted'])
                with self.assertRaisesRegex(ValueError, 'w toku'):
                    request('rollback', socket_path=path, expected=self.old.name)
                deadline = time.monotonic() + 10
                while self.updater.status()['busy'] and time.monotonic() < deadline:
                    time.sleep(.05)
                self.assertEqual(request('status', socket_path=path)['phase'], 'success')
                with self.assertRaisesRegex(ValueError, 'zmieniła'):
                    request('rollback', socket_path=path, expected='stale-version')
            finally:
                server.shutdown()
                thread.join(timeout=5)


if __name__ == '__main__':
    unittest.main()
