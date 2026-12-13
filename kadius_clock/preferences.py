"""Shared versioned display preferences for the touchscreen and web service."""
import fcntl
import json
import os
from pathlib import Path
from .core import SAVER_TIMEOUTS, atomic_json, minutes
from .palettes import DEFAULT_THEME, PALETTES
from .photos import PHOTO_INTERVALS

DISPLAY_FILE = 'display-v6.json'
PREVIOUS_DISPLAY_FILE = {DISPLAY_FILE: 'display-v5.json', 'display-v5.json': 'display-v4.json',
                         'display-v4.json': 'display-v3.json',
                         'display-v3.json': 'display-v2.json'}
SAVER_APPEARANCE_FILE = 'saver-appearance.json'
TOUCHSCREEN_LANGUAGE_FILE = 'touchscreen-language.json'
COLOR_THEME_FILE = 'color-theme.json'
TOUCHSCREEN_LANGUAGES = ('pl', 'en')
CLOCK_STYLES = ('classic', 'minimal', 'weather', 'retro')
BLANK_TIMEOUTS = (0, 15, 30, 60, 120)
STATION_LAYOUTS = ('list', 'tiles', 'dense')
PHOTO_TRANSITIONS = ('none', 'crossfade')


class PreferencesConflict(ValueError):
    pass


def defaults(cfg):
    return dict(revision=0, saver_enabled=True, saver_seconds=60,
                saver_mode='media', photo_interval=30, photo_shuffle=False, photo_transition='crossfade',
                photo_transition_seconds=0.6,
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
            or result['saver_mode'] not in ('media', 'photos') or type(result['photo_interval']) is not int
            or result['photo_interval'] not in PHOTO_INTERVALS or type(result['photo_shuffle']) is not bool
            or result['photo_transition'] not in PHOTO_TRANSITIONS
            or result['saver_seconds'] not in SAVER_TIMEOUTS or result['night_mode'] not in ('auto', 'on', 'off')
            or type(result['protection_enabled']) is not bool or type(result['blank_after_minutes']) is not int
            or result['blank_after_minutes'] not in BLANK_TIMEOUTS
            or result['station_layout'] not in STATION_LAYOUTS):
        raise ValueError('Nieprawidłowe ustawienia ekranu')
    seconds = result['photo_transition_seconds']
    # Keep fades visible at the renderer's 40 ms cadence and well below the 15 s minimum photo interval.
    if type(seconds) not in (int, float) or not 0.1 <= seconds <= 5:
        raise ValueError('Czas przenikania musi być liczbą od 0,1 do 5 s')
    for key in ('day_percent', 'night_percent', 'saver_day_percent', 'saver_night_percent'):
        if type(result[key]) is not int or not 1 <= result[key] <= 100:
            raise ValueError('Jasność musi być liczbą od 1 do 100%')
    for key in ('night_start', 'night_end'):
        if not isinstance(result[key], str) or len(result[key]) != 5:
            raise ValueError('Godzina musi mieć format HH:MM')
        minutes(result[key])
    return result


class Preferences:
    default_values = staticmethod(defaults)
    validate_values = staticmethod(validate)

    def __init__(self, path, cfg, legacy_path=None):
        self.path, self.cfg = Path(path), cfg
        self.legacy_path = Path(legacy_path) if legacy_path else None

    def read_values(self, value):
        return self.validate_values(value, self.cfg)

    def read(self):
        try:
            with self.path.open(encoding='utf-8') as stream:
                raw = stream.read(4097)
            if len(raw) > 4096:
                raise ValueError('Plik ustawień jest zbyt duży')
            return self.read_values(json.loads(raw))
        except FileNotFoundError:
            previous = PREVIOUS_DISPLAY_FILE.get(self.path.name)
            if previous:
                # Older releases reject unknown keys. Leave their documents intact for rollback.
                return Preferences(self.path.with_name(previous), self.cfg, self.legacy_path).read()
            if self.legacy_path and self.legacy_path != self.path:
                return Preferences(self.legacy_path, self.cfg).read()
            return self.default_values(self.cfg)

    def save(self, fields, expected_revision):
        if type(expected_revision) is not int or set(fields) - (set(self.default_values(self.cfg)) - {'revision'}):
            raise ValueError('Nieprawidłowa zmiana ustawień')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(self.path) + '.lock', os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            current = self.read()
            if current['revision'] != expected_revision:
                raise PreferencesConflict('Ustawienia zmieniły się. Odczytaj je ponownie.')
            result = self.validate_values(dict(current, **fields), self.cfg)
            result['revision'] += 1
            atomic_json(self.path, result)
            return result
        finally:
            os.close(fd)


class SaverAppearance(Preferences):
    @staticmethod
    def default_values(cfg):
        return dict(revision=0, style="classic", night_amber=False)

    @staticmethod
    def validate_values(value, cfg):
        if (not isinstance(value, dict) or set(value) != {"revision", "style", "night_amber"}
                or type(value["revision"]) is not int or value["revision"] < 0
                or value["style"] not in CLOCK_STYLES or type(value["night_amber"]) is not bool):
            raise ValueError("Nieprawidłowy wygląd zegara")
        return value


class TouchscreenLanguage(Preferences):
    @staticmethod
    def default_values(cfg):
        return dict(revision=0, language="pl")

    @staticmethod
    def validate_values(value, cfg):
        if (not isinstance(value, dict) or set(value) != {"revision", "language"}
                or type(value["revision"]) is not int or value["revision"] < 0
                or value["language"] not in TOUCHSCREEN_LANGUAGES):
            raise ValueError("Invalid touchscreen language")
        return value


class ColorTheme(Preferences):
    @staticmethod
    def default_values(cfg):
        return dict(revision=0, theme=DEFAULT_THEME)

    @staticmethod
    def validate_values(value, cfg):
        if (not isinstance(value, dict) or set(value) != {'revision', 'theme'}
                or type(value['revision']) is not int or value['revision'] < 0
                or not isinstance(value['theme'], str) or value['theme'] not in PALETTES):
            raise ValueError('Invalid touchscreen color theme')
        return value

    def read_values(self, value):
        if isinstance(value, dict):
            theme = value.get('theme')
            if not isinstance(theme, str) or theme not in PALETTES:
                value = dict(value, theme=DEFAULT_THEME)
        return super().read_values(value)
