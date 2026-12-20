import json
import multiprocessing
import os
import runpy
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from kadius_clock import ota
from kadius_clock.ota import Handler, Server, Updater, save_json
from kadius_clock.ota_client import request

ROOT = Path(__file__).resolve().parents[1]


def local_action(root, path, action, result, entered=None, finish=None, fail=False):
    helper = runpy.run_path(str(ROOT / 'deploy/daytone-local-recovery.py'))
    env = helper['main'].__globals__

    def mutate():
        if entered is None or finish is None:
            raise RuntimeError('local operation reached service/network code unexpectedly')
        entered.set()
        if not finish.wait(10) or fail:
            raise RuntimeError('action failed')

    env.update(OTA_SOCKET=Path(path), LOCK=Path(root) / 'operation.lock', restart=mutate, reconnect=mutate)
    if fail == 'timeout':
        # A client reports timeout while the owner can still be working. Even
        # seeing a connected device would not prove this request has ended.
        env.update(nm=lambda *_: '100 (connected)',
                   reconnect=lambda: env['wifi_change']('connection', 'up', 'ifname', 'wlan0', wait=24))
    try:
        if fail == 'timeout':
            with patch.object(subprocess, 'run', side_effect=subprocess.CalledProcessError(3, 'nmcli')):
                helper['main']([action])
        else:
            helper['main']([action])
    except (OSError, RuntimeError) as exc:
        result.send(str(exc))
    else:
        result.send('ok')
    finally:
        result.close()


