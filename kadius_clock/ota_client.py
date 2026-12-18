"""Small client for the separately installed, privileged OTA service."""
import json
import os
import socket
from pathlib import Path

APP_VERSION = '1.8.14'
MAX_PACKAGE = 16 * 1024 * 1024
SOCKET = '/run/daytone-ota/control.sock'


def release_id():
    return str(Path(__file__).resolve().parent.parent)


def version(default=APP_VERSION):
    path = Path(release_id()) / 'manifest.json'
    try:
        return json.loads(path.read_text())['version']
    except (OSError, ValueError, KeyError, TypeError):
        return default


def request(operation, package=b'', socket_path=SOCKET, expected=None, *, timeout=30):
    if operation not in ('status', 'install', 'rollback') or len(package) > MAX_PACKAGE:
        raise ValueError('Nieprawidłowe żądanie aktualizacji')
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(timeout)
        connection.connect(socket_path)
        header = json.dumps(dict(operation=operation, size=len(package), expected=expected)).encode() + b'\n'
        connection.sendall(header)
        if package:
            connection.sendall(package)
        reply = connection.makefile('rb').readline(8193)
        if len(reply) > 8192 or not reply.endswith(b'\n'):
            raise OSError('Nieprawidłowa odpowiedź aktualizatora')
        result = json.loads(reply)
        if 'error' in result:
            raise ValueError(result['error'])
        return result


def mark_frame(state_dir):
    """Called only after presenting a real frame, never by demo or the web server."""
    from .core import atomic_json
    import time
    atomic_json(Path(state_dir) / 'ota-ready.json',
                dict(pid=os.getpid(), release=release_id(), updated_at=time.time()))
