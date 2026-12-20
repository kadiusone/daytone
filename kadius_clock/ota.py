"""Root OTA worker. Installed outside releases; stdlib plus system OpenSSL only.

No imports from the mutable application, uploaded commands or uploaded paths.
The wire protocol accepts bytes, never a user-selected filesystem path.
"""
import argparse
import fcntl
import hashlib
import io
import json
import os
import platform
import re
import shutil
import socket
import socketserver
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
import ssl
from pathlib import Path

MAX_PACKAGE = 16 * 1024 * 1024
MAX_FILES = 128
MAX_FILE = 2 * 1024 * 1024
TARGET = 'pi3-armhf-v1'
RUNTIME = 'daytone-runtime-v1'
VERSION = re.compile(r'[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}(?:-[a-z0-9.-]{1,32})?\Z')
FILE = re.compile(r'kadius_clock/(?:[a-z_][a-z_0-9]*\.py|web_assets/[a-z][a-z0-9_.-]*\.(?:html|css|js))\Z')
REQUIRED = {'kadius_clock/__init__.py', 'kadius_clock/app.py', 'kadius_clock/web.py',
            'kadius_clock/ota_client.py', 'kadius_clock/web_assets/index.html',
            'kadius_clock/web_assets/app.js', 'kadius_clock/web_assets/app.css'}


class UpdateError(ValueError):
    pass


def sync_directory(path):
    fd = os.open(str(path), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save_json(path, document):
    temporary = path.with_suffix('.new')
    with temporary.open('w') as output:
        os.chmod(temporary, 0o600)
        json.dump(document, output, ensure_ascii=False)
        output.flush()
        os.fsync(output.fileno())
    os.replace(temporary, path)
    sync_directory(path.parent)


def verify_package(data, public_key, openssl='openssl'):
    """Read regular files manually; tarfile.extract* is deliberately never used."""
    if not 0 < len(data) <= MAX_PACKAGE:
        raise UpdateError('Paczka jest pusta lub przekracza 16 MiB.')
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode='r:') as archive:
            members = {}
            total = 0
            for member in archive:
                limit = 64 * 1024 if member.name == 'manifest.json' else MAX_FILE
                if (len(members) >= MAX_FILES + 2 or member.name in members
                        or not member.isfile() or member.issparse()
                        or not 0 <= member.size <= limit
                        or (member.name not in ('manifest.json', 'manifest.sig')
                            and not FILE.fullmatch(member.name))):
                    raise UpdateError('Paczka zawiera niedozwolone pliki lub ścieżki.')
                total += member.size
                if total > MAX_PACKAGE:
                    raise UpdateError('Paczka przekracza dopuszczalny rozmiar.')
                members[member.name] = archive.extractfile(member).read()
        raw, signature = members.pop('manifest.json'), members.pop('manifest.sig')
        if len(signature) != 64:
            raise UpdateError('Nieprawidłowy podpis paczki.')
        with tempfile.TemporaryDirectory(prefix='daytone-verify-') as directory:
            manifest_path, signature_path = Path(directory) / 'manifest', Path(directory) / 'signature'
            manifest_path.write_bytes(raw)
            signature_path.write_bytes(signature)
            verified = subprocess.run([openssl, 'pkeyutl', '-verify', '-pubin', '-rawin',
                                       '-inkey', str(public_key), '-in', str(manifest_path),
                                       '-sigfile', str(signature_path)], capture_output=True, timeout=10)
        if verified.returncode:
            raise UpdateError('Podpis nie pasuje do zaufanego klucza urządzenia.')
        manifest = json.loads(raw)
        if (not isinstance(manifest, dict)
                or set(manifest) != {'protocol', 'version', 'target', 'runtime', 'python', 'files'}
                or type(manifest['protocol']) is not int or manifest['protocol'] != 1
                or not isinstance(manifest['version'], str) or not VERSION.fullmatch(manifest['version'])
                or manifest['target'] != TARGET or manifest['runtime'] != RUNTIME
                or manifest['python'] != '>=3.9' or sys.version_info < (3, 9)
                or not isinstance(manifest['files'], dict)
                or set(manifest['files']) != set(members) or not REQUIRED <= set(members)):
            raise UpdateError('Paczka nie jest zgodna z tym urządzeniem lub protokołem.')
        for name, content in members.items():
            if hashlib.sha256(content).hexdigest() != manifest['files'][name]:
                raise UpdateError('Suma kontrolna pliku nie pasuje do manifestu.')
        identifier = manifest['version'] + '-' + hashlib.sha256(raw).hexdigest()[:16]
        return identifier, manifest, members, raw, signature
    except UpdateError:
        raise
    except (OSError, KeyError, ValueError, TypeError, tarfile.TarError, subprocess.TimeoutExpired) as exc:
        raise UpdateError('Nie można zweryfikować paczki aktualizacji.') from exc


