"""800×480 Pygame touch UI. No browser, desktop environment or audio mixer."""
import argparse
import io
import math
import logging
import os
import signal
import subprocess
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import ota_client
from .core import (Backlight, SAVER_TIMEOUTS, is_night, load_config,
                   weather_description)
from .palettes import DEFAULT_THEME, PALETTES
from .player import AUDIO_ACTIONS, TRANSPORT_ACTIONS, Player, transport_allowed
from .photos import PHOTO_INTERVALS, PhotoAlbum, PhotoShuffle, photo_frame
from .preferences import (BLANK_TIMEOUTS, CLOCK_STYLES, DISPLAY_FILE, PHOTO_TRANSITIONS,
                          TOUCHSCREEN_LANGUAGES, Preferences, PreferencesConflict)
from .touchscreen_copy import ENGLISH, ENGLISH_MONTHS, ENGLISH_WEEKDAYS
from .station_art import LogoCache, MAX_LOGOS

STATION_LAYOUTS = (("list", "Lista", 1, 5), ("tiles", "Kafelki", 3, 2), ("dense", "Gęsto", 4, 3))

THEME_LABELS = {
    "dark": "Ciemny", "amber": "Bursztynowy", "blue": "Niebieski", "light": "Jasny", "red": "Czerwony",
    "purple": "Fioletowy", "gold": "Złoty", "light_blue": "Błękitny",
}
DARK = PALETTES[DEFAULT_THEME]
BG = DARK.background
PANEL = DARK.surface
TEXT = DARK.text
MUTED = DARK.muted
ACCENT = DARK.accent
ON_ACCENT = DARK.on_accent
AMBER = DARK.warning
ERROR = DARK.error
DASHBOARD_COVER = (296, 152, 200, 200)
FULL_PLAYER_COVER = (24, 52, 328, 328)
STATION_LIST_AREA = (28, 140, 744, 256)
RECOVERY_HELPER = Path('/usr/local/lib/daytone-local/recovery')
WEEKDAYS = ("Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota", "Niedziela")
MONTHS = ("stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca",
          "lipca", "sierpnia", "września", "października", "listopada", "grudnia")


def request_service_action(action):
    try:
        with RECOVERY_HELPER.open('rb') as helper:
            helper.readline(80)
            if helper.readline(80) != b'# daytone-operation-lock-v2\n':
                raise ValueError('old recovery helper')
        status = ota_client.request('status', socket_path=ota_client.SOCKET, timeout=2)
        if status.get('operation_lock') == 2 and status.get('operation_uncertain') is True:
            return "Nie potwierdzono wyniku. Sprawdź dziennik w konsoli lokalnej."
        if status['operation_lock'] != 2 or status['needs_recovery'] is not False or type(status['busy']) is not bool:
            raise ValueError('OTA operation lock unavailable')
        if status['busy']:
            return "Trwa aktualizacja lub inna akcja serwisowa Daytone. Poczekaj na jej zakończenie."
    except (OSError, ValueError, KeyError, TypeError):
        return "Nie sprawdzono stanu aktualizacji. Użyj konsoli lokalnej."

    command = ['/usr/bin/sudo', '-n', '/usr/bin/systemctl']
    if action == 'restart':
        command += ['--no-block', '--job-mode=fail', 'start', 'daytone-local-restart.service']
    elif action == 'wifi':
        command += ['--job-mode=fail', 'start', 'daytone-wifi-reconnect.service']
    else:
        raise ValueError('unknown local service action')
    try:
        subprocess.run(command, check=True, timeout=3 if action == 'restart' else 70, capture_output=True)
    except subprocess.TimeoutExpired:
        return "Nie potwierdzono wyniku. Sprawdź dziennik w konsoli lokalnej."
    except subprocess.CalledProcessError as exc:
        if exc.returncode in (-signal.SIGTERM, 128 + signal.SIGTERM):
            return "Nie potwierdzono wyniku. Sprawdź dziennik w konsoli lokalnej."
    except (OSError, subprocess.SubprocessError) as exc:
        logging.warning("Local Daytone service action failed: %s", type(exc).__name__)
    else:
        return ""
    if action == 'restart':
        return "Nie przyjęto restartu. Sprawdź instalację i uprawnienia w konsoli lokalnej."
    return "Nie zakończono ponownego łączenia. Sprawdź uprawnienia i dziennik w konsoli lokalnej."


@dataclass
class StationGesture:
    pointer_id: object
    origin: tuple
    started: float
    page_context: tuple
    station_id: object
    moved: bool = False
    outside: bool = False


