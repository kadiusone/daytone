"""Shared versioned display preferences for the touchscreen and web service."""
import fcntl
import json
import os
from pathlib import Path
from .core import SAVER_TIMEOUTS, atomic_json, minutes

DISPLAY_FILE = 'display-v2.json'
BLANK_TIMEOUTS = (0, 15, 30, 60, 120)
STATION_LAYOUTS = ('list', 'tiles', 'dense')


class PreferencesConflict(ValueError):
    pass


def defaults(cfg):
    return dict(revision=0, saver_enabled=True, saver_seconds=60,
                night_start=cfg['night']['start'], night_end=cfg['night']['end'], night_mode='auto',
                day_percent=cfg['backlight']['day_percent'], night_percent=cfg['backlight']['night_percent'],
                saver_day_percent=cfg['backlight']['day_percent'], saver_night_percent=cfg['backlight']['night_percent'],
                protection_enabled=False, blank_after_minutes=0, station_layout='list')


def validate(value, cfg):
    if not isinstance(value, dict):
        raise ValueError('Nieprawidłowe ustawienia')
    result = dict(defaults(cfg), **value)
    for period in ('day', 'night'):
        if 'saver_' + period + '_percent' not in value:
            result['saver_' + period + '_percent'] = result[period + '_percent']
    if (set(result) != set(defaults(cfg)) or type(result['revision']) is not int or result['revision'] < 0
            or type(result['saver_enabled']) is not bool or type(result['saver_seconds']) is not int
            or result['saver_seconds'] not in SAVER_TIMEOUTS or result['night_mode'] not in ('auto', 'on', 'off')
            or type(result['protection_enabled']) is not bool or type(result['blank_after_minutes']) is not int
            or result['blank_after_minutes'] not in BLANK_TIMEOUTS
            or result['station_layout'] not in STATION_LAYOUTS):
        raise ValueError('Nieprawidłowe ustawienia ekranu')
    for key in ('day_percent', 'night_percent', 'saver_day_percent', 'saver_night_percent'):
        if type(result[key]) is not int or not 1 <= result[key] <= 100:
            raise ValueError('Jasność musi być liczbą od 1 do 100%')
    for key in ('night_start', 'night_end'):
        if not isinstance(result[key], str) or len(result[key]) != 5:
            raise ValueError('Godzina musi mieć format HH:MM')
        minutes(result[key])
    return result


class Preferences:
    def __init__(self, path, cfg, legacy_path=None):
        self.path, self.cfg = Path(path), cfg
        self.legacy_path = Path(legacy_path) if legacy_path else None

    def read(self):
        try:
            with self.path.open(encoding='utf-8') as stream:
                raw = stream.read(4097)
            if len(raw) > 4096:
                raise ValueError('Plik ustawień jest zbyt duży')
            return validate(json.loads(raw), self.cfg)
        except FileNotFoundError:
            if self.legacy_path and self.legacy_path != self.path:
                return Preferences(self.legacy_path, self.cfg).read()
            return defaults(self.cfg)

    def save(self, fields, expected_revision):
        if type(expected_revision) is not int or set(fields) - (set(defaults(self.cfg)) - {'revision'}):
            raise ValueError('Nieprawidłowa zmiana ustawień')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(self.path) + '.lock', os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            current = self.read()
            if current['revision'] != expected_revision:
                raise PreferencesConflict('Ustawienia zmieniły się. Odczytaj je ponownie.')
            result = validate(dict(current, **fields), self.cfg)
            result['revision'] += 1
            atomic_json(self.path, result)
            return result
        finally:
            os.close(fd)
