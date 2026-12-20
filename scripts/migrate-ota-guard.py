#!/usr/bin/python3 -I
"""Replace only the installed root OTA worker, in an exclusive maintenance window."""
import argparse
import fcntl
import hashlib
import json
import os
import socket
import stat
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALLED = Path('/usr/local/lib/daytone-ota/ota.py')
JOURNAL = Path('/opt/daytone/state.json')
CONTROL = Path('/run/daytone-ota/control.sock')
HELPER = Path('/usr/local/lib/daytone-local/recovery')
UNIT = 'daytone-ota.service'
ACTIONS = ('daytone-local-restart.service', 'daytone-wifi-reconnect.service')
PROTOCOL = 2
OLD_SHA = 'e6131c266d8fc807661f869d819ca1636de09c68c20b9c8b398331e005c7351d'
safe_uid = 0


def systemctl(*args):
    return subprocess.check_output(['/usr/bin/systemctl', *args], text=True, timeout=60).strip()


def status():
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(2)
        conn.connect(str(CONTROL))
        conn.sendall(b'{"operation":"status","size":0,"expected":null}\n')
        with conn.makefile('rb') as reply:
            return json.loads(reply.readline(8192))


def verified_file(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != safe_uid or info.st_mode & 0o022:
        raise RuntimeError(f'Unsafe installed file: {path}')
    return path.read_bytes()


def replace_file(path, data, mode):
    fd, unused = tempfile.mkstemp(prefix='.ota-migrate-', dir=path.parent)
    temporary = Path(unused)
    try:
        with os.fdopen(fd, 'wb') as output:
            os.fchmod(output.fileno(), mode)
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


def wait_for_worker(protocol, current):
    deadline = time.monotonic() + 10
    while True:
        try:
            live = status()
            if (live.get('available') is True and live.get('current') == current
                    and live.get('operation_lock') == protocol and live.get('busy') is False):
                return
        except (OSError, ValueError):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError('Could not validate restarted OTA worker; inspect its journal.')
        time.sleep(.25)


def migrate(direction):
    backup = INSTALLED.with_name('ota.py.v1.8.14')
    installed = verified_file(INSTALLED)
    updated = (ROOT / 'kadius_clock/ota.py').read_bytes()
    compile(updated, str(INSTALLED), 'exec')
    is_old = hashlib.sha256(installed).hexdigest() == OLD_SHA
    if not is_old and installed != updated:
        raise RuntimeError('Installed updater checksum is not supported; no files changed.')
    if direction == 'apply' and (HELPER.exists() or HELPER.is_symlink()):
        if verified_file(HELPER) != (ROOT / 'deploy/daytone-local-recovery.py').read_bytes():
            raise RuntimeError('Replace the old private helper first; see LOCAL-RECOVERY.md.')
    old = None
    if backup.exists() or backup.is_symlink():
        old = verified_file(backup)
        if hashlib.sha256(old).hexdigest() != OLD_SHA:
            raise RuntimeError('Backup checksum is not the stock updater checksum.')
    journal = json.loads(verified_file(JOURNAL))
    if journal.get('pending') is not None:
        raise RuntimeError('OTA journal has a pending transition; do not stop the updater.')
    for unit in ACTIONS:
        if systemctl('show', '-p', 'ActiveState', '--value', unit) not in ('inactive', 'failed'):
            raise RuntimeError(f'Local action not idle: {unit}')
    if any(unit in systemctl('list-jobs', '--no-legend', '--no-pager').split() for unit in (*ACTIONS, UNIT)):
        raise RuntimeError('A relevant systemd job is still queued.')
    # The operator has excluded new OTA requests/CLI and touchscreen actions before this check.
    live = status()
    if (live.get('available') is not True or live.get('busy') is not False
            or live.get('phase') in ('verifying', 'starting', 'switching')
            or live.get('operation_lock') != (None if is_old else PROTOCOL)
            or live.get('current') != journal.get('current')):
        raise RuntimeError('OTA is busy or its live worker does not match the journal/binary.')
    if direction == 'undo' and is_old or direction == 'apply' and not is_old:
        if not is_old and old is None:
            raise RuntimeError('Updated worker is already running, but no legacy backup is present (fresh setup?).')
        print('OTA worker already in the requested state.')
        return
    if direction == 'apply':
        if old is None:
            replace_file(backup, installed, 0o600)
        replacement, protocol = updated, PROTOCOL
    else:
        if old is None:
            raise RuntimeError('Stock OTA worker backup is missing.')
        replacement, protocol = old, None
    systemctl('stop', UNIT)
    try:
        replace_file(INSTALLED, replacement, 0o644)
        systemctl('start', UNIT)
        wait_for_worker(protocol, journal['current'])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        systemctl('stop', UNIT)
        replace_file(INSTALLED, installed, 0o644)
        systemctl('start', UNIT)
        wait_for_worker(None if is_old else PROTOCOL, journal['current'])
        raise
    print(f'OTA worker migration {direction} complete; stock backup: {backup}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('direction', choices=('apply', 'undo'))
    parser.add_argument('--maintenance-window', required=True, action='store_true',
                        help='confirm that all OTA and touchscreen action callers are quiesced')
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error('Run as root from a trusted root-owned staging directory.')
    try:
        directory = INSTALLED.parent.lstat()
        if not stat.S_ISDIR(directory.st_mode) or directory.st_uid != 0 or directory.st_mode & 0o022:
            raise RuntimeError('Unsafe updater directory.')
        fd = os.open(INSTALLED.with_name('migration.lock'), os.O_CREAT | os.O_RDONLY | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'rb') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            migrate(args.direction)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f'Migration failed: {exc}\n')


if __name__ == '__main__':
    main()
