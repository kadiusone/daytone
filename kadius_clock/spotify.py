"""Optional Spotify Web API controls with PKCE; Connect audio stays in Raspotify."""
import argparse
import base64
import hashlib
import secrets
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlparse

from .core import atomic_json, read_json
from .net import fetch_json

ACCOUNTS = "https://accounts.spotify.com"
API = "https://api.spotify.com/v1"
REDIRECT = "http://127.0.0.1:8888/callback"
SCOPES = "user-read-playback-state user-modify-playback-state user-read-currently-playing"


class SpotifyError(RuntimeError):
    pass


def save_token(path, response, previous=None):
    token = {**(previous or {}), **response, "expires_at": time.time() + response["expires_in"]}
    atomic_json(path, token)
    return token


class Spotify:
    def __init__(self, cfg):
        self.client_id = cfg["spotify_client_id"]
        self.name = cfg["spotify_device_name"]
        self.device_id = cfg.get("spotify_device_id", "")
        self.path = Path(cfg["state_dir"]) / "spotify-token.json"
        self.retry_at = 0

    @property
    def configured(self):
        return bool(self.client_id and self.path.exists())

    def token(self):
        token = read_json(self.path, {})
        if not token.get("refresh_token"):
            raise SpotifyError("Najpierw uruchom autoryzację Spotify")
        if token.get("expires_at", 0) < time.time() + 60:
            data = urlencode({"grant_type": "refresh_token", "refresh_token": token["refresh_token"],
                              "client_id": self.client_id}).encode()
            try:
                response = fetch_json(ACCOUNTS + "/api/token", method="POST", data=data,
                                      headers={"Content-Type": "application/x-www-form-urlencoded"})
            except HTTPError as exc:
                raise SpotifyError("Odświeżenie OAuth nie powiodło się; ponów autoryzację") from exc
            token = save_token(self.path, response, token)
        return token["access_token"]

    def request(self, method, endpoint, payload=None):
        if time.monotonic() < self.retry_at:
            raise SpotifyError("Spotify: oczekiwanie po limicie lub błędzie API")
        import json
        try:
            return fetch_json(API + endpoint, method=method,
                              data=json.dumps(payload).encode() if payload is not None else None,
                              headers={"Authorization": "Bearer " + self.token(),
                                       "Content-Type": "application/json"})
        except HTTPError as exc:
            if exc.code == 429:
                try:
                    delay = max(1, int(exc.headers.get("Retry-After", "30")))
                except ValueError:
                    delay = 30
                self.retry_at = time.monotonic() + delay
                raise SpotifyError("Spotify: limit API; spróbuj później") from exc
            self.retry_at = time.monotonic() + 15
            if exc.code == 401:
                token = read_json(self.path, {})
                token["expires_at"] = 0
                atomic_json(self.path, token)
            messages = {401: "OAuth wygasł; spróbuj ponownie", 403: "Brak uprawnień API / Premium",
                        404: "Wybierz Daytone w aplikacji Spotify"}
            raise SpotifyError(messages.get(exc.code, "Błąd Spotify API: " + str(exc.code))) from exc

    def device(self):
        devices = (self.request("GET", "/me/player/devices") or {}).get("devices", [])
        matches = [d for d in devices if (d.get("id") == self.device_id if self.device_id
                                          else d.get("name") == self.name)]
        if len(matches) != 1 or not matches[0].get("id") or matches[0].get("is_restricted"):
            raise SpotifyError("Wybierz Daytone w Spotify; sprawdź nazwę/ID urządzenia")
        return matches[0]

    def control(self, action, volume=50):
        device = self.device()
        query = "?" + urlencode({"device_id": device["id"]})
        if action == "volume":
            if device.get("supports_volume") is False:
                raise SpotifyError("Głośność dostępna tylko w aplikacji Spotify")
            self.request("PUT", "/me/player/volume" + query + "&volume_percent=" + str(max(0, min(100, volume))))
        elif action in ("play", "pause", "next", "previous"):
            self.request("POST" if action in ("next", "previous") else "PUT", "/me/player/" + action + query)
        else:
            raise ValueError("Unknown Spotify action")

    def playback(self):
        state = self.request("GET", "/me/player") or {}
        device = state.get("device") or {}
        own = device.get("id") == self.device_id if self.device_id else device.get("name") == self.name
        return state if own else {}


def authorize():
    parser = argparse.ArgumentParser(description="Spotify PKCE. Nie wymaga client secret.")
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--output", default="spotify-token.json")
    args = parser.parse_args()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(32)
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            if parsed.path != "/callback" or query.get("state") != [state]:
                self.send_error(400, "Invalid callback or state")
                return
            result.update({"code": query.get("code", [""])[0], "error": query.get("error", [""])[0]})
            body = b"Daytone: you may close this window."
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass  # Callback URLs contain authorization codes.

    with HTTPServer(("127.0.0.1", 8888), Callback) as server:
        server.timeout = 1
        url = ACCOUNTS + "/authorize?" + urlencode({"client_id": args.client_id, "response_type": "code",
            "redirect_uri": REDIRECT, "scope": SCOPES, "state": state,
            "code_challenge_method": "S256", "code_challenge": challenge})
        print("Otwórz w przeglądarce na komputerze z tym poleceniem (lub tunelem SSH):\n" + url)
        deadline = time.monotonic() + 300
        while not result and time.monotonic() < deadline:
            server.handle_request()
    if not result.get("code"):
        raise SystemExit("Autoryzacja anulowana lub przekroczono 5 minut")
    try:
        response = fetch_json(ACCOUNTS + "/api/token", method="POST",
            data=urlencode({"grant_type": "authorization_code", "client_id": args.client_id,
                            "code": result["code"], "redirect_uri": REDIRECT, "code_verifier": verifier}).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"})
        save_token(args.output, response)
    except HTTPError:
        raise SystemExit("Wymiana kodu OAuth nie powiodła się") from None
    print("Zapisano token z uprawnieniami 0600. Nie dodawaj go do Git.")


if __name__ == "__main__":
    authorize()