class Updater:
    def __init__(self, root=Path('/opt/daytone'), public_key=Path('/etc/kadius/ota-public.pem'),
                 restart=None, healthy=None, openssl='openssl', timeout=60):
        self.root, self.key = Path(root).resolve(), Path(public_key)
        self.releases = self.root / 'releases'
        self.journal = self.root / 'state.json'
        self.openssl, self.timeout = openssl, timeout
        self.restart = restart or self.restart_services
        self.healthy = healthy or healthy_services
        self.lock_path = self.root / 'operation.lock'
        self.uncertain_path = self.root / 'operation.uncertain'

    def operation_uncertain(self):
        try:
            previous_boot = self.uncertain_path.readlink()
        except FileNotFoundError:
            return False
        return str(previous_boot) == Path('/proc/sys/kernel/random/boot_id').read_text().strip()

    def claim(self, *, inspect=False):
        lock = os.fdopen(os.open(self.lock_path, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), 'rb')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if not inspect and self.operation_uncertain():
                raise UpdateError('Nie potwierdzono zakończenia operacji. Wymagany restart systemu.')
        except (OSError, UpdateError) as exc:
            lock.close()
            if isinstance(exc, BlockingIOError):
                raise UpdateError('Inna operacja serwisowa jest już w toku.') from exc
            raise
        return lock

    def state(self):
        return json.loads(self.journal.read_text())

    def release(self, identifier):
        # Journal identifiers are root-controlled, still refuse escaping the release root.
        if not isinstance(identifier, str) or not re.fullmatch(r'[a-zA-Z0-9.-]{1,100}', identifier):
            raise UpdateError('Nieprawidłowa wersja w dzienniku.')
        result = self.releases / identifier
        if result.is_symlink() or not result.is_dir():
            raise UpdateError('Brak zachowanego wydania.')
        return result

    def point_to(self, identifier):
        release = self.release(identifier)
        temporary = self.root / 'current.new'
        temporary.unlink(missing_ok=True)
        temporary.symlink_to(release, target_is_directory=True)
        os.replace(temporary, self.root / 'current')
        sync_directory(self.root)

    def status(self):
        uncertain = False
        try:
            with self.claim(inspect=True):
                busy = uncertain = self.operation_uncertain()
        except UpdateError:
            busy = True
        state = self.state()
        return dict(available=True, current=state['current'], previous=state.get('previous'),
                    phase=state.get('phase', 'idle'),
                    message=('Nie potwierdzono zakończenia operacji. Wymagany restart systemu.'
                             if uncertain else state.get('message', '')),
                    busy=busy, can_rollback=bool(state.get('previous')) and not busy,
                    operation_lock=2, needs_recovery=bool(state.get('pending')), operation_uncertain=uncertain)

    def restart_services(self):
        units = ['kadius-clock.service', 'kadius-web.service']
        subprocess.run(['systemctl', 'reset-failed', *units], check=True, capture_output=True, timeout=45)
        # A systemd job can survive the subprocess or worker; arm before dispatch.
        self.uncertain_path.unlink(missing_ok=True)
        self.uncertain_path.symlink_to(Path('/proc/sys/kernel/random/boot_id').read_text().strip())
        try:
            subprocess.run(['systemctl', 'restart', *units], check=True, capture_output=True, timeout=45)
        except (OSError, subprocess.SubprocessError) as exc:
            print('daytone-ota: systemd restart not confirmed; OTA and local actions blocked until reboot',
                  file=sys.stderr, flush=True)
            raise UpdateError('Nie potwierdzono restartu usług. Wymagany restart systemu.') from exc
        self.uncertain_path.unlink()

    def recover(self):
        """Called before either application service starts on every boot."""
        state = self.state()
        if state.get('pending'):
            previous = state['pending']['previous']
            self.point_to(previous)
            state.update(current=previous, previous=state.get('previous'), pending=None,
                         phase='rolled_back', message='Przywrócono poprzednią wersję po przerwaniu aktualizacji.')
            save_json(self.journal, state)

    def stage(self, data):
        identifier, manifest, files, raw, signature = verify_package(data, self.key, self.openssl)
        if shutil.disk_usage(self.root).free < len(data) * 3 + 32 * 1024 * 1024:
            raise UpdateError('Za mało wolnego miejsca na bezpieczną aktualizację.')
        # A retry may reuse a fully verified, root-owned release left by a failed start.
        destination = self.releases / identifier
        if destination.exists():
            expected = dict(files, **{'manifest.json': raw, 'manifest.sig': signature})
            paths = list(destination.rglob('*'))
            if (destination.is_symlink() or any(p.is_symlink() for p in paths)
                    or {p.relative_to(destination).as_posix() for p in paths if p.is_file()} != set(expected)
                    or any((destination / name).read_bytes() != content for name, content in expected.items())):
                raise UpdateError('Zapisane wydanie jest niespójne. Wymagana kontrola administratora.')
            return identifier
        with tempfile.TemporaryDirectory(prefix='.stage-', dir=self.releases) as directory:
            stage = Path(directory) / 'release'
            stage.mkdir(mode=0o755)
            for name, content in files.items():
                path = stage / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('xb') as output:
                    os.chmod(path, 0o644)
                    output.write(content)
                    output.flush()
                    os.fsync(output.fileno())
            for name, content in (('manifest.json', raw), ('manifest.sig', signature)):
                with (stage / name).open('wb') as output:
                    output.write(content)
                    output.flush()
                    os.fsync(output.fileno())
            for parent in sorted((p for p in stage.rglob('*') if p.is_dir()), reverse=True):
                sync_directory(parent)
            sync_directory(stage)
            os.rename(stage, destination)
            sync_directory(self.releases)
        return identifier

    def transition(self, target, restoring=False):
        state = self.state()
        old = state['current']
        if target == old:
            raise UpdateError('To wydanie jest już uruchomione.')
        self.release(target)
        state.update(pending=dict(previous=old, target=target), phase='starting',
                     message='Uruchamianie wersji i sprawdzanie ekranu.')
        save_json(self.journal, state)  # Durable intent BEFORE switching code.
        try:
            self.point_to(target)
            started_at = time.time()
            self.restart()
            if restoring and target.startswith('baseline-'):
                # The pre-OTA application cannot publish the new readiness protocol.
                # This is the preserved installation, not an untested uploaded release.
                state.update(current=target, previous=old, pending=None, phase='success',
                             message='Przywrócono instalację sprzed OTA. Panel aktualizacji może być niedostępny.')
                save_json(self.journal, state)
                return
            deadline, stable = time.monotonic() + self.timeout, 0
            while time.monotonic() < deadline:
                if self.healthy(self.release(target), started_at):
                    stable += 1
                    if stable >= 3:
                        state.update(current=target, previous=old, pending=None,
                                     phase='success', message='Aktualizacja zakończona. Ekran i panel odpowiadają.')
                        save_json(self.journal, state)
                        return
                else:
                    stable = 0
                time.sleep(1)
            raise UpdateError('Nowa wersja nie potwierdziła gotowości ekranu i panelu.')
        except Exception:
            if self.operation_uncertain():
                raise  # Leave the pending transition for boot recovery.
            self.point_to(old)
            # Keep pending until the restore succeeds. Boot recovery can retry it.
            self.restart()
            state.update(current=old, pending=None, phase='rolled_back',
                         message='Nowa wersja nie wystartowała. Przywrócono poprzednią.')
            save_json(self.journal, state)

    def run(self, operation, data=b''):
        try:
            state = self.state()
            if state.get('pending'):
                raise UpdateError('Wymagane odzyskanie poprzedniej wersji przed kolejną operacją.')
            if operation == 'install':
                state.update(phase='verifying', message='Sprawdzanie paczki i podpisu.')
                save_json(self.journal, state)
                target = self.stage(data)
            elif operation == 'rollback' and state.get('previous'):
                target = state['previous']
            else:
                raise UpdateError('Brak poprzedniej wersji do przywrócenia.')
            self.transition(target, restoring=operation == 'rollback')
        except Exception as exc:
            state = self.state()
            state.update(phase='error', message=str(exc) if isinstance(exc, UpdateError)
                         else 'Aktualizacja zatrzymana. Sprawdź usługę aktualizatora.')
            save_json(self.journal, state)


