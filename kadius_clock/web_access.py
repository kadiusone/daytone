"""Versioned panel access policy. Existing password hashes migrate on first save."""
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets

from .core import atomic_json

ITERATIONS = 600_000


def password_record(password):
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        raise ValueError('Hasło musi mieć od 12 do 128 znaków')
    salt = secrets.token_bytes(16)
    return dict(salt=salt.hex(), iterations=ITERATIONS,
                digest=hashlib.pbkdf2_hmac('sha256', password.encode(), salt, ITERATIONS).hex())


def validate_password(record):
    if (not isinstance(record, dict) or set(record) != {'salt', 'iterations', 'digest'}
            or type(record['iterations']) is not int or record['iterations'] != ITERATIONS
            or not isinstance(record['salt'], str) or len(record['salt']) != 32
            or not isinstance(record['digest'], str) or len(record['digest']) != 64):
        raise ValueError('Nieprawidłowa konfiguracja hasła panelu.')
    bytes.fromhex(record['salt']); bytes.fromhex(record['digest'])
    return record


def verify_password(password, record):
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        return False
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(record['salt']), record['iterations'])
    return hmac.compare_digest(digest.hex(), record['digest'])


class AccessConflict(ValueError):
    pass


class AccessStore:
    def __init__(self, state_dir, legacy_record=None):
        self.path = Path(state_dir) / 'web-access.json'
        self.legacy = Path(state_dir) / 'web-auth.json'
        self.legacy_record = legacy_record

    @staticmethod
    def read_json(path):
        with path.open() as source:
            raw = source.read(4097)
        if len(raw) > 4096:
            raise ValueError('Konfiguracja dostępu jest zbyt duża.')
        return json.loads(raw)

    def read(self):
        try:
            record = self.read_json(self.path)
        except FileNotFoundError:
            password = self.legacy_record
            if password is None:
                password = self.read_json(self.legacy)
            record = dict(revision=0, password_required=True, password=password)
        if (not isinstance(record, dict) or set(record) != {'revision', 'password_required', 'password'}
                or type(record['revision']) is not int or record['revision'] < 0
                or type(record['password_required']) is not bool):
            raise ValueError('Nieprawidłowa konfiguracja dostępu do panelu.')
        if record['password'] is not None:
            validate_password(record['password'])
        if record['password_required'] and record['password'] is None:
            raise ValueError('Najpierw ustaw hasło lokalnie lub jawnie wyłącz logowanie.')
        return record

    @staticmethod
    def public(record):
        return dict(revision=record['revision'], password_required=record['password_required'],
                    password_set=record['password'] is not None)

    def save(self, fields, expected_revision):
        if (not isinstance(fields, dict) or set(fields) - {'password_required', 'password', 'password_confirm'}
                or type(expected_revision) is not int or type(fields.get('password_required')) is not bool):
            raise ValueError('Nieprawidłowe ustawienia dostępu.')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(str(self.path) + '.lock', os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            try:
                current = self.read()
            except FileNotFoundError:
                current = dict(revision=0, password_required=False, password=None)
            if current['revision'] != expected_revision:
                raise AccessConflict('Dostęp zmienił się. Odczytaj ustawienia ponownie.')
            result = dict(current, password_required=fields['password_required'])
            if 'password' in fields or 'password_confirm' in fields:
                if (not result['password_required'] or fields.get('password') != fields.get('password_confirm')):
                    raise ValueError('Hasła nie są jednakowe.')
                result['password'] = password_record(fields.get('password'))
            if result['password_required'] and result['password'] is None:
                raise ValueError('Ustaw hasło, aby włączyć logowanie.')
            result['revision'] += 1
            atomic_json(self.path, result)
            return result
        finally:
            os.close(descriptor)
