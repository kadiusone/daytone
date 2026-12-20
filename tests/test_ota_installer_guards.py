"""Exercise installer rollback gates without changing the host."""
import hashlib
import json
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
STOCK = 'e6131c266d8fc807661f869d819ca1636de09c68c20b9c8b398331e005c7351d'


def function(script, name):
    text = (SCRIPTS / script).read_text()
    start = text.index(name + '() {')
    return text[start:text.index('\n}', start) + 2]


class InstallerGuardTests(unittest.TestCase):
    def test_fresh_install_unknown_job_leaves_marker_and_never_touches_services(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            marker = path / 'operation.uncertain'
            # The real marker is deliberately a dangling symlink to the boot ID.
            marker.symlink_to('boot-id')
            rollback = function('install-ota.sh', 'rollback').replace('/opt/daytone', temp)
            code = 'BACKUP=fixture\nsystemctl() { echo systemctl-called; exit 42; }\n'
            code += rollback + '\nrollback'
            run = subprocess.run(['bash', '-c', code], text=True, capture_output=True)
            self.assertEqual(run.returncode, 1)
            self.assertNotIn('systemctl-called', run.stdout)
            self.assertEqual(marker.readlink(), Path('boot-id'))
            self.assertIn('Zachowano stan', run.stderr)

            marker.unlink()
            run = subprocess.run(['bash', '-c', code], text=True, capture_output=True)
            self.assertEqual(run.returncode, 42)
            self.assertIn('systemctl-called', run.stdout)

    def test_app_rollback_cannot_restore_legacy_restart_policy_with_worker_v2(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            worker = path / 'ota.py'
            control = path / 'control.sock'
            worker.write_bytes(b'old worker')
            (path / 'state.json').touch()
            code = function('install-local-recovery.sh', 'legacy_policy_can_restore')
            code = code.replace('/usr/local/lib/daytone-ota/ota.py', str(worker))
            code = code.replace('/opt/daytone/state.json', str(path / 'state.json'))
            code = code.replace('/run/daytone-ota/control.sock', str(control))
            code = code.replace('/usr/bin/python3', sys.executable)
            code = code.replace(STOCK, hashlib.sha256(worker.read_bytes()).hexdigest())
            code += '\nlegacy_policy_can_restore'

            # File checksum alone is insufficient during an updater transition.
            for live, ok in [({'available': True, 'busy': False, 'operation_lock': 2}, False),
                             ({'available': True, 'busy': False}, True)]:
                with self.subTest(live=live), socket.socket(socket.AF_UNIX) as server:
                    server.bind(str(control))
                    server.listen()
                    server.settimeout(4)

                    def reply():
                        with server.accept()[0] as client:
                            with client.makefile('rb') as request:
                                request.readline(1025)
                            client.sendall(json.dumps(live).encode() + b'\n')

                    thread = threading.Thread(target=reply, daemon=True)
                    thread.start()
                    run = subprocess.run(['bash', '-c', code], capture_output=True, timeout=5)
                    thread.join(5)
                    self.assertFalse(thread.is_alive())
                    self.assertEqual(run.returncode == 0, ok)
                    control.unlink()
            worker.write_bytes(b'worker v2')
            run = subprocess.run(['bash', '-c', code], capture_output=True, timeout=5)
            self.assertNotEqual(run.returncode, 0)