def bounded_json(path):
    descriptor = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, 'rb') as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ValueError('Not a regular file')
        data = source.read(4097)
        if len(data) > 4096:
            raise ValueError('Too large')
        return json.loads(data)


def healthy_services(release, started_at):
    try:
        pids = []
        for unit in ('kadius-clock', 'kadius-web'):
            result = subprocess.run(['systemctl', 'show', unit, '-p', 'MainPID', '--value'],
                                    capture_output=True, text=True, check=True, timeout=3)
            pids.append(int(result.stdout.strip()))
        ready = bounded_json(Path('/var/lib/kadius/ota-ready.json'))
        if (pids[0] <= 0 or pids[1] <= 0 or ready.get('pid') != pids[0]
                or ready.get('release') != str(release)
                or not started_at <= ready.get('updated_at', 0) <= time.time()
                or time.time() - ready['updated_at'] > 5):
            return False
        # New releases use HTTP; old releases can still use their original HTTPS.
        env = dict(line.split('=', 1) for line in Path('/etc/kadius/web.env').read_text().splitlines()
                   if line.startswith(('KADIUS_WEB_BIND=', 'KADIUS_WEB_PORT=')))
        port = int(env.get('KADIUS_WEB_PORT', '8443'))
        if not 1 <= port <= 65535:
            return False
        for scheme in ('http', 'https'):
            try:
                handlers = [urllib.request.ProxyHandler({})]
                if scheme == 'https':
                    context = ssl.create_default_context(cafile='/var/lib/kadius/web/tls.crt')
                    handlers.append(urllib.request.HTTPSHandler(context=context))
                opener = urllib.request.build_opener(*handlers)
                with opener.open(scheme + '://' + env['KADIUS_WEB_BIND'] + ':' + str(port) + '/', timeout=3) as response:
                    if response.status == 200 and response.headers.get('X-Daytone-Release') == str(release):
                        return True
            except (OSError, ValueError):
                continue
        return False
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return False


