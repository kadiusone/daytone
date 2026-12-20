import hashlib
import os
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class MigrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.old = b'# original stock updater\n'
        self.installed = self.base / 'ota.py'
        self.installed.write_bytes(self.old)
        self.journal = self.base / 'state.json'
        self.journal.write_bytes(b'{"current":"saved-release","pending":null}')
        self.key = self.base / 'public.pem'
        self.key.write_bytes(b'preserved public key')
        self.current = self.base / 'current'
        self.current.symlink_to('saved-release')
        self.helper = self.base / 'recovery'
        self.events = []
        self.busy = False
        self.fail_start = False

    def systemctl(self, *args):
        self.events.append(args)
        if args[0] == 'show':
            return 'inactive'
        if args[0] == 'list-jobs':
            return ''
        if args[0] == 'start' and self.fail_start:
            self.fail_start = False
            raise RuntimeError('start failed')
        return ''

    def status(self):
        return dict(available=True, busy=self.busy, phase='idle', current='saved-release',
                    **({'operation_lock': 2} if self.installed.read_bytes() != self.old else {}))

    def migrate(self, direction):
        module = runpy.run_path(str(ROOT / 'scripts/migrate-ota-guard.py'))
        run = module['migrate']
        with patch.dict(run.__globals__, INSTALLED=self.installed, JOURNAL=self.journal,
                        HELPER=self.helper, OLD_SHA=hashlib.sha256(self.old).hexdigest(),
                        status=self.status, systemctl=self.systemctl, ROOT=ROOT, safe_uid=os.getuid()):
            run(direction)

    def test_apply_repeat_and_reverse_preserve_keys_settings_and_release(self):
        settings = self.base / 'settings'
        settings.write_bytes(b'keep settings')
        lock = self.base / 'operation.lock'
        lock.touch()
        inode = lock.stat().st_ino
        upgraded = (ROOT / 'kadius_clock/ota.py').read_bytes()
        for action, expected in [('apply', upgraded), ('apply', upgraded), ('undo', self.old), ('undo', self.old)]:
            with self.subTest(action=action):
                self.migrate(action)
                self.assertEqual(self.installed.read_bytes(), expected)
                self.assertEqual(self.key.read_bytes(), b'preserved public key')
                self.assertEqual(settings.read_bytes(), b'keep settings')
                self.assertEqual(os.readlink(self.current), 'saved-release')
                self.assertEqual(lock.stat().st_ino, inode)
        self.assertEqual(self.events.count(('stop', 'daytone-ota.service')), 2)
        self.assertEqual(self.events.count(('start', 'daytone-ota.service')), 2)

    def test_busy_or_pending_or_old_private_helper_never_stops_daemon(self):
        self.busy = True
        with self.assertRaisesRegex(RuntimeError, 'busy'):
            self.migrate('apply')
        self.busy = False
        self.journal.write_text('{"pending":{"previous":"old"}}')
        with self.assertRaisesRegex(RuntimeError, 'pending'):
            self.migrate('apply')
        self.helper.write_text('old helper')
        with self.assertRaisesRegex(RuntimeError, 'helper'):
            self.migrate('apply')
        self.assertFalse(any(args[0] == 'stop' for args in self.events))
        self.assertEqual(self.installed.read_bytes(), self.old)

    def test_failed_upgrade_restores_previous_binary_and_restarts_daemon(self):
        self.fail_start = True
        with self.assertRaisesRegex(RuntimeError, 'start failed'):
            self.migrate('apply')
        self.assertEqual(self.installed.read_bytes(), self.old)
        self.assertEqual(self.events.count(('stop', 'daytone-ota.service')), 2)
        self.assertEqual(self.events.count(('start', 'daytone-ota.service')), 2)

    def test_unknown_binary_refuses_without_stopping_or_creating_backup(self):
        self.installed.write_bytes(b'customized')
        with self.assertRaisesRegex(RuntimeError, 'checksum'):
            self.migrate('apply')
        self.assertFalse(any(args[0] == 'stop' for args in self.events))
        self.assertFalse(self.installed.with_name('ota.py.v1.8.14').exists())