class UI:
    def __init__(self, cfg, player, windowed=False, framebuffer=False):
        import pygame
        self.pg, self.cfg, self.player = pygame, cfg, player
        pygame.display.init()
        pygame.font.init()  # Do not call pygame.init(): it opens an unwanted audio device.
        self.screen = pygame.display.set_mode((800, 480), 0 if windowed else pygame.FULLSCREEN)
        pygame.display.set_caption("Daytone")
        pygame.mouse.set_visible(windowed)
        self.output = None
        if framebuffer:
            from .framebuffer import Framebuffer
            self.output = Framebuffer(pygame, os.environ.get("KADIUS_FB_DEVICE", "/dev/fb0"),
                                      os.environ.get("KADIUS_TOUCH_DEVICE", "/dev/input/event0"))
        logging.info("Display initialized: %s %s", "fbdev" if framebuffer else pygame.display.get_driver(),
                     self.output.size if self.output else self.screen.get_size())
        self.canvas = pygame.Surface((800, 480))
        font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        self.fonts = {size: pygame.font.Font(font_path if Path(font_path).exists() else None, size)
                      for size in (16, 18, 20, 22, 24, 28, 32, 36, 44, 48, 80, 116, 144)}
        self.buttons = []
        self.transport_source = None
        self.seek_drag = None
        self.station_gesture = None
        self.station_page_context = None
        self.brightness_drag = None
        self.brightness_preview = None
        self.preview_error = ""
        self.page = 0
        self.weather_details = False
        self.station_list = False
        self.favorites_only = False
        self.favorite_mode = False
        self.reorder_mode = False
        self.reorder_selected = None
        self.reorder_pending_id = None
        self.full_player = False
        self.more_open = False
        self.language = player.snapshot()["touchscreen_language"]
        self.language_error = ""
        self.color_theme = player.snapshot()["color_theme"]
        self.palette = PALETTES[self.color_theme["theme"]]
        self.theme_draft = None
        self.theme_error = ""
        self.settings_path = None if player.demo else Path(cfg["state_dir"]) / DISPLAY_FILE
        self.preferences_document = player.snapshot()["display_settings"]
        self.display_settings = {k: self.preferences_document[k] for k in ("saver_enabled", "saver_seconds")}
        self.settings_revision = self.preferences_document["revision"]
        self.settings_open = False
        self.settings_page = 0
        self.service_action = None
        self.service_job = None
        self.service_deadline = None
        self.service_message = ""
        self.service_done = False
        self.clock_draft = None
        self.clock_error = ""
        self.settings_draft = dict(self.preferences_document)
        self.settings_saved = dict(self.settings_draft)
        self.settings_error = ""
        self.settings_retry = False
        self.settings_conflict = False
        self.photo_album = None if player.demo else PhotoAlbum(cfg["state_dir"])
        self.photo_shuffle = PhotoShuffle()
        self.photo_key = None
        self.photo_surface = None
        self.photo_fade = None
        self.photo_caption = pygame.Surface((768, 72), pygame.SRCALPHA)
        pygame.draw.rect(self.photo_caption, (6, 12, 16, 184), self.photo_caption.get_rect(), border_radius=12)
        self.saver_active = False
        self.screen_blank = False
        self.passive_since = None
        self.night_period = False
        self.last_touch = time.monotonic()
        self.blank_since = None
        self.last_playback = None
        self.night_override = None
        self.wake_until = 0
        self.night = False
        self.backlight = Backlight(dict(cfg["backlight"], path="") if player.demo else cfg["backlight"])
        self.last_art = None
        self.art_surface = None
        self.art_thumbnail = None
        self.art_compact = None
        self.art_full = None
        self.art_passive = None
        self.full_player_background = None
        self.backlight_failed = False
        self.station_layout = self.preferences_document['station_layout']
        self.station_logos = LogoCache(enabled=not player.demo)
        self.logo_surfaces = OrderedDict()
        self.clock_surfaces = OrderedDict()

    def text(self, value, pos, size=18, color=None, width=None):
        color = self.palette.text if color is None else color
        value = str(value).replace("\n", " ")
        font = self.fonts[size]
        if width:
            value = self.fit_text(value, size, width)
        self.canvas.blit(font.render(value, True, color), pos)

    def clock_surface(self, value, size, color=None):
        color = self.palette.text if color is None else color
        font = self.fonts[size]
        key = (value, font, color)
        cached = self.clock_surfaces.get(key)
        if cached is not None:
            self.clock_surfaces.move_to_end(key)
            return cached
        digit_width = max(font.size(str(n))[0] for n in range(10))
        widths = [digit_width if char.isdigit() else font.size(char)[0]
                  for char in value]
        surface = self.pg.Surface((sum(widths), font.get_height()), self.pg.SRCALPHA)
        x = 0
        for char, width in zip(value, widths):
            glyph = font.render(char, True, color)
            surface.blit(glyph, (x + (width - glyph.get_width()) // 2, 0))
            x += width
        self.clock_surfaces[key] = surface
        if len(self.clock_surfaces) > 6:
            self.clock_surfaces.popitem(last=False)
        return surface

    def tr(self, label):
        if self.language["language"] == "en":
            prefix = "Błąd Spotify API: "
            if label.startswith(prefix):
                return "Spotify API error: " + label[len(prefix):]
            return ENGLISH.get(label, label)
        return label

    def button(self, rect, label, action, value=None, selected=False, enabled=True):
        pg = self.pg
        rect = pg.Rect(rect)
        pg.draw.rect(self.canvas, self.palette.accent if selected and enabled else self.palette.surface, rect, border_radius=12)
        color = self.palette.inactive if not enabled else self.palette.on_accent if selected else self.palette.text
        if not enabled:
            pg.draw.rect(self.canvas, self.palette.outline, rect, width=1, border_radius=12)
        if action in ('stations', 'reorder_mode') and label == "Wróć":
            x, y = rect.center
            pg.draw.line(self.canvas, self.palette.accent, (x - 12, y), (x + 12, y), 3)
            pg.draw.lines(self.canvas, self.palette.accent, False, ((x - 2, y - 10), (x - 12, y), (x - 2, y + 10)), 3)
        elif action == 'reorder_move':
            x, y = rect.center
            direction = value[1]
            pg.draw.line(self.canvas, color, (x, y - 12), (x, y + 12), 3)
            pg.draw.lines(self.canvas, color, False,
                          ((x - 9, y + direction * 2), (x, y + direction * 12), (x + 9, y + direction * 2)), 3)
        elif action in ("previous", "next", "toggle", "stop") and (action != "stop" or label == "STOP"):
            x, y = rect.center
            if action == "stop" or label == "STOP":
                pg.draw.rect(self.canvas, color, (x - 9, y - 9, 18, 18), border_radius=2)
            elif label == "PAUZA":
                for dx in (-10, 4):
                    pg.draw.rect(self.canvas, color, (x + dx, y - 11, 6, 22), border_radius=1)
            else:
                direction = -1 if action == "previous" else 1
                pg.draw.polygon(self.canvas, color, ((x - direction * 8, y - 11),
                                                     (x - direction * 8, y + 11),
                                                     (x + direction * 9, y)))
                if action in ("previous", "next"):
                    pg.draw.rect(self.canvas, color, (x + direction * 12 - 2, y - 11, 4, 22))
        else:
            label = self.fit_text(self.tr(label), 18, rect.width - 24)
            label_surface = self.fonts[18].render(label, True, color)
            label_rect = label_surface.get_rect(center=rect.center)
            self.canvas.blit(label_surface, label_rect)
        if enabled:
            self.buttons.append((rect, action, value))

    def fit_text(self, value, size, width):
        value = str(value).replace("\n", " ")
        font = self.fonts[size]
        if font.size(value)[0] <= width:
            return value
        while value and font.size(value + "…")[0] > width:
            value = value[:-1]
        return value + "…"

    def wrapped_text(self, value, pos, size, width, color=None, lines=2):
        color = self.palette.text if color is None else color
        remaining = str(value).replace("\n", " ").strip()
        x, y = pos
        for line in range(lines):
            if not remaining:
                break
            if line == lines - 1 or self.fonts[size].size(remaining)[0] <= width:
                self.text(remaining, (x, y), size, color, width)
                return y + size + 6
            end = 1
            while end < len(remaining) and self.fonts[size].size(remaining[:end + 1])[0] <= width:
                end += 1
            # Prefer a word boundary; split an oversized word when necessary.
            boundary = remaining.rfind(" ", 0, end + 1)
            if boundary > 0:
                end = boundary
            self.text(remaining[:end], (x, y), size, color, width)
            y += size + 6
            remaining = remaining[end:].lstrip()
        return y

    def cover(self, rect, image):
        pg = self.pg
        rect = pg.Rect(rect)
        pg.draw.rect(self.canvas, self.palette.surface, rect, border_radius=16)
        if image:
            self.canvas.blit(image, image.get_rect(center=rect.center))
            return
        for radius in (rect.width // 3, rect.width // 4, rect.width // 7):
            pg.draw.circle(self.canvas, self.palette.cover_rings, rect.center, radius, 2)
        pg.draw.circle(self.canvas, self.palette.accent, rect.center, 7)

    def scaled_cover(self, size):
        if self.art_surface is None:
            return None
        width, height = self.art_surface.get_size()
        scale = size / max(width, height)
        return self.pg.transform.smoothscale(self.art_surface,
                                             (max(1, round(width * scale)), max(1, round(height * scale))))

    def refresh_art(self, raw, color):
        pg = self.pg
        self.art_surface = None
        if raw:
            try:
                self.art_surface = pg.image.load(io.BytesIO(raw)).convert()
            except (pg.error, ValueError):
                logging.warning("Could not decode cover artwork")
        self.art_thumbnail = self.scaled_cover(DASHBOARD_COVER[2])
        self.art_compact = self.scaled_cover(168)
        self.art_full = self.scaled_cover(FULL_PLAYER_COVER[2])
        self.art_passive = self.scaled_cover(320)
        self.full_player_background = None
        if self.art_surface is not None and color is not None:
            corners = pg.Surface((2, 2))
            corners.fill(DARK.background)
            # Keep the warmest corner behind the artwork and leave the text side dark.
            corners.set_at((0, 0), tuple(base + channel // 4 for base, channel in zip(DARK.background, color)))
            self.full_player_background = pg.transform.smoothscale(corners, self.canvas.get_size())
        self.last_art = raw

    def track_text(self, state):
        title, artist = state["title"], state["artist"]
        if state["source"] == "spotify":
            if state["state"] != "playing" and (
                not title or state.get("title_key") in ("spotify_select", "playback_stopped")
            ):
                title = "Naciśnij SPOTIFY" if title == "Odtwarzanie zatrzymane" else "Wybierz Daytone"
                artist = "aby połączyć" if state["title"] == "Odtwarzanie zatrzymane" else "w Spotify"
                return self.tr(title), self.tr(artist)
            elif artist == "Spotify Connect • Premium":
                artist = ""
        elif artist in (title, "Radio internetowe"):
            artist = ""
        if state.get("title_key") in ("radio_select", "radio_empty"):
            title = self.tr(title)
        if state.get("artist_key") == "demo_artist":
            artist = self.tr(artist)
        return title, artist

    def status_panel(self, rect, message, color, retry=None, busy=False):
        message = self.tr(message)
        pg = self.pg
        rect = pg.Rect(rect)
        pg.draw.rect(self.canvas, self.palette.surface, rect, border_radius=8)
        x, y = rect.x + 17, rect.centery
        pg.draw.circle(self.canvas, color, (x, y), 8, 1)
        if color == self.palette.muted:
            pg.draw.circle(self.canvas, color, (x, y - 4), 1)
            pg.draw.line(self.canvas, color, (x, y - 1), (x, y + 4), 2)
        else:
            pg.draw.line(self.canvas, color, (x, y - 4), (x, y + 1), 2)
            pg.draw.circle(self.canvas, color, (x, y + 4), 1)
        width = rect.width - 46
        if retry:
            action, value = retry
            self.button((rect.right - 92, y - 24, 88, 48), "Ponów", action, value, selected=True, enabled=not busy)
            width -= 96
        font = self.fonts[16]
        height = font.get_height() + (22 if font.size(message)[0] > width else 0)
        self.wrapped_text(message, (rect.x + 36, y - height // 2), 16, width, color)

    def playback_notice(self, state, tick, playback_busy):
        if state["station_play_error"]:
            identifier = state["station_retry"]
            if identifier is None:
                return state["station_play_error"], self.palette.error, None
            if any(s["id"] == identifier for s in state["stations"]):
                return state["station_play_error"], self.palette.error, ("retry_station", identifier)
            return "Stacja nie jest już na liście. Wybierz inną.", self.palette.error, None
        if state["error"] or state["poll_error"]:
            return state["error"] or state["poll_error"], self.palette.error, None
        if playback_busy:
            return "Przełączanie źródła…", self.palette.muted, None
        if state["source"] == "spotify" and (
            not state["api"] or (state["state"] in ("playing", "paused")
                                 and not any(transport_allowed(state, action, tick) for action in TRANSPORT_ACTIONS))
        ):
            return "Sterowanie z telefonu", self.palette.muted, None
        return None

    def draw_progress(self, state, tick, x, y, width):
        sample = state["playback_progress"]
        if state["source"] != "spotify" or not state["api"] or sample is None:
            return
        position = sample.position(tick)
        self.pg.draw.rect(self.canvas, self.palette.surface, (x, y, width, 5), border_radius=2)
        if position is None:
            self.text(self.tr("Pozycja nieaktualna"), (x, y + 9), 16, self.palette.muted)
            return
        rect = self.pg.Rect(x, y - 22, width + 1, 48)
        identity = (sample.item_id, sample.device_id, sample.duration_ms)
        can_seek = transport_allowed(state, "seek", tick)
        seek_enabled = can_seek and not (state["audio_pending"] or state["busy"] or state["stations_pending"])
        if seek_enabled and self.seek_drag and self.seek_drag[1:3] == (rect, identity):
            position = self.seek_target(rect, identity, self.seek_drag[3])[-1]
        filled = round(width * position / sample.duration_ms)
        if filled:
            self.pg.draw.rect(self.canvas, self.palette.accent, (x, y, filled, 5), border_radius=2)
        if can_seek:
            self.pg.draw.circle(self.canvas, self.palette.accent, (x + filled, y + 2), 7)
        if seek_enabled:
            self.buttons.append((rect, "seek", identity))
        minutes, seconds = divmod(position // 1000, 60)
        self.text(f"{minutes}:{seconds:02}", (x, y + 9), 16, self.palette.muted)
        minutes, seconds = divmod(sample.duration_ms // 1000, 60)
        duration = self.fonts[16].render(f"{minutes}:{seconds:02}", True, self.palette.muted)
        self.canvas.blit(duration, duration.get_rect(topright=(x + width, y + 9)))

    def fullscreen(self, state, now, passive=False):
        self.text(state["source"].upper(), (28, 22), 18, self.palette.accent)
        self.canvas.blit(self.clock_surface(now.strftime("%H:%M"), 24, self.palette.muted), (530, 18))
        if not passive:
            self.button((648, 10, 124, 48), "Wróć", "fullscreen")
        title, artist = self.track_text(state)
        if passive:
            self.cover((28, 52, 320, 320), self.art_passive)
            self.wrapped_text(title, (376, 99), 32, 396, lines=3)
            self.wrapped_text(artist, (376, 231), 24, 396, self.palette.muted)
        else:
            self.cover(FULL_PLAYER_COVER, self.art_full)
            artist_y = self.wrapped_text(title, (376, 122), 36, 396) + 8
            self.wrapped_text(artist, (376, artist_y), 22, 396, self.palette.muted)

    def draw_more_menu(self, state):
        self.station_logos.request(())
        self.canvas.fill(self.palette.background)
        self.text(self.tr("Więcej opcji"), (28, 28), 28)
        self.pg.draw.rect(self.canvas, self.palette.surface, (28, 92, 744, 156), border_radius=16)
        self.text(self.tr("Panel WWW"), (52, 110), 20)
        if state["panel_url"]:
            self.text(state["panel_url"], (52, 146), 32, self.palette.accent, 696)
            self.text(self.tr("Otwórz ten adres na urządzeniu w tej samej sieci."), (52, 200), 18, self.palette.muted, 696)
        else:
            self.text(self.tr("Panel WWW jest niedostępny w sieci lokalnej."), (52, 146), 22, self.palette.muted, 696)
        version = f'Daytone {state.get("app_version", "")}'.strip()
        if state.get("update_tag"):
            version += " · " + self.tr("Aktualizacja {version} w panelu WWW").format(version=state["update_tag"])
        self.text(version, (52, 224), 18, self.palette.accent, 696)
        self.text(self.tr("Język odtwarzacza"), (28, 286), 22)
        for index, language in enumerate(TOUCHSCREEN_LANGUAGES):
            self.button((540 + index * 120, 267, 112, 58), language.upper(),
                        "touchscreen_language", language, selected=language == self.language["language"])
        if self.language_error:
            self.text(self.tr(self.language_error), (28, 337), 18, self.palette.error, 744)
        if state["source"] == "spotify":
            enabled = not state["busy"] and not state.get("audio_pending")
            self.button((332, 386, 440, 64), "Zatrzymaj Spotify", "stop", enabled=enabled)
        self.button((28, 386, 174, 64), "Wróć", "more_cancel")

    def _draw_header_icons(self):
        pg = self.pg
        icon = self.palette.muted
        # Ekran: monitor outline with a stand.
        self.pg.draw.rect(self.canvas, icon, (504, 20, 20, 14), 2, border_radius=1)
        self.pg.draw.line(self.canvas, icon, (514, 34), (514, 40), 2)
        self.pg.draw.line(self.canvas, icon, (506, 40), (522, 40), 2)
        # Noc: crescent moon.
        pg.draw.circle(self.canvas, icon, (663, 27), 8, 2)
        pg.draw.circle(self.canvas, self.palette.surface, (667, 24), 7)

    def display_clock_preferences(self, state):
        self.text(self.tr("Zegar wygaszacza"), (28, 28), 28)
        saved = state["saver_appearance"]
        draft = self.clock_draft
        for index, (style, label) in enumerate(zip(CLOCK_STYLES, ("Klasyczny", "Duży", "Z pogodą", "Retro LED"))):
            self.button((28 + 188 * index, 102, 180, 54), label, "clock_style", style,
                        selected=draft["style"] == style)
        self.button((28, 186, 310, 52), "Bursztynowy zegar nocą", "clock_amber", selected=draft["night_amber"])
        if draft != saved and not self.clock_error:
            self.text(self.tr("Niezapisane zmiany"), (28, 65), 16, self.palette.warning)
        error = self.clock_error or state["saver_appearance_error"]
        if error:
            self.status_panel((214, 414, 372, 56), error, self.palette.error)
        self.button((28, 414, 174, 56), "Anuluj", "clock_cancel")
        self.button((598, 414, 174, 56), "Zapisz", "clock_save", selected=True,
                    enabled=draft["revision"] == saved["revision"] and not state["saver_appearance_error"])

    def display_theme_preferences(self, read_error):
        self.text(self.tr("Motyw kolorystyczny"), (28, 28), 28)
        for index, (theme, label) in enumerate(THEME_LABELS.items()):
            row, column = divmod(index, 4)
            self.button((28 + 188 * column, 112 + 64 * row, 180, 56), label, "theme_select", theme,
                        selected=theme == self.theme_draft["theme"])
        if self.theme_draft["theme"] != self.color_theme["theme"]:
            self.text(self.tr("Niezapisane zmiany"), (28, 65), 16, self.palette.warning)
        conflict = self.theme_draft["revision"] != self.color_theme["revision"]
        error = self.theme_error or read_error
        if conflict and not error:
            error = "Motyw zmieniono w panelu. Otwórz ponownie."
        if error:
            self.status_panel((214, 414, 372, 56), error, self.palette.error)
        self.button((28, 414, 174, 56), "Anuluj", "theme_cancel")
        self.button((598, 414, 174, 56), "Zapisz", "theme_save", selected=True,
                    enabled=not read_error and not conflict)

    def display_preferences(self, preferences_error, busy):
        self.text(self.tr("Wygląd ekranu"), (28, 28), 28)
        tabs = ("Ogólne", "Jasność", "Ochrona", "Stacje")
        if not self.player.demo:
            tabs += ("Serwis",)
        for page, label in enumerate(tabs):
            self.button((324 + page * 90, 18, 88, 48), label, "settings_page", page,
                        selected=page == self.settings_page)
        if self.settings_page == 0:
            self.text(self.tr("Wygaszacz"), (28, 94), 24)
            enabled = self.settings_draft["saver_enabled"]
            self.button((588, 82, 184, 44), "Włączony" if enabled else "Wyłączony",
                        "saver_enabled", selected=enabled)
            self.text(self.tr("Po bezczynności"), (28, 141), 18, self.palette.muted)
            for index, seconds in enumerate(SAVER_TIMEOUTS):
                label = f"{seconds} s" if seconds < 60 else f"{seconds // 60} min"
                self.button((260 + index * 129, 129, 125, 44), label, "saver_seconds", seconds,
                            selected=seconds == self.settings_draft["saver_seconds"], enabled=enabled)
            self.text(self.tr("Widok wygaszacza"), (28, 188), 18, self.palette.muted)
            photos = self.settings_draft["saver_mode"] == "photos"
            self.button((260, 176, 254, 44), "Zegar lub okładka", "saver_mode", "media", selected=not photos)
            self.button((518, 176, 254, 44), "Zdjęcia", "saver_mode", "photos", selected=photos)
            self.text(self.tr("Zmiana zdjęcia"), (28, 235), 18, self.palette.muted)
            for index, seconds in enumerate(PHOTO_INTERVALS):
                self.button((260 + index * 100, 223, 96, 44), f"{seconds} s", "photo_interval", seconds,
                            selected=photos and seconds == self.settings_draft["photo_interval"], enabled=photos)
            self.button((564, 223, 208, 44), "Losowa kolejność", "photo_shuffle",
                        selected=self.settings_draft["photo_shuffle"], enabled=photos)
            self.text(self.tr("Przejście między zdjęciami"), (28, 282), 18, self.palette.muted, 228)
            for index, (transition, label) in enumerate(zip(PHOTO_TRANSITIONS, ("Brak", "Przenikanie"))):
                self.button((260 + index * 258, 270, 254, 44), label, "photo_transition", transition,
                            selected=transition == self.settings_draft["photo_transition"], enabled=photos)
            brightness = (("day_percent", "Jasność obsługi w dzień", 317),
                          ("night_percent", "Jasność obsługi w nocy", 366))
        elif self.settings_page == 1:
            self.text(self.tr("Jasność wygaszacza"), (28, 104), 24)
            brightness = (("saver_day_percent", "W dzień", 166),
                          ("saver_night_percent", "W nocy", 236))
            self.button((28, 321, 248, 48), "Styl zegara", "clock_settings")
            self.wrapped_text(self.tr("Pora dnia według harmonogramu nocy. Pierwszy dotyk przywraca jasność obsługi."),
                              (298, 323), 16, 474, self.palette.muted)
        elif self.settings_page == 2:
            brightness = ()
            enabled = self.settings_draft["protection_enabled"]
            self.text(self.tr("Ochrona wyświetlacza"), (28, 104), 24)
            self.button((588, 92, 184, 48), "Włączona" if enabled else "Wyłączona",
                        "protection_enabled", selected=enabled)
            self.text(self.tr("Całkowite wygaszenie bez dotyku"), (28, 178), 20)
            for index, minutes in enumerate(BLANK_TIMEOUTS):
                self.button((28 + index * 150, 220, 144, 52), "Nigdy" if not minutes else f"{minutes} min",
                            "blank_after_minutes", minutes, selected=minutes == self.settings_draft["blank_after_minutes"],
                            enabled=enabled)
            self.wrapped_text(self.tr("Przesuwa obraz co minutę. Ekran może zgasnąć podczas pauzy lub po zatrzymaniu. Dotyk budzi ekran."),
                              (28, 300), 18, 744, self.palette.muted)
            self.text(self.tr("Ogranicza ryzyko powidoków; nie gwarantuje braku wypalenia."), (28, 362), 16, self.palette.muted, 744)
        elif self.settings_page == 3:
            brightness = ()
            self.text(self.tr("Układ stacji radiowych"), (28, 104), 24)
            descriptions = ('Lista · logo i nazwa', 'Kafelki · 6 stacji', 'Gęste kafelki · 12 stacji')
            for index, ((key, _, _, _), label) in enumerate(zip(STATION_LAYOUTS, descriptions)):
                self.button((28, 152 + index * 68, 744, 56), label, 'settings_station_layout', key,
                            selected=key == self.settings_draft['station_layout'])
            self.text(self.tr('Układ można też zmienić bezpośrednio na liście stacji.'), (28, 368), 18, self.palette.muted, 744)
        else:
            self.button((28, 104, 400, 56), "Uruchom ponownie Daytone", "restart_open")
            self.button((28, 176, 400, 56), "Połącz ponownie Wi-Fi", "wifi_reconnect_open")
            self.button((28, 414, 174, 56), "Anuluj", "settings_cancel")
            return
        for key, label, y in brightness:
            self.text(self.tr(label), (28, y + 12), 18, width=228)
            rect = self.pg.Rect(266, y, 350, 48)
            percent = self.settings_draft[key]
            left, right = rect.left + 12, rect.right - 12
            thumb = left + round((right - left) * (percent - 1) / 99)
            self.pg.draw.rect(self.canvas, self.palette.surface, (left, rect.centery - 3, right - left, 6), border_radius=3)
            if thumb > left:
                self.pg.draw.rect(self.canvas, self.palette.accent, (left, rect.centery - 3, thumb - left, 6), border_radius=3)
            self.pg.draw.circle(self.canvas, self.palette.accent, (thumb, rect.centery), 12)
            self.buttons.append((rect, "brightness_slider", key))
            self.text(f"{percent}%", (617, y + 12), 20, self.palette.accent)
            active = self.brightness_preview is not None and self.brightness_preview[0] == key
            self.button((674, y, 98, 48), "Trwa…" if active else "Podgląd", "brightness_preview", key,
                        selected=active)
        if self.settings_draft != self.settings_saved:
            self.text(self.tr("Niezapisane zmiany"), (28, 65), 16, self.palette.warning)
        if self.brightness_preview:
            self.text(self.tr("Tymczasowy podgląd · 5 s"), (284, 67), 16, self.palette.accent)
        error = self.settings_error or self.preview_error or preferences_error
        if error:
            self.status_panel((214, 414, 372, 56), error, self.palette.error)
        else:
            self.button((214, 414, 372, 56), "Motyw kolorystyczny", "theme_settings")
        self.button((28, 414, 174, 56), "Anuluj", "settings_cancel")
        self.button((598, 414, 174, 56), "Ponów" if self.settings_retry else "Zapisz", "settings_save",
                    selected=True, enabled=not self.settings_conflict and not (busy and self.settings_retry))

    def saver_position(self, size, tick, enabled):
        width, height = size
        center = ((800 - width) // 2, (480 - height) // 2)
        if not enabled:
            return center
        left, top, right, bottom = 24, 24, 800 - width - 24, 480 - height - 24
        positions = (center, (left, top), (right, bottom), (right, top), (left, bottom),
                     (left, center[1]), (right, center[1]), (center[0], top), (center[0], bottom))
        return positions[int(max(0, tick - self.passive_since) // 60) % len(positions)]

    def retro_clock(self, value, color):
        pg = self.pg
        digits = ("abcdef", "bc", "abdeg", "abcdg", "bcfg", "acdfg", "acdefg", "abc", "abcdefg", "abcdfg")
        segments = ((12, 0, 50, 10), (63, 11, 10, 45), (63, 64, 10, 45),
                    (12, 110, 50, 10), (1, 64, 10, 45), (1, 11, 10, 45), (12, 55, 50, 10))
        surface = pg.Surface((363, 120), pg.SRCALPHA)
        x = 0
        for digit in value:
            if digit == ":":
                for y in (40, 80):
                    pg.draw.circle(surface, color, (x + 10, y), 5)
                x += 25
            else:
                for name, (left, top, width, height) in zip("abcdefg", segments):
                    if name in digits[int(digit)]:
                        pg.draw.rect(surface, color, (x + left, top, width, height), border_radius=4)
                x += 84
        return surface

    def render_photo(self, state, tick, protected):
        ids = self.photo_album.ids()
        interval = self.preferences_document["photo_interval"]
        if self.preferences_document["photo_shuffle"]:
            photo_id = self.photo_shuffle.select(ids, tick, interval)
        else:
            self.photo_shuffle.reset()
            elapsed = max(0, tick - self.passive_since)
            photo_id = ids[int(elapsed // interval) % len(ids)] if ids else None
        if photo_id is None:
            self.photo_key = self.photo_surface = self.photo_fade = None
            return False

        key = (photo_id, protected)
        crossfade = self.preferences_document["photo_transition"] == "crossfade"
        if key != self.photo_key:
            previous = (self.photo_surface if crossfade and self.photo_key is not None
                        and self.photo_key[0] != photo_id and self.photo_key[1] == protected else None)
            self.photo_key = key
            try:
                frame = photo_frame(self.photo_album.path(photo_id), protected)
                self.photo_surface = self.pg.image.fromstring(frame.tobytes(), frame.size, "RGB").convert(self.canvas)
            except (OSError, self.pg.error):
                self.photo_surface = None
            self.photo_fade = (previous, tick) if previous is not None and self.photo_surface is not None else None
        elif not crossfade:
            self.photo_fade = None
        if self.photo_surface is None:
            return False

        width, height = self.canvas.get_size()
        # The protected bitmap extends past the screen so an 8 px shift cannot show a black edge.
        x, y = self.saver_position((width - 64, height - 64), tick, protected)
        dx, dy = x - 32, y - 32
        rect = self.photo_surface.get_rect(center=(width // 2 + dx, height // 2 + dy))
        self.canvas.blit(self.photo_surface, rect)
        if self.photo_fade is not None:
            previous, started = self.photo_fade
            remaining = 1 - (tick - started) / self.preferences_document["photo_transition_seconds"]
            if remaining > 0:
                # Blend the old frame over the opaque new one, never over black.
                previous.set_alpha(round(255 * remaining))
                self.canvas.blit(previous, rect)
            else:
                self.photo_fade = None
        if state["state"] == "playing":
            left, top = 16 + dx, height - 84 + dy
            self.canvas.blit(self.photo_caption, (left, top))
            title, artist = self.track_text(state)
            source = state["source"].upper()
            self.text(title, (left + 16, top + 8), 24, width=width - 64)
            self.text(" · ".join(filter(None, (source, artist))), (left + 16, top + 40), 18,
                      width=width - 64)
        return True

    def frame_interval(self):
        if self.photo_fade is not None:
            return 0.04
        return 0.5 if self.night or self.saver_active else 0.1

    def render_saver(self, state, now, tick, protected):
        if (self.photo_album is not None and self.preferences_document["saver_mode"] == "photos"
                and self.render_photo(state, tick, protected)):
            return
        if state["state"] == "playing":
            self.fullscreen(state, now, passive=True)
            if protected:
                composition = self.pg.transform.smoothscale(self.canvas.subsurface((0, 0, 800, 420)), (640, 336))
                self.canvas.fill((0, 0, 0))
                self.canvas.blit(composition, self.saver_position((640, 336), tick, True))
            return
        style = state["saver_appearance"]["style"]
        amber = self.night_period and state["saver_appearance"]["night_amber"]
        color = (135, 97, 76) if amber else self.palette.muted
        detail = (92, 66, 53) if amber else (120, 136, 140)
        value = now.strftime("%H:%M")
        clock = (self.retro_clock(value, color) if style == "retro"
                 else self.clock_surface(value, 116 if style == "classic" else 144, color))
        date = now.strftime("%d.%m.%Y")
        temperature = state["weather"].get("temperature_2m")
        if style == "weather" and type(temperature) in (int, float) and math.isfinite(temperature):
            date += f"   ·   {temperature:.0f}°C"
        caption = self.fonts[24 if style == "classic" else 22].render(date, True, detail)
        width, height = max(clock.get_width(), caption.get_width()), clock.get_height() + 16 + caption.get_height()
        x, y = self.saver_position((width, height), tick, protected)
        self.canvas.blit(clock, (x + (width - clock.get_width()) // 2, y))
        self.canvas.blit(caption, (x + (width - caption.get_width()) // 2, y + clock.get_height() + 16))

    def stations(self, state):
        if self.favorite_mode:
            self.text(self.tr("Oznacz stacje"), (300, 24), 16, self.palette.muted)
            self.button((414, 10, 62, 48), "✓", "favorite_mode", selected=True)
        else:
            self.button((300, 10, 112, 48), 'Gotowe' if self.reorder_mode else 'Kolejność',
                        'reorder_mode', selected=self.reorder_mode, enabled=not state['reorder_pending'])
            if not self.reorder_mode:
                self.button((418, 10, 58, 48), "☆", "favorite_mode")
        if self.reorder_mode:
            self.station_order(state)
            return
        self.button((28, 80, 122, 48), "Wszystkie", "favorite_filter", False, selected=not self.favorites_only)
        self.button((158, 80, 108, 48), "Ulubione", "favorite_filter", True, selected=self.favorites_only)
        for index, (key, label, _, _) in enumerate(STATION_LAYOUTS):
            self.button((274 + index * 124, 80, 116, 48), label, "station_layout", key,
                        selected=key == self.station_layout, enabled=not self.favorite_mode)
        self.button((708, 80, 64, 48), "Wróć", "stations")
        stations = state["stations"]
        if self.favorites_only:
            stations = [station for station in stations if station.get("favorite")]
        layout_key = "list" if self.favorite_mode else self.station_layout
        _, _, columns, rows = next(layout for layout in STATION_LAYOUTS if layout[0] == layout_key)
        capacity = columns * rows
        pages = max(1, (len(stations) + capacity - 1) // capacity)
        self.page = max(0, min(self.page, pages - 1))
        visible = stations[self.page * capacity:(self.page + 1) * capacity]
        if not self.favorite_mode and stations:
            self.station_page_context = (layout_key, self.favorites_only, self.page, state["stations_revision"],
                                         tuple(station["id"] for station in visible), pages)
        self.station_logos.request(s.get('cover', '') for s in visible)
        gap = 4 if columns == 1 else 12 if columns == 3 else 8
        width = (744 - (columns - 1) * 12) // columns
        height = (256 - (rows - 1) * gap) // rows
        for slot, station in enumerate(visible):
            rect = self.pg.Rect(28 + slot % columns * (width + 12),
                                140 + slot // columns * (height + gap), width, height)
            selected = state['source'] == 'radio' and station['id'] == state['station_id']
            playing = selected and state['state'] == 'playing'
            if self.favorite_mode:
                self.pg.draw.rect(self.canvas, self.palette.surface, rect, border_radius=10)
                self.text(station["name"], (rect.x + 16, rect.y + 11), 20, width=rect.width - 100)
                favorite = bool(station.get("favorite"))
                self.button((rect.right - 62, rect.y, 60, 48), "★" if favorite else "☆", "favorite",
                            (station["id"], not favorite, state["stations_revision"]),
                            selected=favorite, enabled=not state["favorite_pending"])
            else:
                self.station_card(rect, station, selected, playing)
        if not stations and self.favorites_only:
            self.text(self.tr("Brak ulubionych stacji."), (28, 180), 24, self.palette.muted, 744)
            self.button((28, 225, 248, 48), "Wróć do wszystkich", "favorite_filter", False)
        elif not stations:
            self.text(self.tr("Nie dodano jeszcze żadnej stacji."), (28, 180), 24, self.palette.muted, 744)
            self.text(self.tr("Dodaj je w panelu WWW."), (28, 220), 20, self.palette.muted, 744)
        if pages > 1:
            self.button((28, 414, 124, 48), "Wstecz", "page", -1, enabled=self.page > 0)
            self.button((648, 414, 124, 48), "Dalej", "page", 1, enabled=self.page < pages - 1)
        self.text(f"{self.page + 1} / {pages}", (374, 400), 16, self.palette.muted)

    def station_order(self, state):
        self.station_logos.request(())
        self.text(self.tr('Kolejność stacji'), (28, 86), 28)
        self.text(self.tr('Wybierz stację i przesuń ją strzałkami. Zmiany zapisują się od razu.'), (28, 118), 16, self.palette.muted, 660)
        self.button((708, 80, 64, 48), 'Wróć', 'reorder_mode', enabled=not state['reorder_pending'])
        records = state['stations']
        if self.reorder_pending_id and not state['reorder_pending']:
            index = next((i for i, s in enumerate(records) if s['id'] == self.reorder_pending_id), None)
            if index is not None:
                self.page = index // 5
            self.reorder_pending_id = None
        pages = max(1, (len(records) + 4) // 5)
        self.page = max(0, min(self.page, pages - 1))
        for slot, record in enumerate(records[self.page * 5:(self.page + 1) * 5]):
            index = self.page * 5 + slot
            y = 140 + slot * 52
            selected = record['id'] == self.reorder_selected
            self.button((28, y, 592, 48), f"{index + 1}. {record['name']}", 'reorder_select',
                        record['id'], selected=selected, enabled=not state['reorder_pending'])
            if selected:
                # Capture this render's permutation/revision, not a newer unseen list.
                ids = [s['id'] for s in records]
                for x, delta, label in ((632, -1, '↑'), (708, 1, '↓')):
                    self.button((x, y, 64, 48), label, 'reorder_move',
                                (record['id'], delta, ids, state['stations_revision']),
                                enabled=not state['reorder_pending'] and 0 <= index + delta < len(records))
        if not records:
            self.text(self.tr('Nie dodano jeszcze żadnej stacji.'), (28, 180), 24, self.palette.muted, 744)
        if pages > 1:
            self.button((28, 414, 124, 48), 'Wstecz', 'page', -1,
                        enabled=self.page > 0 and not state['reorder_pending'])
            self.button((648, 414, 124, 48), 'Dalej', 'page', 1,
                        enabled=self.page < pages - 1 and not state['reorder_pending'])
        self.text(f'{self.page + 1} / {pages}', (374, 400), 16, self.palette.muted)

    def station_card(self, rect, station, selected, playing):
        pg = self.pg
        pg.draw.rect(self.canvas, self.palette.surface, rect, border_radius=10)
        if selected:
            pg.draw.rect(self.canvas, self.palette.accent if playing else self.palette.muted, rect, width=2, border_radius=10)
        self.buttons.append((rect, 'station', station['id']))
        if self.station_layout == 'list':
            logo = pg.Rect(rect.x + 8, rect.y + 6, 36, 36)
            self.text(station['name'], (rect.x + 58, rect.y + 12), 20, self.palette.text, rect.width - 160)
            if selected:
                self.text(self.tr('GRA' if playing else 'WYBRANA'), (rect.right - 98, rect.y + 17), 16,
                          self.palette.accent if playing else self.palette.muted, 90)
        else:
            size = 60 if self.station_layout == 'tiles' else 32
            logo = pg.Rect(rect.centerx - size // 2, rect.y + 8, size, size)
            font = 18 if self.station_layout == 'tiles' else 16
            self.wrapped_text(station['name'], (rect.x + 12, logo.bottom + 4), font,
                              rect.width - 24, lines=2 if self.station_layout == 'tiles' else 1)
            if selected:
                for index, bar in enumerate((6, 14, 10) if playing else (2, 2, 2)):
                    pg.draw.rect(self.canvas, self.palette.accent if playing else self.palette.muted,
                                 (rect.right - 26 + index * 5, rect.y + 22 - bar, 3, bar))
        pg.draw.rect(self.canvas, self.palette.background, logo, border_radius=6)
        url = station.get('cover', '')
        raw = self.station_logos.get(url)
        surface = None
        if raw:
            key = (url, logo.width)
            surface = self.logo_surfaces.get(key)
            if surface is None:
                size, pixels = raw
                original = pg.image.fromstring(pixels, size, 'RGBA')
                scale = min(logo.width / size[0], logo.height / size[1])
                surface = pg.transform.smoothscale(original,
                          (max(1, round(size[0] * scale)), max(1, round(size[1] * scale))))
                self.logo_surfaces[key] = surface
                while len(self.logo_surfaces) > MAX_LOGOS:
                    self.logo_surfaces.popitem(last=False)
            self.logo_surfaces.move_to_end(key)
        if surface:
            self.canvas.blit(surface, surface.get_rect(center=logo.center))
        else:
            initials = ''.join(word[0] for word in station['name'].split()[:2]).upper()
            label = self.fonts[16].render(self.fit_text(initials, 16, logo.width - 4), True, self.palette.accent)
            self.canvas.blit(label, label.get_rect(center=logo.center))

    def station_capacity(self):
        if self.reorder_mode:
            return 5
        return next(columns * rows for key, _, columns, rows in STATION_LAYOUTS if key == self.station_layout)

    def wifi_indicator(self, state, center=(230, 34)):
        status = state.get('wifi', {'state': 'unknown', 'signal': None})
        connected = status['state'] == 'connected'
        signal = status.get('signal')
        level = 0 if signal is None else 1 + (signal >= 34) + (signal >= 67)
        color = self.palette.accent if connected and (signal is None or signal >= 34) else self.palette.warning
        x, y = center
        for index, radius in enumerate((8, 14, 20)):
            self.pg.draw.arc(self.canvas, color if connected and index < level else self.palette.outline,
                             (x - radius, y + 8 - radius, radius * 2, radius * 2),
                             math.pi / 4, math.pi * 3 / 4, 3)
        self.pg.draw.circle(self.canvas, color if connected else self.palette.muted, (x, y + 8), 3)
        if status['state'] == 'disconnected':
            self.pg.draw.line(self.canvas, self.palette.warning, (x - 16, y - 14), (x + 16, y + 12), 3)
        elif status['state'] == 'unknown' or signal is None:
            self.text('?', (x + 20, y - 9), 16, self.palette.muted)

    def show_station_page(self):
        state = self.player.snapshot()
        index = next((i for i, station in enumerate(state['stations'])
                      if station['id'] == state['station_id']), 0)
        self.page = index // self.station_capacity()

    def weather_icon(self, description, center):
        draw = self.pg.draw
        x, y = center
        if description == "Bezchmurnie":
            draw.circle(self.canvas, self.palette.warning, center, 10, 2)
            for dx, dy in ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1),
                           (0, -1), (1, -1)):
                draw.line(self.canvas, self.palette.warning, (x + dx * 13, y + dy * 13),
                          (x + dx * 17, y + dy * 17), 2)
        elif description == "Pogoda":
            draw.circle(self.canvas, self.palette.muted, center, 20, 2)
            draw.line(self.canvas, self.palette.muted, (x - 7, y), (x + 7, y), 2)
        elif description == "Mgła":
            for dy in (-9, 0, 9):
                draw.line(self.canvas, self.palette.muted, (x - 18, y + dy), (x + 18, y + dy), 2)
        else:
            for dx, dy, radius in ((-12, 0, 9), (-3, -7, 13), (10, -2, 10), (15, 2, 7)):
                draw.circle(self.canvas, self.palette.muted, (x + dx, y + dy), radius)
            draw.rect(self.canvas, self.palette.muted, (x - 12, y - 2, 28, 11))
            if description in ("Deszcz", "Mżawka"):
                for dx in (-10, 0, 10):
                    draw.line(self.canvas, self.palette.accent, (x + dx, y + 13), (x + dx - 3, y + 19), 2)
            elif description == "Śnieg":
                for dx, dy in ((-10, 15), (0, 19), (10, 15)):
                    draw.circle(self.canvas, self.palette.text, (x + dx, y + dy), 2)
            elif description == "Burza":
                draw.lines(self.canvas, self.palette.warning, False, ((x + 2, y + 10), (x - 3, y + 17),
                                                       (x + 3, y + 17), (x - 2, y + 23)), 2)

    def dashboard_weather(self, weather):
        city = self.cfg["weather"]["city"]
        stale = bool(weather) and time.time() - weather.get("fetched_at", 0) > self.cfg["weather"]["interval"] * 2
        if weather:
            stamp = datetime.fromtimestamp(weather.get("fetched_at", 0), ZoneInfo(self.cfg["timezone"]))

        details = (24, 330, 240, 48)
        if self.weather_details:
            self.wrapped_text(city, (24, 219), 16, 240, self.palette.accent)
            if weather:
                self.text(f'{self.tr("Odcz.")} {weather["apparent_temperature"]:.0f}° · '
                          f'{self.tr("Wiatr")} {weather["wind_speed_10m"]:.0f} km/h',
                          (24, 263), 16)
                label = "!  Nieaktualne · " if stale else "Aktualizacja: "
                self.text(self.tr(label) + stamp.strftime("%d.%m %H:%M"), (24, 284), 16, self.palette.warning if stale else self.palette.muted)
            else:
                self.text(self.tr("Pogoda niedostępna"), (24, 269), 18)
                self.weather_icon("Pogoda", (239, 275))
            self.text(self.tr("Dane: Open-Meteo.com"), (24, 305), 16, self.palette.muted)
            self.button(details, "Wróć", "weather")
            return

        self.text(city, (24, 219), 16, self.palette.accent, 240)
        description = weather_description(weather["weather_code"]) if weather else "Pogoda"
        self.weather_icon(description, (239, 263))
        if weather:
            self.text(f'{weather["temperature_2m"]:.0f}°', (24, 237), 44)
            self.text(self.tr(description), (24, 287), 18, self.palette.muted)
            if stale:
                self.text(self.tr("Aktualizacja: ") + stamp.strftime("%d.%m %H:%M"), (24, 308), 16, self.palette.warning)
        else:
            self.text(self.tr("Pogoda niedostępna"), (24, 253), 18, self.palette.muted, 188)
        self.button(details, "!  Nieaktualna pogoda" if stale else "Szczegóły pogody", "weather")
        if stale:
            self.pg.draw.rect(self.canvas, self.palette.warning, details, width=2, border_radius=12)

    def dashboard(self, state, now, compact=False):
        pg = self.pg
        self.canvas.blit(self.clock_surface(now.strftime("%H:%M"), 80), (24, 80))
        weekdays, months = ((ENGLISH_WEEKDAYS, ENGLISH_MONTHS)
                            if self.language["language"] == "en" else (WEEKDAYS, MONTHS))
        date = f"{weekdays[now.weekday()]}, {now.day} {months[now.month - 1]}"
        self.wrapped_text(date, (24, 172), 18, 240)
        self.dashboard_weather(state["weather"])
        pg.draw.line(self.canvas, self.palette.divider, (276, 80), (276, 376))
        self.button((296, 80, 234, 48), "RADIO", "stations", selected=state["source"] == "radio")
        self.button((542, 80, 234, 48), "SPOTIFY", "spotify", selected=state["source"] == "spotify")
        cover = pg.Rect((296, 144, 168, 168) if compact else DASHBOARD_COVER)
        self.cover(cover, self.art_compact if compact else self.art_thumbnail)
        self.buttons.append((cover, "fullscreen", None))
        # A visible affordance makes the cover's touch action discoverable.
        badge = pg.Rect(cover.right - 48, cover.bottom - 48, 48, 48)
        pg.draw.rect(self.canvas, self.palette.surface, badge, border_radius=8)
        for x, y, sx, sy in ((badge.left + 10, badge.top + 10, 1, 1),
                             (badge.right - 10, badge.top + 10, -1, 1),
                             (badge.left + 10, badge.bottom - 10, 1, -1),
                             (badge.right - 10, badge.bottom - 10, -1, -1)):
            pg.draw.lines(self.canvas, self.palette.text, False, ((x, y + sy * 8), (x, y), (x + sx * 8, y)), 2)
        title, artist = self.track_text(state)
        x = cover.right + 16
        self.wrapped_text(title, (x, 145 if compact else 156), 28, 776 - x)
        self.wrapped_text(artist, (x, 216 if compact else 233), 20, 776 - x, self.palette.muted)
        if state["source"] == "radio":
            self.button((x, 268 if compact else 304, 776 - x, 48), "Wybierz stację", "stations")

    def render(self, now=None):
        pg = self.pg
        now = now or datetime.now(ZoneInfo(self.cfg["timezone"]))
        state = self.player.snapshot()
        language = state["touchscreen_language"]
        if language["revision"] > self.language["revision"]:
            self.language = language
        if state["color_theme"]["revision"] >= self.color_theme["revision"]:
            self.color_theme = state["color_theme"]
        document = state["display_settings"]
        if document["revision"] < self.preferences_document["revision"]:
            document = self.preferences_document
        if document != self.preferences_document:
            if document["saver_mode"] != self.preferences_document["saver_mode"]:
                self.photo_shuffle.reset()
            self.preferences_document = document
            self.display_settings = {k: document[k] for k in ("saver_enabled", "saver_seconds")}
            self.night_override = {"auto": None, "on": True, "off": False}[document["night_mode"]]
        if document['station_layout'] != self.station_layout:
            first = self.page * self.station_capacity()
            self.station_layout = document['station_layout']
            self.page = first // self.station_capacity()
        # Apply persisted night mode at first render too.
        if self.last_playback is None:
            self.night_override = {"auto": None, "on": True, "off": False}[document["night_mode"]]
        tick = time.monotonic()
        playback = (state["source"], state["state"])
        if self.last_playback is None:
            self.last_touch = tick
        if self.blank_since is None:
            self.blank_since = tick
        # A fresh start/stop restarts the blanking countdown from now, so a long
        # session does not instantly blank the moment playback pauses.
        if self.last_playback and self.last_playback[1] != playback[1] and (
                self.last_playback[1] == "playing" or playback[1] == "playing"):
            self.blank_since = tick
        self.last_playback = playback
        blocked = (state["error"] or state["station_play_error"] or state["poll_error"] or state["stations_error"]
                   or state["preferences_error"] or state["busy"] or state["audio_pending"]
                   or state["stations_pending"] or self.settings_open or self.station_list or self.more_open)
        if blocked:
            self.last_touch = tick
            self.blank_since = tick
        self.saver_active = bool(not blocked and self.display_settings["saver_enabled"]
                                 and tick - self.last_touch >= self.display_settings["saver_seconds"]
                                 and tick >= self.wake_until)
        raw = state["art"]
        if raw != self.last_art:
            self.refresh_art(raw, state["art_color"])
        scheduled = is_night(now, document["night_start"], document["night_end"])
        desired = scheduled if self.night_override is None else self.night_override
        self.night_period = desired
        self.night = bool(desired and not blocked and tick >= self.wake_until)
        passive = self.night or self.saver_active
        if passive and self.passive_since is None:
            self.passive_since = tick
            self.photo_shuffle.reset()
        elif not passive:
            self.passive_since = None
        self.screen_blank = bool(passive and document["protection_enabled"]
                                 and document["blank_after_minutes"]
                                 and state["state"] != "playing"
                                 and tick - self.blank_since >= document["blank_after_minutes"] * 60)
        if not passive or self.screen_blank or document["saver_mode"] != "photos":
            self.photo_key = self.photo_surface = self.photo_fade = None
        if self.screen_blank:
            brightness = 0
        elif passive:
            brightness = document["saver_night_percent" if desired else "saver_day_percent"]
        else:
            brightness = document["night_percent" if desired and tick >= self.wake_until else "day_percent"]
        if self.brightness_preview:
            key, percent, deadline = self.brightness_preview
            if not self.settings_open or tick >= deadline:
                self.brightness_preview = None
            elif not self.player.demo:
                try:
                    if not self.backlight.set_night(self.night, percent):
                        raise OSError("Backlight unavailable")
                    brightness = percent
                except (OSError, ValueError):
                    self.brightness_preview = None
                    self.preview_error = "Nie udało się włączyć podglądu jasności."
        try:
            self.backlight.set_night(self.night, brightness)
        except (OSError, ValueError):
            if not self.backlight_failed:
                logging.warning("Backlight unavailable; check brightness path and permissions")
                self.backlight_failed = True
        theme = self.theme_draft or self.color_theme
        self.palette = DARK if passive else PALETTES[theme["theme"]]
        if (self.full_player and self.palette is DARK and self.full_player_background is not None
                and not (passive or self.settings_open or self.more_open)):
            self.canvas.blit(self.full_player_background, (0, 0))
        else:
            self.canvas.fill((0, 0, 0) if passive else self.palette.background)
        self.buttons = []
        self.station_page_context = None
        if passive:
            self.station_logos.request(())
            if not self.screen_blank:
                self.render_saver(state, now, tick, document["protection_enabled"])
            self.present()
            return
        busy = state["busy"] or state["audio_pending"] or state["stations_pending"]
        if self.settings_open:
            self.station_logos.request(())
            if self.service_action:
                restart = self.service_action == 'restart'
                title = "Uruchom ponownie Daytone" if restart else "Połącz ponownie Wi-Fi"
                note = ("Ekran uruchomi się ponownie. Panel WWW bez adresu sieciowego może pozostać niedostępny."
                        if restart else "Najpierw zapiszemy stan sieci w dzienniku. Wi-Fi na chwilę się rozłączy; panel WWW nie jest potrzebny.")
                self.text(self.tr(title), (28, 28), 28)
                self.wrapped_text(self.tr(note), (28, 112), 24, 744)
                if restart and self.settings_draft != self.settings_saved:
                    self.text(self.tr("Niezapisane zmiany zostaną odrzucone."), (28, 192), 20, self.palette.warning)
                if self.service_deadline is not None and tick >= self.service_deadline:
                    self.service_deadline = None
                    self.service_done = False
                    self.service_message = "Ekran nadal działa. Sprawdź restart w konsoli lokalnej."
                if self.service_job and self.service_job.is_alive():
                    self.text(self.tr("Trwa zlecanie restartu…" if restart else "Trwa ponowne łączenie Wi-Fi…"), (28, 260), 22)
                elif self.service_deadline is not None:
                    self.text(self.tr("Zlecono restart ekranu…"), (28, 260), 22)
                else:
                    if self.service_message:
                        self.wrapped_text(self.tr(self.service_message), (28, 260), 22, 744,
                                          self.palette.text if self.service_done else self.palette.error)
                    self.button((28, 414, 174, 56), "Gotowe" if self.service_done else "Anuluj", "restart_cancel")
                    if not self.service_done:
                        self.button((376, 414, 396, 56), "Uruchom ponownie" if restart else title,
                                    'restart_confirm' if restart else 'wifi_reconnect_confirm', selected=True)
                self.present()
                return
            if self.theme_draft is not None:
                self.display_theme_preferences(state["color_theme_error"])
            elif self.clock_draft is None:
                self.display_preferences(state["preferences_error"], busy)
            else:
                self.display_clock_preferences(state)
            self.wifi_indicator(state, (284, 40))
            self.present()
            return
        if self.more_open:
            self.draw_more_menu(state)
            self.wifi_indicator(state, (740, 40))
            self.present()
            return
        playback_busy = state["busy"] or (state["audio_pending"] and not state["quiet_audio_pending"])
        notice = self.playback_notice(state, tick, playback_busy)
        if not self.full_player and (not notice or notice[1] == self.palette.muted):
            if state["stations_error"]:
                notice = state["stations_error"], self.palette.error, ("retry_stations", None)
            elif self.settings_error:
                notice = self.settings_error, self.palette.error, None
        self.wifi_indicator(state)
        if self.full_player:
            self.fullscreen(state, now)
        else:
            self.text("D A Y T O N E", (28, 18), 20, self.palette.accent)
            self.button((492, 10, 144, 48), "Ekran", "settings")
            mode = "Auto" if self.night_override is None else "Wł." if self.night_override else "Wył."
            self.button((648, 10, 124, 48), mode, "night")
            self._draw_header_icons()
            pg.draw.line(self.canvas, self.palette.divider, (28, 68), (772, 68))
            if self.station_list:
                self.stations(state)
            else:
                self.dashboard(state, now, compact=bool(notice))
        if self.station_list and not self.full_player:
            if self.reorder_mode and state["reorder_pending"]:
                self.status_panel((156, 414, 488, 56), "Zapisywanie kolejności…", self.palette.muted)
            elif self.reorder_mode and state["reorder_error"]:
                self.status_panel((156, 414, 488, 56), state["reorder_error"], self.palette.error)
            elif state["favorite_error"]:
                self.status_panel((156, 414, 488, 56), state["favorite_error"], self.palette.error)
            elif state["stations_error"]:
                self.status_panel((156, 414, 488, 56), state["stations_error"], self.palette.error,
                                  ("retry_stations", None), busy or state["reorder_pending"])
            elif notice and (notice[1] == self.palette.error or busy):
                self.status_panel((156, 414, 488, 56), *notice, busy=busy)
            self.present()
            return
        self.station_logos.request(())
        if self.full_player:
            self.draw_progress(state, tick, 376, 291, 396)
        elif notice:
            self.draw_progress(state, tick, 480, 278, 296)
        else:
            self.draw_progress(state, tick, 512, 294, 264)
        self.transport_source = state["source"]
        available = {action for action in TRANSPORT_ACTIONS
                     if not playback_busy and not state["stations_pending"] and transport_allowed(state, action, tick)}
        self.button((24, 388, 80, 72), "|<", "previous", enabled="previous" in available)
        self.button((136, 388, 80, 72), "PAUZA" if state["state"] == "playing" and state["source"] == "spotify"
                    else "STOP" if state["state"] == "playing" else "GRAJ", "toggle", selected=True, enabled="toggle" in available)
        self.button((248, 388, 80, 72), ">|", "next", enabled="next" in available)
        self.button((344, 400, 88, 48), "Więcej", "more")
        self.button((448, 392, 56, 56), "−", "volume", -5, enabled="volume" in available)
        volume = self.fonts[20].render(f'{state["volume"]}%', True, self.palette.text)
        self.canvas.blit(volume, volume.get_rect(center=(612, 420)))
        self.button((720, 392, 56, 56), "+", "volume", 5, enabled="volume" in available)
        if notice:
            rect = (368, 322, 404, 54) if self.full_player else (296, 322, 480, 54)
            self.status_panel(rect, *notice, busy=busy)
        self.present()

    def present(self):
        if self.seek_drag:
            _, rect, identity, _ = self.seek_drag
            if (rect, "seek", identity) not in self.buttons:
                self.seek_drag = None
        if self.output:
            self.output.present(self.canvas)
            return
        if self.screen.get_size() == (800, 480):
            self.screen.blit(self.canvas, (0, 0))
        else:
            self.screen.blit(self.pg.transform.scale(self.canvas, self.screen.get_size()), (0, 0))
        self.pg.display.flip()

    @staticmethod
    def seek_target(rect, identity, x):
        duration = identity[-1]
        fraction = max(0, min(1, (x - rect.x) / (rect.width - 1)))
        return (*identity, min(duration - 1, round(fraction * duration)))

    def set_brightness_draft(self, rect, key, x):
        fraction = max(0, min(1, (x - rect.left - 12) / (rect.width - 24)))
        self.settings_draft[key] = 1 + round(99 * fraction)

    def station_at(self, position):
        return next((identifier for rect, action, identifier in self.buttons
                     if action == "station" and rect.collidepoint(position)), None)

    def track_station_gesture(self, phase, position, pointer_id):
        gesture = self.station_gesture
        if gesture.pointer_id != pointer_id or phase not in ("move", "up"):
            return
        dx, dy = position[0] - gesture.origin[0], position[1] - gesture.origin[1]
        gesture.moved |= dx * dx + dy * dy > 12 * 12
        gesture.outside |= not self.pg.Rect(STATION_LIST_AREA).collidepoint(position)
        if phase != "up":
            return
        self.station_gesture = None
        if (self.station_page_context != gesture.page_context
                or self.page != gesture.page_context[2]
                or self.player.snapshot()["stations_revision"] != gesture.page_context[3]
                or gesture.outside):
            return
        elapsed = time.monotonic() - gesture.started
        if not gesture.moved:
            if elapsed <= 0.700 and gesture.station_id is not None and self.station_at(position) == gesture.station_id:
                self.touch(position)
            return
        if 0.080 <= elapsed <= 0.700 and abs(dx) >= 60 and abs(dx) >= 1.5 * abs(dy):
            direction = -1 if dx > 0 else 1
            if any(action == "page" and delta == direction for _, action, delta in self.buttons):
                self.page += direction
                self.station_page_context = None
                self.buttons = []

    def pointer(self, phase, position=None, pointer_id=None):
        if phase == "cancel":
            self.seek_drag = self.brightness_drag = self.station_gesture = None
        elif self.station_gesture:
            self.track_station_gesture(phase, position, pointer_id)
        elif self.brightness_drag:
            owner, rect, key = self.brightness_drag
            if owner == pointer_id and phase in ("move", "up"):
                if self.settings_open:
                    self.set_brightness_draft(rect, key, position[0])
                if phase == "up":
                    self.brightness_drag = None
        elif phase == "down":
            if self.seek_drag is not None:
                return
            if self.station_page_context and self.pg.Rect(STATION_LIST_AREA).collidepoint(position):
                self.station_gesture = StationGesture(pointer_id, position, time.monotonic(),
                                                      self.station_page_context, self.station_at(position))
            else:
                self.touch(position, pointer_id=pointer_id)
        elif self.seek_drag and self.seek_drag[0] == pointer_id:
            _, rect, identity, _ = self.seek_drag
            if phase == "move":
                self.last_touch = time.monotonic()
                self.seek_drag = (pointer_id, rect, identity, position[0])
            elif phase == "up":
                self.seek_drag = None
                live = self.player.snapshot()
                if ((rect, "seek", identity) in self.buttons
                        and not (live["busy"] or live["audio_pending"] or live["stations_pending"])
                        and transport_allowed(live, "seek", time.monotonic())
                        and self.player.seek_position(live["playback_progress"], (*identity, 0)) is not None):
                    self.player.submit("seek", self.seek_target(rect, identity, position[0]))

    def run_service_action(self, action):
        self.service_message = request_service_action(action)
        self.service_done = not self.service_message
        if self.service_done:
            if action == 'restart':
                self.service_deadline = time.monotonic() + 30
            else:
                self.service_message = "Profil Wi-Fi aktywowany. Dostęp do internetu nie został sprawdzony."

    def touch(self, position, *, pointer_id=None):
        tick = time.monotonic()
        self.last_touch = tick
        self.blank_since = tick
        if self.night_period:
            self.wake_until = tick + self.cfg["night"]["wake_seconds"]
        if self.night or self.saver_active or self.screen_blank:
            if self.player.snapshot()["state"] == "playing":
                self.full_player = True
            self.night = False
            self.saver_active = False
            self.screen_blank = False
            self.passive_since = None
            return  # Waking touch never also activates a control.
        for rect, action, value in self.buttons:
            if rect.collidepoint(position):
                if action == "night":
                    mode = {None: "on", True: "off", False: "auto"}[self.night_override]
                    if self.save_preferences({"night_mode": mode}, self.preferences_document["revision"]):
                        self.night_override = {"auto": None, "on": True, "off": False}[mode]
                        self.wake_until = 0
                elif action == "page":
                    self.page += value
                elif action == "stations":
                    self.station_list = not self.station_list
                    self.favorite_mode = False
                    self.favorites_only = False
                    self.player.update(favorite_error="")
                    if self.station_list:
                        self.show_station_page()
                elif action == "favorite_filter":
                    self.favorites_only = value
                    self.page = 0
                    self.buttons = []
                elif action == "favorite_mode":
                    self.favorite_mode = not self.favorite_mode
                    if self.favorite_mode:
                        self.favorites_only = False
                    self.page = 0
                    self.player.update(favorite_error="")
                    self.buttons = []
                elif action == "favorite":
                    self.player.submit(action, value)
                elif action == 'reorder_mode':
                    if not self.player.snapshot()['reorder_pending']:
                        self.reorder_mode = not self.reorder_mode
                        self.player.update(reorder_error='')
                        self.reorder_selected = None
                        self.show_station_page()
                elif action == 'reorder_select':
                    if not self.player.snapshot()['reorder_pending']:
                        self.reorder_selected = value
                elif action == 'reorder_move':
                    if not self.player.snapshot()['reorder_pending']:
                        identifier, delta, identifiers, revision = value
                        identifiers = list(identifiers)
                        index = identifiers.index(identifier)
                        target = index + delta
                        if 0 <= target < len(identifiers):
                            identifiers[index], identifiers[target] = identifiers[target], identifiers[index]
                            self.reorder_pending_id = identifier
                            self.player.submit('reorder', (identifiers, revision))
                elif action == "station_layout":
                    if value != self.station_layout:
                        self.save_preferences({'station_layout': value}, self.preferences_document['revision'])
                elif action in ("retry_station", "retry_stations"):
                    self.buttons = [(r, a, v) for r, a, v in self.buttons if a != action]
                    self.player.submit(action, value)
                elif action == "weather":
                    self.weather_details = not self.weather_details
                elif action == "fullscreen":
                    self.full_player = not self.full_player
                    self.buttons = []
                elif action == "settings":
                    self.settings_draft = dict(self.preferences_document)
                    self.settings_saved = dict(self.settings_draft)
                    self.settings_error = ""
                    self.settings_retry = self.settings_conflict = False
                    self.settings_open = True
                    self.settings_page = 0
                    self.settings_revision = self.preferences_document["revision"]
                elif action == "theme_settings":
                    self.brightness_preview = None
                    self.theme_draft = dict(self.color_theme)
                    self.theme_error = ""
                    self.buttons = []
                elif action == "theme_select":
                    self.theme_draft["theme"] = value
                elif action == "theme_cancel":
                    self.theme_draft = None
                    self.buttons = []
                elif action == "theme_save":
                    self.save_color_theme()
                elif action == "clock_settings":
                    self.brightness_preview = None
                    self.clock_error = ""
                    self.clock_draft = dict(self.player.snapshot()["saver_appearance"])
                    self.buttons = []
                elif action == "clock_style":
                    self.clock_draft["style"] = value
                elif action == "clock_amber":
                    self.clock_draft["night_amber"] = not self.clock_draft["night_amber"]
                elif action == "clock_cancel":
                    self.clock_draft = None
                    self.buttons = []
                elif action == "clock_save":
                    self.save_clock_preferences()
                elif action == "settings_page":
                    self.brightness_preview = None
                    self.preview_error = ""
                    self.settings_page = value
                elif action in ("restart_open", "wifi_reconnect_open") and not self.player.demo:
                    self.service_action = 'restart' if action == 'restart_open' else 'wifi'
                    self.service_message = ""
                    self.service_done = False
                    self.buttons = []
                elif action == "restart_cancel":
                    self.service_action = None
                    self.buttons = []
                elif (not self.player.demo and self.service_action and
                      action == ('restart_confirm' if self.service_action == 'restart' else 'wifi_reconnect_confirm')):
                    self.buttons = []
                    self.service_job = threading.Thread(target=self.run_service_action, args=(self.service_action,), daemon=True)
                    self.service_job.start()
                elif action == "settings_station_layout":
                    self.settings_draft['station_layout'] = value
                elif action == "protection_enabled":
                    self.settings_draft["protection_enabled"] = not self.settings_draft["protection_enabled"]
                elif action == "blank_after_minutes":
                    self.settings_draft["blank_after_minutes"] = value
                elif action in ("saver_enabled", "photo_shuffle"):
                    self.settings_draft[action] = not self.settings_draft[action]
                elif action in ("saver_seconds", "saver_mode", "photo_interval", "photo_transition"):
                    self.settings_draft[action] = value
                elif action == "brightness_slider":
                    self.set_brightness_draft(rect, value, position[0])
                    if pointer_id is not None:
                        self.brightness_drag = (pointer_id, rect, value)
                elif action == "brightness_preview":
                    self.preview_error = ""
                    self.brightness_preview = (value, self.settings_draft[value], tick + 5)
                elif action == "settings_cancel":
                    self.brightness_drag = self.brightness_preview = None
                    self.preview_error = ""
                    self.settings_draft = dict(self.settings_saved)
                    self.settings_open = False
                    self.settings_error = ""
                    self.settings_retry = self.settings_conflict = False
                elif action == "settings_save":
                    if not self.settings_open or self.settings_conflict:
                        break
                    if self.settings_retry:
                        state = self.player.snapshot()
                        if state["busy"] or state["audio_pending"] or state["stations_pending"]:
                            break
                    self.brightness_preview = None
                    self.preview_error = ""
                    self.buttons = [(r, a, v) for r, a, v in self.buttons if a != "settings_save"]
                    if self.save_preferences({k: v for k, v in self.settings_draft.items() if k != "revision"}, self.settings_revision):
                        self.display_settings = {k: self.settings_draft[k] for k in ("saver_enabled", "saver_seconds")}
                        self.settings_open = False
                        self.saver_active = False
                else:
                    if action == "more":
                        self.language_error = ""
                        self.more_open = True
                    elif action == "touchscreen_language":
                        self.save_touchscreen_language(value)
                    elif action == "more_cancel":
                        self.more_open = False
                    else:
                        if action in AUDIO_ACTIONS:
                            live = self.player.snapshot()
                            if (live["busy"] or live["audio_pending"] or live["stations_pending"]
                                    or (action in TRANSPORT_ACTIONS and live["source"] != self.transport_source)
                                    or not transport_allowed(live, action, tick)):
                                break  # Playback or capabilities can change between render and touch.
                        if action == "seek":
                            if self.player.seek_position(live["playback_progress"], (*value, 0)) is None:
                                break
                            if pointer_id is not None:
                                self.seek_drag = (pointer_id, rect, value, position[0])
                                break
                            value = self.seek_target(rect, value, position[0])
                        if action == "station":
                            self.station_list = False
                        if action == 'stop':
                            self.more_open = False
                        self.player.submit(action, value)
                break

    def save_touchscreen_language(self, language):
        self.language_error = ""
        if language == self.language["language"]:
            return
        revision = self.language["revision"]
        try:
            if self.player.demo:
                self.language = dict(language=language, revision=revision + 1)
            else:
                self.language = self.player.touchscreen_language_store.save({"language": language}, revision)
        except PreferencesConflict:
            self.language_error = "Zmieniono język w panelu. Wybierz ponownie."
        except (OSError, ValueError):
            self.language_error = "Nie zapisano języka. Spróbuj ponownie."

    def save_color_theme(self):
        revision = self.theme_draft["revision"]
        theme = self.theme_draft["theme"]
        try:
            if self.player.demo:
                document = dict(theme=theme, revision=revision + 1)
            else:
                document = self.player.color_theme_store.save({"theme": theme}, revision)
        except PreferencesConflict:
            self.theme_error = "Motyw zmieniono w panelu. Otwórz ponownie."
        except (OSError, ValueError):
            self.theme_error = "Nie zapisano motywu. Spróbuj ponownie."
        else:
            self.color_theme = document
            self.player.update(color_theme=document, color_theme_error="")
            self.theme_draft = None
            self.buttons = []

    def save_clock_preferences(self):
        fields = dict(self.clock_draft)
        revision = fields.pop("revision")
        try:
            if self.player.demo:
                document = dict(fields, revision=revision + 1)
            else:
                document = self.player.saver_appearance_store.save(fields, revision)
        except PreferencesConflict:
            self.clock_error = "Zmieniono styl w panelu. Otwórz ponownie."
        except (OSError, ValueError):
            self.clock_error = "Nie zapisano wyglądu zegara."
        else:
            self.player.update(saver_appearance=document, saver_appearance_error="")
            self.clock_draft = None
            self.buttons = []

    def save_preferences(self, fields, revision):
        try:
            if self.settings_path is None:
                document = dict(self.preferences_document, **fields, revision=revision + 1)
            else:
                document = Preferences(self.settings_path, self.cfg,
                                       legacy_path=Path(self.cfg["state_dir"]) / "display.json").save(fields, revision)
        except PreferencesConflict:
            self.settings_error = "Ustawienia zmieniono w panelu. Otwórz je ponownie."
            self.settings_retry = False
            self.settings_conflict = True
        except OSError:
            self.settings_error = "Nie zapisano ustawień."
            self.settings_retry = self.settings_open
        except ValueError:
            self.settings_error = "Ustawienia są nieprawidłowe. Sprawdź wartości."
            self.settings_retry = False
        else:
            self.preferences_document = document
            self.player.update(display_settings=document)
            self.settings_error = ""
            self.settings_retry = self.settings_conflict = False
            return True
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="/etc/kadius/clock.json")
    parser.add_argument("--demo", action="store_true", help="No network, audio or systemd operations")
    parser.add_argument("--windowed", action="store_true")
    parser.add_argument("--display", choices=("sdl", "framebuffer"), default=os.environ.get("KADIUS_DISPLAY", "sdl"))
    parser.add_argument("--frames", type=int, default=0, help="Exit after N frames; smoke tests")
    parser.add_argument("--screenshot", help="Save final frame to PNG")
    args = parser.parse_args()
    if args.display == "framebuffer":
        if args.demo:
            parser.error("Use --display sdl for a demo without hardware access")
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    cfg = load_config(args.config)
    if args.demo:
        cfg["backlight"]["path"] = ""  # Demo must never change hardware.
    player = Player(cfg, demo=args.demo)
    ui = UI(cfg, player, args.windowed, framebuffer=args.display == "framebuffer")
    running = True

    def stop(*_):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    player.start()
    clock = ui.pg.time.Clock()
    frames = 0
    last_ready = 0
    next_frame = 0
    evdev_touch = ui.output is not None and ui.output.touch is not None
    finger_phases = {ui.pg.FINGERDOWN: "down", ui.pg.FINGERMOTION: "move", ui.pg.FINGERUP: "up"}
    mouse_phases = {ui.pg.MOUSEBUTTONDOWN: "down", ui.pg.MOUSEMOTION: "move", ui.pg.MOUSEBUTTONUP: "up"}
    try:
        while running:
            was_passive = ui.night or ui.saver_active
            if ui.output:
                for phase, point in ui.output.touches():
                    ui.pointer(phase, point, "evdev")
            for event in ui.pg.event.get():
                if event.type == ui.pg.QUIT or (event.type == ui.pg.KEYDOWN and event.key == ui.pg.K_ESCAPE):
                    running = False
                elif event.type == ui.pg.WINDOWFOCUSLOST:
                    ui.pointer("cancel")
                elif not evdev_touch and event.type in finger_phases:
                    ui.pointer(finger_phases[event.type], (event.x * 800, event.y * 480),
                               ("finger", event.touch_id, event.finger_id))
                elif (not evdev_touch and event.type in mouse_phases and not getattr(event, "touch", False)
                      and (event.type == ui.pg.MOUSEMOTION or event.button == 1)):
                    w, h = ui.screen.get_size()
                    ui.pointer(mouse_phases[event.type], (event.pos[0] * 800 / w, event.pos[1] * 480 / h), "mouse")
            tick = time.monotonic()
            woke = was_passive and not (ui.night or ui.saver_active)
            if tick < next_frame and not woke:
                clock.tick(50)
                continue
            ui.render()
            next_frame = tick + ui.frame_interval()
            if not args.demo and time.monotonic() - last_ready >= 1:
                from .ota_client import mark_frame
                try:
                    mark_frame(cfg['state_dir'])
                except OSError:
                    logging.warning('Nie zapisano potwierdzenia gotowości ekranu')
                last_ready = time.monotonic()
            frames += 1
            if args.frames and frames >= args.frames:
                running = False
            clock.tick(50)
        if args.screenshot:
            ui.pg.image.save(ui.canvas, args.screenshot)
    finally:
        ui.station_logos.close()
        player.close()
        try:
            ui.backlight.restore()
        except OSError:
            pass
        if ui.output:
            ui.output.close()
        ui.pg.quit()


if __name__ == "__main__":
    main()