@unittest.skipUnless(os.name == 'posix' and hasattr(socket, 'SO_PEERCRED'), 'Linux OTA socket')
class OperationGuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = str(self.root / 'control.sock')
        self.updater = Updater(self.root)
        save_json(self.updater.journal, dict(current='current', previous='previous', pending=None))
        self.updater.status()
        self.server = Server(self.path, Handler)
        setattr(self.server, 'updater', self.updater)
        setattr(self.server, 'allowed_uid', os.getuid())
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close_server)
        self.ctx = multiprocessing.get_context('spawn')

    def close_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)

    def req(self, operation, data=b'', **opts):
        return request(operation, data, socket_path=self.path, **opts)

    def wait_idle(self, want=True):
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            if self.req('status')['busy'] is not want:
                return
            time.sleep(.02)
        self.fail('unexpected mutex state')

    def launch(self, action, *args):
        read, write = self.ctx.Pipe(duplex=False)
        process = self.ctx.Process(target=local_action, args=(self.root, self.path, action, write, *args))
        process.start()
        write.close()
        self.addCleanup(read.close)
        self.addCleanup(self.cleanup_process, process)
        return process, read

    @staticmethod
    def cleanup_process(process):
        if process.is_alive():
            process.terminate()
        process.join(5)
        process.close()

    def outcome(self, process, read):
        self.assertTrue(read.poll(6), 'local helper did not report')
        result = read.recv()
        process.join(5)
        self.assertEqual(process.exitcode, 0)
        return result

    def test_partial_payload_and_accepted_install_exclude_both_actions_until_failure(self):
        entered, finish = threading.Event(), threading.Event()
        stage = self.updater.stage

        def held_stage(data):
            entered.set()
            if not finish.wait(10):
                raise TimeoutError('test did not release updater')
            return stage(data)

        self.updater.stage = held_stage
        self.addCleanup(finish.set)
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(8)
            client.connect(self.path)
            client.sendall(b'{"operation":"install","size":3,"expected":null}\na')
            self.wait_idle(False)
            for action in ('restart', 'reconnect'):
                with self.subTest(stage='payload', action=action):
                    self.assertIn('busy', self.outcome(*self.launch(action)))
            client.sendall(b'bc')
            with client.makefile('rb') as reply:
                self.assertTrue(json.loads(reply.readline())['accepted'])
            self.assertTrue(entered.wait(5))
            for action in ('restart', 'reconnect'):
                with self.subTest(stage='accepted', action=action):
                    self.assertIn('busy', self.outcome(*self.launch(action)))
        finish.set()
        self.wait_idle()
        self.assertEqual(self.req('status')['phase'], 'error')

    def test_each_local_action_excludes_install_and_rollback_until_it_finishes(self):
        for action, fail in [('restart', False), ('reconnect', True)]:
            with self.subTest(action=action):
                entered, finish = self.ctx.Event(), self.ctx.Event()
                running = self.launch(action, entered, finish, fail)
                try:
                    self.assertTrue(entered.wait(5))
                    self.assertTrue(self.req('status')['busy'])
                    # The server must reject before reading a payload. Send
                    # only its header so the refusal is observable even if the
                    # server closes before a real client sends the body.
                    with socket.socket(socket.AF_UNIX) as client:
                        client.settimeout(8)
                        client.connect(self.path)
                        client.sendall(b'{"operation":"install","size":3,"expected":null}\n')
                        with client.makefile('rb') as reply:
                            refused = json.loads(reply.readline())
                    self.assertRegex(refused['error'], 'w toku')
                    self.assertNotIn('accepted', refused)
                    with self.assertRaisesRegex(ValueError, 'w toku'):
                        self.req('rollback', expected='previous')
                    self.assertEqual(self.updater.state()['current'], 'current')
                finally:
                    finish.set()
                self.assertEqual(self.outcome(*running), 'action failed' if fail else 'ok')
                self.wait_idle()
        self.assertTrue(self.req('install', b'bad')['accepted'])
        self.wait_idle()

    def test_cli_rollback_and_boot_recover_do_not_run_during_local_action(self):
        entered, finish = self.ctx.Event(), self.ctx.Event()
        running = self.launch('restart', entered, finish)
        try:
            self.assertTrue(entered.wait(5))
            for operation in ('install', 'rollback', 'recover'):
                args = ['ota.py', operation]
                if operation == 'install':
                    args += ['--package', '/package-must-not-be-opened.daytone']
                with self.subTest(operation=operation), patch.object(sys, 'argv', args), \
                        patch.object(ota, 'Updater', return_value=self.updater), \
                        patch.object(ota.platform, 'machine', return_value='armv7l'), \
                        patch.object(ota.struct, 'calcsize', return_value=4), \
                        patch.object(ota.os, 'geteuid', return_value=0), \
                        patch.object(ota.os, 'umask'), patch('sys.stderr') as err, \
                        self.assertRaises(SystemExit) as exit_code:
                    ota.main()
                self.assertEqual(exit_code.exception.code, 2)
                self.assertTrue(any('w toku' in str(call) for call in err.write.call_args_list))
                self.assertEqual(self.updater.state()['current'], 'current')
        finally:
            finish.set()
        self.assertEqual(self.outcome(*running), 'ok')

    def test_owner_timeout_stays_fail_closed_after_helper_exits_until_reboot(self):
        result = self.outcome(*self.launch('reconnect', None, None, 'timeout'))
        status = self.req('status')
        self.assertTrue(status['busy'])
        self.assertTrue(status['operation_uncertain'])
        self.assertFalse(status['can_rollback'])
        self.assertIn('until reboot', result)
        for operation, data in [('install', b'bad'), ('rollback', b'')]:
            with self.assertRaisesRegex(ValueError, 'restart systemu'):
                self.req(operation, data, expected='previous')
        for action in ('restart', 'reconnect'):
            self.assertIn('reboot', self.outcome(*self.launch(action)))
        self.assertEqual(self.updater.state()['current'], 'current')

        # Simulate the recorded boot ID differing from the host's current boot ID.
        marker = self.root / 'operation.uncertain'
        marker.unlink()
        marker.symlink_to('00000000-0000-0000-0000-000000000000')
        self.assertFalse(self.req('status')['busy'])
        self.assertTrue(self.req('install', b'bad')['accepted'])
        self.wait_idle()

    def test_old_or_missing_updater_and_pending_recovery_refuse_actions(self):
        status = self.updater.status
        for phase in ('old', 'pending', 'missing'):
            with self.subTest(phase=phase):
                if phase == 'old':
                    self.updater.status = lambda: dict(available=True, busy=False, phase='idle')
                elif phase == 'pending':
                    self.updater.status = status
                    save_json(self.updater.journal, dict(current='current', previous=None, pending={'previous': 'current'}))
                else:
                    Path(self.path).unlink()
                for action in ('restart', 'reconnect'):
                    self.assertIn('OTA', self.outcome(*self.launch(action)))