def peer_uid(connection):
    return struct.unpack('3i', connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(30)
        updater = self.server.updater
        lock = None
        try:
            uid = peer_uid(self.connection)
            if uid not in (0, self.server.allowed_uid):
                raise UpdateError('Niedozwolony użytkownik.')
            line = self.rfile.readline(1025)
            if len(line) > 1024 or not line.endswith(b'\n'):
                raise UpdateError('Nieprawidłowe żądanie.')
            command = json.loads(line)
            operation, size = command['operation'], command['size']
            if (set(command) != {'operation', 'size', 'expected'} or type(size) is not int
                    or not 0 <= size <= MAX_PACKAGE or operation not in ('status', 'install', 'rollback')
                    or (operation != 'install' and size != 0) or (operation == 'install' and size == 0)):
                raise UpdateError('Nieprawidłowe żądanie.')
            if operation == 'status':
                result = updater.status()
            else:
                lock = updater.claim()
                if operation == 'rollback' and command['expected'] != updater.state().get('previous'):
                    raise UpdateError('Poprzednia wersja zmieniła się. Odczytaj stan ponownie.')
                data = self.rfile.read(size)
                if len(data) != size:
                    raise UpdateError('Przesyłanie paczki zostało przerwane.')
                result = dict(accepted=True)
                # Send the acknowledgement before restarting the HTTP service.
                self.wfile.write(json.dumps(result).encode() + b'\n')
                self.wfile.flush()
                def work(lease):
                    with lease:
                        time.sleep(2)
                        updater.run(operation, data)
                threading.Thread(target=work, args=(lock,), daemon=False).start()
                lock = None  # Worker now owns the open file description.
                return
        except (OSError, ValueError, KeyError, TypeError) as exc:
            result = dict(error=str(exc) if isinstance(exc, UpdateError) else 'Nieprawidłowe żądanie aktualizacji.')
        finally:
            if lock is not None:
                lock.close()
        self.wfile.write(json.dumps(result).encode() + b'\n')


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    block_on_close = False


def bootstrap(updater, legacy):
    """One-time migration; the original directory is retained next to the symlink."""
    if updater.journal.exists() or legacy.is_symlink():
        raise UpdateError('OTA jest już zainstalowane; nie zmieniono istniejących wydań.')
    if not legacy.is_dir():
        raise UpdateError('Brak dotychczasowej instalacji zegara.')
    updater.releases.mkdir(parents=True, exist_ok=True, mode=0o755)
    identifier = 'baseline-' + time.strftime('%Y%m%d%H%M%S', time.gmtime())
    destination = updater.releases / identifier
    destination.mkdir()
    shutil.copytree(legacy, destination / 'kadius_clock', ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    updater.point_to(identifier)
    save_json(updater.journal, dict(current=identifier, previous=None, pending=None,
                                  phase='idle', message='Aktualizator gotowy.'))
    backup = legacy.with_name('kadius_clock.pre-ota-' + identifier)
    os.rename(legacy, backup)
    try:
        legacy.symlink_to(updater.root / 'current' / 'kadius_clock', target_is_directory=True)
        sync_directory(legacy.parent)
    except BaseException:
        os.rename(backup, legacy)
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('operation', choices=('serve', 'recover', 'bootstrap', 'install', 'rollback'))
    parser.add_argument('--package', type=Path)
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error('Wymagane uprawnienia administratora.')
    if platform.machine() != 'armv7l' or struct.calcsize('P') != 4:
        parser.error('Ten format wydania wymaga Raspberry Pi z 32-bitowym systemem ARM.')
    os.umask(0o022)
    updater = Updater()
    if args.operation == 'install' and args.package is None:
        parser.error('Podaj --package.')
    # Serialize the daemon, boot recovery and administrator CLI, across processes.
    updater.root.mkdir(parents=True, exist_ok=True, mode=0o755)
    guard = os.fdopen(os.open(str(updater.root / 'worker.lock'),
                             os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), 'w')
    try:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        parser.error('Aktualizator już działa. Użyj panelu lub najpierw zatrzymaj daytone-ota.')
    if args.operation != 'serve':
        try:
            with updater.claim():
                if args.operation == 'bootstrap':
                    bootstrap(updater, Path('/opt/kadius/kadius_clock'))
                elif args.operation == 'recover':
                    updater.recover()
                else:
                    if args.package and args.package.stat().st_size > MAX_PACKAGE:
                        parser.error('Paczka przekracza 16 MiB.')
                    updater.run(args.operation, args.package.read_bytes() if args.package else b'')
                    if updater.state().get('phase') != 'success':
                        raise SystemExit(updater.state().get('message', 'Aktualizacja nieudana.'))
        except UpdateError as exc:
            parser.error(str(exc))
    else:
        import pwd
        if updater.state().get('pending') and not updater.operation_uncertain():
            # A worker crash can restart this service without rebooting the Pi.
            with updater.claim():
                updater.recover()
                updater.restart()
        account = pwd.getpwnam('kadius')
        path = Path('/run/daytone-ota/control.sock')
        path.unlink(missing_ok=True)
        with Server(str(path), Handler) as server:
            server.updater, server.allowed_uid = updater, account.pw_uid
            os.chown(path, 0, account.pw_gid)
            os.chmod(path, 0o660)
            server.serve_forever()


if __name__ == '__main__':
    main()
