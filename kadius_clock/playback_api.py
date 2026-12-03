"""Private handoff from the LAN panel to the running player."""
import hashlib
import hmac
import json
import re
import secrets
import socket
import socketserver
from pathlib import Path
from uuid import uuid4

from .core import atomic_json, read_json

API_PREFIX = "/api/playback/v1"
TOKEN_FILE = "playback-access.json"
SOCKET_FILE = "playback.sock"


def configure_token(state_dir, enable):
    path = Path(state_dir) / TOKEN_FILE
    record = read_json(path, {})
    device_id = record.get("device_id") if isinstance(record, dict) else None
    token = secrets.token_urlsafe(32) if enable else None
    atomic_json(path, {"device_id": device_id or uuid4().hex,
                       "digest": hashlib.sha256(token.encode()).hexdigest() if token else None})
    return token


def authorized_device(state_dir, header):
    record = read_json(Path(state_dir) / TOKEN_FILE, {})
    digest = record.get("digest") if isinstance(record, dict) else None
    device = record.get("device_id") if isinstance(record, dict) else None
    scheme, _, token = header.partition(" ")
    if (scheme.lower() == "bearer" and re.fullmatch(r"[A-Za-z0-9_-]{43}", token)
            and isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest)
            and isinstance(device, str) and re.fullmatch(r"[0-9a-f]{32}", device)
            and hmac.compare_digest(digest, hashlib.sha256(token.encode()).hexdigest())):
        return device
    return None


def valid_command(data):
    action = data.get("action")
    value = data.get("value")
    if action == "station":
        return set(data) == {"action", "value"} and isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{32}", value))
    if action == "volume":
        return set(data) == {"action", "value"} and type(value) is int and 0 <= value <= 100
    return action in ("play", "pause", "stop") and set(data) == {"action"}


def player_request(state_dir, data):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(2)
        connection.connect(str(Path(state_dir) / SOCKET_FILE))
        connection.sendall(json.dumps(data).encode() + b"\n")
        with connection.makefile("rb") as stream:
            return json.loads(stream.readline(128 * 1024))


def serve_player(player):
    path = Path(player.cfg["state_dir"]) / SOCKET_FILE

    class Handler(socketserver.StreamRequestHandler):
        timeout = 0.5

        def handle(self):
            try:
                line = self.rfile.readline(512)
                if not line.endswith(b"\n"):
                    return
                data = json.loads(line)
                if data == {"action": "status"}:
                    result = player.integration_status()
                elif isinstance(data, dict) and valid_command(data):
                    result = {"result": player.integration_command(data["action"], data.get("value"))}
                else:
                    return
                self.wfile.write(json.dumps(result, ensure_ascii=False).encode() + b"\n")
            except (OSError, ValueError):
                return

    # The state directory is private to the service account. Only remove a socket
    # left behind by a stopped process.
    if path.is_socket():
        try:
            player_request(path.parent, {"action": "status"})
        except ConnectionRefusedError:
            path.unlink()
        else:
            raise OSError("Playback socket already in use")
    with socketserver.UnixStreamServer(str(path), Handler) as server:
        try:
            path.chmod(0o600)
            server.timeout = 0.2
            while not player.stopping.is_set():
                server.handle_request()
        finally:
            path.unlink(missing_ok=True)
