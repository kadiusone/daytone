"""800×480 Pygame touch UI. No browser, desktop environment or audio mixer."""
import argparse
import io
import math
import logging
import os
import signal
import time
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .core import (Backlight, SAVER_TIMEOUTS, is_night, load_config,
                   weather_description)
from .player import AUDIO_ACTIONS, TRANSPORT_ACTIONS, Player, transport_allowed
from .preferences import BLANK_TIMEOUTS, DISPLAY_FILE, Preferences, PreferencesConflict
from .station_art import LogoCache, MAX_LOGOS

STATION_LAYOUTS = (("list", "Lista", 1, 5), ("tiles", "Kafelki", 3, 2), ("dense", "Gęsto", 4, 3))

BG = (13, 21, 27)
PANEL = (28, 40, 46)
TEXT = (242, 244, 237)
MUTED = (168, 187, 191)
ACCENT = (169, 224, 194)
ON_ACCENT = (21, 42, 36)
AMBER = (237, 185, 115)
ERROR = (242, 139, 130)
DASHBOARD_COVER = (296, 152, 200, 200)
FULL_PLAYER_COVER = (24, 52, 328, 328)
WEEKDAYS = ("Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek", "Sobota", "Niedziela")
MONTHS = ("stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca",
          "lipca", "sierpnia", "września", "października", "listopada", "grudnia")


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
                      for size in (16, 18, 20, 22, 24, 28, 32, 36, 44, 48, 80, 116)}
        self.buttons = []
        self.transport_source = None
        self.page = 0
        self.weather_details = False
        self.station_list = False
        self.reorder_mode = False
        self.reorder_selected = None
        self.reorder_pending_id = None
        self.full_player = False
        self.more_open = False
        self.settings_path = None if player.demo else Path(cfg["state_dir"]) / DISPLAY_FILE
        self.preferences_document = player.snapshot()["display_settings"]
        self.display_settings = {k: self.preferences_document[k] for k in ("saver_enabled", "saver_seconds")}
        self.settings_revision = self.preferences_document["revision"]
        self.settings_open = False
        self.settings_page = 0
        self.settings_draft = dict(self.preferences_document)
        self.settings_saved = dict(self.settings_draft)
        self.settings_error = ""
        self.settings_retry = False
        self.settings_conflict = False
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

    def text(self, value, pos, size=18, color=TEXT, width=None):
        value = str(value).replace("\n", " ")
        font = self.fonts[size]
        if width:
            value = self.fit_text(value, size, width)
        self.canvas.blit(font.render(value, True, color), pos)

    def clock_surface(self, value, size, color=TEXT):
        font = self.fonts[size]
        digit_width = max(font.size(str(n))[0] for n in range(10))
        widths = [digit_width if char.isdigit() else font.size(char)[0]
                  for char in value]
        surface = self.pg.Surface((sum(widths), font.get_height()), self.pg.SRCALPHA)
        x = 0
        for char, width in zip(value, widths):
            glyph = font.render(char, True, color)
            surface.blit(glyph, (x + (width - glyph.get_width()) // 2, 0))
            x += width
        return surface

    def button(self, rect, label, action, value=None, selected=False, enabled=True):
        pg = self.pg
        rect = pg.Rect(rect)
        pg.draw.rect(self.canvas, ACCENT if selected and enabled else PANEL, rect, border_radius=12)
        color = (104, 124, 129) if not enabled else ON_ACCENT if selected else TEXT
        if not enabled:
            pg.draw.rect(self.canvas, (60, 77, 80), rect, width=1, border_radius=12)
        if action in ('stations', 'reorder_mode') and label == "Wróć":
            x, y = rect.center
            pg.draw.line(self.canvas, ACCENT, (x - 12, y), (x + 12, y), 3)
            pg.draw.lines(self.canvas, ACCENT, False, ((x - 2, y - 10), (x - 12, y), (x - 2, y + 10)), 3)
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
            label = self.fit_text(label, 18, rect.width - 24)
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

    def wrapped_text(self, value, pos, size, width, color=TEXT, lines=2):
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
        pg.draw.rect(self.canvas, PANEL, rect, border_radius=16)
        if image:
            self.canvas.blit(image, image.get_rect(center=rect.center))
            return
        for radius in (rect.width // 3, rect.width // 4, rect.width // 7):
            pg.draw.circle(self.canvas, (48, 74, 65), rect.center, radius, 2)
        pg.draw.circle(self.canvas, ACCENT, rect.center, 7)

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
            corners.fill(BG)
            # Keep the warmest corner behind the artwork and leave the text side dark.
            corners.set_at((0, 0), tuple(base + channel // 4 for base, channel in zip(BG, color)))
            self.full_player_background = pg.transform.smoothscale(corners, self.canvas.get_size())
        self.last_art = raw

    def track_text(self, state):
        title, artist = state["title"], state["artist"]
        if state["source"] == "spotify":
            if state["state"] != "playing" and title in ("Wybierz Daytone w Spotify", "Odtwarzanie zatrzymane", ""):
                title = "Naciśnij SPOTIFY" if title == "Odtwarzanie zatrzymane" else "Wybierz Daytone"
                artist = "aby połączyć" if state["title"] == "Odtwarzanie zatrzymane" else "w Spotify"
            elif artist == "Spotify Connect • Premium":
                artist = ""
        elif artist in (title, "Radio internetowe"):
            artist = ""
        return title, artist

    def status_panel(self, rect, message, color, retry=None, busy=False):
        pg = self.pg
        rect = pg.Rect(rect)
        pg.draw.rect(self.canvas, PANEL, rect, border_radius=8)
        x, y = rect.x + 17, rect.centery
        pg.draw.circle(self.canvas, color, (x, y), 8, 1)
        if color == MUTED:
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
                return state["station_play_error"], ERROR, None
            if any(s["id"] == identifier for s in state["stations"]):
                return state["station_play_error"], ERROR, ("retry_station", identifier)
            return "Stacja nie jest już na liście. Wybierz inną.", ERROR, None
        if state["error"] or state["poll_error"]:
            return state["error"] or state["poll_error"], ERROR, None
        if playback_busy:
            return "Przełączanie źródła…", MUTED, None
        if state["source"] == "spotify" and (
            not state["api"] or (state["state"] in ("playing", "paused")
                                 and not any(transport_allowed(state, action, tick) for action in TRANSPORT_ACTIONS))
        ):
            return "Sterowanie z telefonu", MUTED, None
        return None

    def draw_progress(self, state, tick, x, y, width):
        sample = state["playback_progress"]
        if state["source"] != "spotify" or not state["api"] or sample is None:
            return
        position = sample.position(tick)
        self.pg.draw.rect(self.canvas, PANEL, (x, y, width, 5), border_radius=2)
        if position is None:
            self.text("Pozycja nieaktualna", (x, y + 9), 16, MUTED)
            return
        filled = round(width * position / sample.duration_ms)
        if filled:
            self.pg.draw.rect(self.canvas, ACCENT, (x, y, filled, 5), border_radius=2)
        if transport_allowed(state, "seek", tick):
            self.pg.draw.circle(self.canvas, ACCENT, (x + filled, y + 2), 7)
            if not (state["audio_pending"] or state["busy"] or state["stations_pending"]):
                rect = self.pg.Rect(x, y - 22, width + 1, 48)
                self.buttons.append((rect, "seek", (sample.item_id, sample.device_id, sample.duration_ms)))
        minutes, seconds = divmod(position // 1000, 60)
        self.text(f"{minutes}:{seconds:02}", (x, y + 9), 16, MUTED)
        minutes, seconds = divmod(sample.duration_ms // 1000, 60)
        duration = self.fonts[16].render(f"{minutes}:{seconds:02}", True, MUTED)
        self.canvas.blit(duration, duration.get_rect(topright=(x + width, y + 9)))

    def fullscreen(self, state, now, passive=False):
        self.text(state["source"].upper(), (28, 22), 18, ACCENT)
        self.canvas.blit(self.clock_surface(now.strftime("%H:%M"), 24, MUTED), (530, 18))
        if not passive:
            self.button((648, 10, 124, 48), "Wróć", "fullscreen")
        title, artist = self.track_text(state)
        if passive:
            self.cover((28, 52, 320, 320), self.art_passive)
            self.wrapped_text(title, (376, 99), 32, 396, lines=3)
            self.wrapped_text(artist, (376, 231), 24, 396, MUTED)
        else:
            self.cover(FULL_PLAYER_COVER, self.art_full)
            artist_y = self.wrapped_text(title, (376, 122), 36, 396) + 8
            self.wrapped_text(artist, (376, artist_y), 22, 396, MUTED)

    def draw_more_menu(self, state):
        self.station_logos.request(())
        self.canvas.fill(BG)
        self.text("Więcej opcji", (28, 28), 28)
        enabled = not state["busy"] and not state.get("audio_pending")
        self.button((28, 120, 440, 72), "Zatrzymaj Spotify", "stop", enabled=enabled)
        self.button((28, 204, 440, 72), "Anuluj", "more_cancel")

    def _draw_header_icons(self):
        pg = self.pg
        icon = MUTED
        # Ekran: monitor outline with a stand.
        self.pg.draw.rect(self.canvas, icon, (504, 20, 20, 14), 2, border_radius=1)
        self.pg.draw.line(self.canvas, icon, (514, 34), (514, 40), 2)
        self.pg.draw.line(self.canvas, icon, (506, 40), (522, 40), 2)
        # Noc: crescent moon.
        pg.draw.circle(self.canvas, icon, (663, 27), 8, 2)
        pg.draw.circle(self.canvas, PANEL, (667, 24), 7)

    def display_preferences(self, preferences_error, busy):
        self.text("Wygląd ekranu", (28, 28), 28)
        for page, label in enumerate(("Ogólne", "Jasność", "Ochrona", "Stacje")):
            self.button((324 + page * 114, 18, 106, 48), label, "settings_page", page,
                        selected=page == self.settings_page)
        if self.settings_page == 0:
            self.text("Wygaszacz: zegar lub okładka", (28, 104), 24, TEXT, 540)
            enabled = self.settings_draft["saver_enabled"]
            self.button((588, 92, 184, 48), "Włączony" if enabled else "Wyłączony",
                        "saver_enabled", selected=enabled)
            self.text("Po bezczynności", (28, 166), 18, MUTED)
            for index, seconds in enumerate(SAVER_TIMEOUTS):
                label = f"{seconds} s" if seconds < 60 else f"{seconds // 60} min"
                self.button((28 + index * 190, 196, 174, 56), label, "saver_seconds", seconds,
                            selected=seconds == self.settings_draft["saver_seconds"], enabled=enabled)
            brightness = (("day_percent", "Jasność obsługi w dzień", 266),
                          ("night_percent", "Jasność obsługi w nocy", 326))
        elif self.settings_page == 1:
            self.text("Jasność wygaszacza", (28, 104), 24)
            brightness = (("saver_day_percent", "W dzień", 166),
                          ("saver_night_percent", "W nocy", 236))
            self.wrapped_text("Pora dnia według harmonogramu nocy. Pierwszy dotyk przywraca jasność obsługi.",
                              (28, 322), 18, 744, MUTED)
        elif self.settings_page == 2:
            brightness = ()
            enabled = self.settings_draft["protection_enabled"]
            self.text("Ochrona wyświetlacza", (28, 104), 24)
            self.button((588, 92, 184, 48), "Włączona" if enabled else "Wyłączona",
                        "protection_enabled", selected=enabled)
            self.text("Całkowite wygaszenie bez dotyku", (28, 178), 20)
            for index, minutes in enumerate(BLANK_TIMEOUTS):
                self.button((28 + index * 150, 220, 144, 52), "Nigdy" if not minutes else f"{minutes} min",
                            "blank_after_minutes", minutes, selected=minutes == self.settings_draft["blank_after_minutes"],
                            enabled=enabled)
            self.wrapped_text("Przesuwa zegar i okładkę co minutę. Podczas muzyki pozostaje okładka; pełne wygaszenie dotyczy pauzy/stopu. Dotyk budzi ekran.",
                              (28, 300), 18, 744, MUTED)
            self.text("Ogranicza ryzyko powidoków; nie gwarantuje braku wypalenia.", (28, 362), 16, MUTED, 744)
        else:
            brightness = ()
            self.text("Układ stacji radiowych", (28, 104), 24)
            descriptions = ('Lista · logo i nazwa', 'Kafelki · 6 stacji', 'Gęste kafelki · 12 stacji')
            for index, ((key, _, _, _), label) in enumerate(zip(STATION_LAYOUTS, descriptions)):
                self.button((28, 152 + index * 68, 744, 56), label, 'settings_station_layout', key,
                            selected=key == self.settings_draft['station_layout'])
            self.text('Układ można też zmienić bezpośrednio na liście stacji.', (28, 368), 18, MUTED, 744)
        for key, label, y in brightness:
            self.text(label, (28, y + 12), 20)
            self.text(f"{self.settings_draft[key]}%", (470, y + 12), 24, ACCENT)
            self.button((588, y, 80, 48), "−", "brightness", (key, -1))
            self.button((692, y, 80, 48), "+", "brightness", (key, 1))
        if self.settings_draft != self.settings_saved:
            self.text("Niezapisane zmiany", (28, 65), 16, AMBER)
        if self.settings_error or preferences_error:
            self.status_panel((214, 414, 372, 56), self.settings_error or preferences_error, ERROR)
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

    def render_saver(self, state, now, tick, protected):
        if state["state"] == "playing":
            self.fullscreen(state, now, passive=True)
            if protected:
                composition = self.pg.transform.smoothscale(self.canvas.subsurface((0, 0, 800, 420)), (640, 336))
                self.canvas.fill((0, 0, 0))
                self.canvas.blit(composition, self.saver_position((640, 336), tick, True))
            return
        clock = self.clock_surface(now.strftime("%H:%M"), 116, MUTED)
        date = self.fonts[24].render(now.strftime("%d.%m.%Y"), True, (120, 136, 140))
        width, height = max(clock.get_width(), date.get_width()), clock.get_height() + 16 + date.get_height()
        x, y = self.saver_position((width, height), tick, protected)
        self.canvas.blit(clock, (x + (width - clock.get_width()) // 2, y))
        self.canvas.blit(date, (x + (width - date.get_width()) // 2, y + clock.get_height() + 16))

    def stations(self, state):
        self.button((300, 10, 176, 48), 'Gotowe' if self.reorder_mode else 'Kolejność',
                    'reorder_mode', selected=self.reorder_mode, enabled=not state['reorder_pending'])
        if self.reorder_mode:
            self.station_order(state)
            return
        self.text("Stacje", (28, 86), 28)
        self.text(f'Liczba stacji: {len(state["stations"])}', (28, 117), 16, MUTED)
        for index, (key, label, _, _) in enumerate(STATION_LAYOUTS):
            self.button((264 + index * 124, 80, 116, 48), label, "station_layout", key,
                        selected=key == self.station_layout)
        self.button((708, 80, 64, 48), "Wróć", "stations")
        stations = state["stations"]
        _, _, columns, rows = next(layout for layout in STATION_LAYOUTS if layout[0] == self.station_layout)
        capacity = columns * rows
        pages = max(1, (len(stations) + capacity - 1) // capacity)
        self.page = max(0, min(self.page, pages - 1))
        visible = stations[self.page * capacity:(self.page + 1) * capacity]
        self.station_logos.request(s.get('cover', '') for s in visible)
        gap = 4 if columns == 1 else 12 if columns == 3 else 8
        width = (744 - (columns - 1) * 12) // columns
        height = (256 - (rows - 1) * gap) // rows
        for slot, station in enumerate(visible):
            rect = self.pg.Rect(28 + slot % columns * (width + 12),
                                140 + slot // columns * (height + gap), width, height)
            selected = state['source'] == 'radio' and station['id'] == state['station_id']
            playing = selected and state['state'] == 'playing'
            self.station_card(rect, station, selected, playing)
        if not stations:
            self.text("Nie dodano jeszcze żadnej stacji.", (28, 180), 24, MUTED, 744)
            self.text("Dodaj je w panelu WWW.", (28, 220), 20, MUTED, 744)
        if pages > 1:
            self.button((28, 414, 124, 48), "Wstecz", "page", -1, enabled=self.page > 0)
            self.button((648, 414, 124, 48), "Dalej", "page", 1, enabled=self.page < pages - 1)
        self.text(f"{self.page + 1} / {pages}", (374, 400), 16, MUTED)

    def station_order(self, state):
        self.station_logos.request(())
        self.text('Kolejność stacji', (28, 86), 28)
        self.text('Wybierz stację i przesuń ją strzałkami. Zmiany zapisują się od razu.', (28, 118), 16, MUTED, 660)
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
            self.text('Nie dodano jeszcze żadnej stacji.', (28, 180), 24, MUTED, 744)
        if pages > 1:
            self.button((28, 414, 124, 48), 'Wstecz', 'page', -1,
                        enabled=self.page > 0 and not state['reorder_pending'])
            self.button((648, 414, 124, 48), 'Dalej', 'page', 1,
                        enabled=self.page < pages - 1 and not state['reorder_pending'])
        self.text(f'{self.page + 1} / {pages}', (374, 400), 16, MUTED)

    def station_card(self, rect, station, selected, playing):
        pg = self.pg
        pg.draw.rect(self.canvas, PANEL, rect, border_radius=10)
        if selected:
            pg.draw.rect(self.canvas, ACCENT if playing else MUTED, rect, width=2, border_radius=10)
        self.buttons.append((rect, 'station', station['id']))
        if self.station_layout == 'list':
            logo = pg.Rect(rect.x + 8, rect.y + 6, 36, 36)
            self.text(station['name'], (rect.x + 58, rect.y + 12), 20, TEXT, rect.width - 160)
            if selected:
                self.text('GRA' if playing else 'WYBRANA', (rect.right - 98, rect.y + 17), 16,
                          ACCENT if playing else MUTED, 90)
        else:
            size = 60 if self.station_layout == 'tiles' else 32
            logo = pg.Rect(rect.centerx - size // 2, rect.y + 8, size, size)
            font = 18 if self.station_layout == 'tiles' else 16
            self.wrapped_text(station['name'], (rect.x + 12, logo.bottom + 4), font,
                              rect.width - 24, lines=2 if self.station_layout == 'tiles' else 1)
            if selected:
                for index, bar in enumerate((6, 14, 10) if playing else (2, 2, 2)):
                    pg.draw.rect(self.canvas, ACCENT if playing else MUTED,
                                 (rect.right - 26 + index * 5, rect.y + 22 - bar, 3, bar))
        pg.draw.rect(self.canvas, BG, logo, border_radius=6)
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
            label = self.fonts[16].render(self.fit_text(initials, 16, logo.width - 4), True, ACCENT)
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
        color = ACCENT if connected and (signal is None or signal >= 34) else AMBER
        x, y = center
        for index, radius in enumerate((8, 14, 20)):
            self.pg.draw.arc(self.canvas, color if connected and index < level else (60, 77, 80),
                             (x - radius, y + 8 - radius, radius * 2, radius * 2),
                             math.pi / 4, math.pi * 3 / 4, 3)
        self.pg.draw.circle(self.canvas, color if connected else MUTED, (x, y + 8), 3)
        if status['state'] == 'disconnected':
            self.pg.draw.line(self.canvas, AMBER, (x - 16, y - 14), (x + 16, y + 12), 3)
        elif status['state'] == 'unknown' or signal is None:
            self.text('?', (x + 20, y - 9), 16, MUTED)

    def show_station_page(self):
        state = self.player.snapshot()
        index = next((i for i, station in enumerate(state['stations'])
                      if station['id'] == state['station_id']), 0)
        self.page = index // self.station_capacity()

    def weather_icon(self, description, center):
        draw = self.pg.draw
        x, y = center
        if description == "Bezchmurnie":
            draw.circle(self.canvas, AMBER, center, 10, 2)
            for dx, dy in ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1),
                           (0, -1), (1, -1)):
                draw.line(self.canvas, AMBER, (x + dx * 13, y + dy * 13),
                          (x + dx * 17, y + dy * 17), 2)
        elif description == "Pogoda":
            draw.circle(self.canvas, MUTED, center, 20, 2)
            draw.line(self.canvas, MUTED, (x - 7, y), (x + 7, y), 2)
        elif description == "Mgła":
            for dy in (-9, 0, 9):
                draw.line(self.canvas, MUTED, (x - 18, y + dy), (x + 18, y + dy), 2)
        else:
            for dx, dy, radius in ((-12, 0, 9), (-3, -7, 13), (10, -2, 10), (15, 2, 7)):
                draw.circle(self.canvas, MUTED, (x + dx, y + dy), radius)
            draw.rect(self.canvas, MUTED, (x - 12, y - 2, 28, 11))
            if description in ("Deszcz", "Mżawka"):
                for dx in (-10, 0, 10):
                    draw.line(self.canvas, ACCENT, (x + dx, y + 13), (x + dx - 3, y + 19), 2)
            elif description == "Śnieg":
                for dx, dy in ((-10, 15), (0, 19), (10, 15)):
                    draw.circle(self.canvas, TEXT, (x + dx, y + dy), 2)
            elif description == "Burza":
                draw.lines(self.canvas, AMBER, False, ((x + 2, y + 10), (x - 3, y + 17),
                                                       (x + 3, y + 17), (x - 2, y + 23)), 2)

    def dashboard_weather(self, weather):
        city = self.cfg["weather"]["city"]
        stale = bool(weather) and time.time() - weather.get("fetched_at", 0) > self.cfg["weather"]["interval"] * 2
        if weather:
            stamp = datetime.fromtimestamp(weather.get("fetched_at", 0), ZoneInfo(self.cfg["timezone"]))

        details = (24, 330, 240, 48)
        if self.weather_details:
            self.wrapped_text(city, (24, 219), 16, 240, ACCENT)
            if weather:
                self.text(f'Odcz. {weather["apparent_temperature"]:.0f}° · Wiatr {weather["wind_speed_10m"]:.0f} km/h',
                          (24, 263), 16)
                label = "!  Nieaktualne · " if stale else "Aktualizacja: "
                self.text(label + stamp.strftime("%d.%m %H:%M"), (24, 284), 16, AMBER if stale else MUTED)
            else:
                self.text("Pogoda niedostępna", (24, 269), 18)
                self.weather_icon("Pogoda", (239, 275))
            self.text("Dane: Open-Meteo.com", (24, 305), 16, MUTED)
            self.button(details, "Wróć", "weather")
            return

        self.text(city, (24, 219), 16, ACCENT, 240)
        description = weather_description(weather["weather_code"]) if weather else "Pogoda"
        self.weather_icon(description, (239, 263))
        if weather:
            self.text(f'{weather["temperature_2m"]:.0f}°', (24, 237), 44)
            self.text(description, (24, 287), 18, MUTED)
            if stale:
                self.text("Aktualizacja: " + stamp.strftime("%d.%m %H:%M"), (24, 308), 16, AMBER)
        else:
            self.text("Pogoda niedostępna", (24, 253), 18, MUTED, 188)
        self.button(details, "!  Nieaktualna pogoda" if stale else "Szczegóły pogody", "weather")
        if stale:
            self.pg.draw.rect(self.canvas, AMBER, details, width=2, border_radius=12)

    def dashboard(self, state, now, compact=False):
        pg = self.pg
        self.canvas.blit(self.clock_surface(now.strftime("%H:%M"), 80), (24, 80))
        date = f"{WEEKDAYS[now.weekday()]}, {now.day} {MONTHS[now.month - 1]}"
        self.wrapped_text(date, (24, 172), 18, 240)
        self.dashboard_weather(state["weather"])
        pg.draw.line(self.canvas, (43, 57, 62), (276, 80), (276, 376))
        self.button((296, 80, 234, 48), "RADIO", "stations", selected=state["source"] == "radio")
        self.button((542, 80, 234, 48), "SPOTIFY", "spotify", selected=state["source"] == "spotify")
        cover = pg.Rect((296, 144, 168, 168) if compact else DASHBOARD_COVER)
        self.cover(cover, self.art_compact if compact else self.art_thumbnail)
        self.buttons.append((cover, "fullscreen", None))
        # A visible affordance makes the cover's touch action discoverable.
        badge = pg.Rect(cover.right - 48, cover.bottom - 48, 48, 48)
        pg.draw.rect(self.canvas, PANEL, badge, border_radius=8)
        for x, y, sx, sy in ((badge.left + 10, badge.top + 10, 1, 1),
                             (badge.right - 10, badge.top + 10, -1, 1),
                             (badge.left + 10, badge.bottom - 10, 1, -1),
                             (badge.right - 10, badge.bottom - 10, -1, -1)):
            pg.draw.lines(self.canvas, TEXT, False, ((x, y + sy * 8), (x, y), (x + sx * 8, y)), 2)
        title, artist = self.track_text(state)
        x = cover.right + 16
        self.wrapped_text(title, (x, 145 if compact else 156), 28, 776 - x)
        self.wrapped_text(artist, (x, 216 if compact else 233), 20, 776 - x, MUTED)
        if state["source"] == "radio":
            self.button((x, 268 if compact else 304, 776 - x, 48), "Wybierz stację", "stations")

    def render(self, now=None):
        pg = self.pg
        now = now or datetime.now(ZoneInfo(self.cfg["timezone"]))
        state = self.player.snapshot()
        document = state["display_settings"]
        if document["revision"] < self.preferences_document["revision"]:
            document = self.preferences_document
        if document != self.preferences_document:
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
        elif not passive:
            self.passive_since = None
        self.screen_blank = bool(passive and document["protection_enabled"]
                                 and document["blank_after_minutes"]
                                 and state["state"] != "playing"
                                 and tick - self.blank_since >= document["blank_after_minutes"] * 60)
        if self.screen_blank:
            brightness = 0
        elif passive:
            brightness = document["saver_night_percent" if desired else "saver_day_percent"]
        else:
            brightness = document["night_percent" if desired and tick >= self.wake_until else "day_percent"]
        try:
            self.backlight.set_night(self.night, brightness)
        except (OSError, ValueError):
            if not self.backlight_failed:
                logging.warning("Backlight unavailable; check brightness path and permissions")
                self.backlight_failed = True
        if (self.full_player and self.full_player_background is not None
                and not (passive or self.settings_open or self.more_open)):
            self.canvas.blit(self.full_player_background, (0, 0))
        else:
            self.canvas.fill((0, 0, 0) if passive else BG)
        self.buttons = []
        if passive:
            self.station_logos.request(())
            if not self.screen_blank:
                self.render_saver(state, now, tick, document["protection_enabled"])
            self.present()
            return
        busy = state["busy"] or state["audio_pending"] or state["stations_pending"]
        if self.settings_open:
            self.station_logos.request(())
            self.display_preferences(state["preferences_error"], busy)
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
        if not self.full_player and (not notice or notice[1] == MUTED):
            if state["stations_error"]:
                notice = state["stations_error"], ERROR, ("retry_stations", None)
            elif self.settings_error:
                notice = self.settings_error, ERROR, None
        self.wifi_indicator(state)
        if self.full_player:
            self.fullscreen(state, now)
        else:
            self.text("D A Y T O N E", (28, 18), 20, ACCENT)
            self.button((492, 10, 144, 48), "Ekran", "settings")
            mode = "Auto" if self.night_override is None else "Wł." if self.night_override else "Wył."
            self.button((648, 10, 124, 48), mode, "night")
            self._draw_header_icons()
            pg.draw.line(self.canvas, (43, 57, 62), (28, 68), (772, 68))
            if self.station_list:
                self.stations(state)
            else:
                self.dashboard(state, now, compact=bool(notice))
        if self.station_list and not self.full_player:
            if self.reorder_mode and state["reorder_pending"]:
                self.status_panel((156, 414, 488, 56), "Zapisywanie kolejności…", MUTED)
            elif self.reorder_mode and state["reorder_error"]:
                self.status_panel((156, 414, 488, 56), state["reorder_error"], ERROR)
            elif state["stations_error"]:
                self.status_panel((156, 414, 488, 56), state["stations_error"], ERROR,
                                  ("retry_stations", None), busy or state["reorder_pending"])
            elif notice and (notice[1] == ERROR or busy):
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
        if state["source"] == "spotify":
            self.button((344, 400, 88, 48), "Więcej", "more")
        self.button((448, 392, 56, 56), "−", "volume", -5, enabled="volume" in available)
        volume = self.fonts[20].render(f'{state["volume"]}%', True, TEXT)
        self.canvas.blit(volume, volume.get_rect(center=(612, 420)))
        self.button((720, 392, 56, 56), "+", "volume", 5, enabled="volume" in available)
        if notice:
            rect = (368, 322, 404, 54) if self.full_player else (296, 322, 480, 54)
            self.status_panel(rect, *notice, busy=busy)
        self.present()

    def present(self):
        if self.output:
            self.output.present(self.canvas)
            return
        if self.screen.get_size() == (800, 480):
            self.screen.blit(self.canvas, (0, 0))
        else:
            self.screen.blit(self.pg.transform.scale(self.canvas, self.screen.get_size()), (0, 0))
        self.pg.display.flip()

    def touch(self, position):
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
                    if self.station_list:
                        self.show_station_page()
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
                elif action == "settings_page":
                    self.settings_page = value
                elif action == "settings_station_layout":
                    self.settings_draft['station_layout'] = value
                elif action == "protection_enabled":
                    self.settings_draft["protection_enabled"] = not self.settings_draft["protection_enabled"]
                elif action == "blank_after_minutes":
                    self.settings_draft["blank_after_minutes"] = value
                elif action == "saver_enabled":
                    self.settings_draft["saver_enabled"] = not self.settings_draft["saver_enabled"]
                elif action == "saver_seconds":
                    self.settings_draft["saver_seconds"] = value
                elif action == "brightness":
                    key, delta = value
                    self.settings_draft[key] = max(1, min(100, self.settings_draft[key] + delta))
                elif action == "settings_cancel":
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
                    self.buttons = [(r, a, v) for r, a, v in self.buttons if a != "settings_save"]
                    if self.save_preferences({k: v for k, v in self.settings_draft.items() if k != "revision"}, self.settings_revision):
                        self.display_settings = {k: self.settings_draft[k] for k in ("saver_enabled", "saver_seconds")}
                        self.settings_open = False
                        self.saver_active = False
                else:
                    if action == "more":
                        self.more_open = True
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
                            item, device, duration = value
                            sample = live["playback_progress"]
                            if (sample.item_id, sample.device_id, sample.duration_ms) != value:
                                break
                            target = round((position[0] - rect.x) * duration / (rect.width - 1))
                            value = (item, device, duration, min(duration - 1, target))
                        if action == "station":
                            self.station_list = False
                        if action == 'stop':
                            self.more_open = False
                        self.player.submit(action, value)
                break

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
    try:
        while running:
            if ui.output:
                for point in ui.output.touches():
                    ui.touch(point)
            for event in ui.pg.event.get():
                if event.type == ui.pg.QUIT or (event.type == ui.pg.KEYDOWN and event.key == ui.pg.K_ESCAPE):
                    running = False
                elif event.type == ui.pg.FINGERDOWN:
                    ui.touch((event.x * 800, event.y * 480))
                elif event.type == ui.pg.MOUSEBUTTONDOWN and event.button == 1 and not getattr(event, "touch", False):
                    w, h = ui.screen.get_size()
                    ui.touch((event.pos[0] * 800 / w, event.pos[1] * 480 / h))
            ui.render()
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
            clock.tick(2 if ui.night or ui.saver_active else 10)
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
