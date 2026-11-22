"""800×480 Pygame touch UI. No browser, desktop environment or audio mixer."""
import argparse
import io
import logging
import os
import signal
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .core import (Backlight, SAVER_TIMEOUTS, is_night, load_config,
                   load_display_settings, weather_description)
from .player import Player
from .preferences import Preferences, PreferencesConflict

BG = (12, 19, 24)
PANEL = (22, 32, 38)
TEXT = (237, 239, 224)
MUTED = (148, 166, 170)
ACCENT = (169, 225, 188)
AMBER = (237, 185, 115)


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
                      for size in (14, 16, 18, 20, 24, 28, 32, 48, 70, 84, 116)}
        self.buttons = []
        self.page = 0
        self.weather_details = False
        self.station_list = False
        self.full_player = False
        self.settings_path = None if player.demo else Path(cfg["state_dir"]) / "display.json"
        self.display_settings = load_display_settings(self.settings_path)
        self.preferences_document = player.snapshot()["display_settings"]
        self.settings_revision = self.preferences_document["revision"]
        self.settings_open = False
        self.settings_draft = dict(self.display_settings)
        self.settings_error = ""
        self.saver_active = False
        self.last_touch = time.monotonic()
        self.last_playback = None
        self.dim_overlay = pygame.Surface((800, 480), pygame.SRCALPHA)
        self.dim_overlay.fill((0, 0, 0, 200))
        self.night_override = None
        self.wake_until = 0
        self.night = False
        self.backlight = Backlight(cfg["backlight"])
        self.last_art = None
        self.art_surface = None
        self.art_thumbnail = None
        self.art_full = None
        self.backlight_failed = False

    def text(self, value, pos, size=18, color=TEXT, width=None):
        value = str(value).replace("\n", " ")
        font = self.fonts[size]
        if width:
            value = self.fit_text(value, size, width)
        self.canvas.blit(font.render(value, True, color), pos)

    def button(self, rect, label, action, value=None, selected=False, enabled=True):
        pg = self.pg
        rect = pg.Rect(rect)
        pg.draw.rect(self.canvas, ACCENT if selected else PANEL, rect, border_radius=12)
        color = BG if selected else TEXT if enabled else (75, 91, 95)
        if action in ("previous", "next", "toggle", "stop"):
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
            self.canvas.blit(label_surface, label_surface.get_rect(center=rect.center))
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
        for line in range(lines):
            if not remaining:
                break
            if line == lines - 1 or self.fonts[size].size(remaining)[0] <= width:
                self.text(remaining, (pos[0], pos[1] + line * (size + 6)), size, color, width)
                break
            end = 1
            while end < len(remaining) and self.fonts[size].size(remaining[:end + 1])[0] <= width:
                end += 1
            # Prefer a word boundary; split an oversized word when necessary.
            boundary = remaining.rfind(" ", 0, end + 1)
            if boundary > 0:
                end = boundary
            self.text(remaining[:end], (pos[0], pos[1] + line * (size + 6)), size, color, width)
            remaining = remaining[end:].lstrip()

    def cover(self, rect):
        pg = self.pg
        rect = pg.Rect(rect)
        image = self.art_full if rect.width == 320 else self.art_thumbnail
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

    def fullscreen(self, state, now, passive=False):
        self.text(state["source"].upper(), (28, 22), 18, ACCENT)
        self.text(now.strftime("%H:%M"), (530, 18), 24, MUTED)
        if not passive:
            self.button((648, 10, 124, 48), "Wróć", "fullscreen")
        self.cover((28, 72, 320, 320))
        title, artist = self.track_text(state)
        self.wrapped_text(title, (376, 99), 32, 396, lines=3)
        self.wrapped_text(artist, (376, 231), 24, 396, MUTED)
        if not passive and state["source"] == "spotify" and not state["api"]:
            self.text("Steruj w telefonie", (376, 300), 18, MUTED, 396)

    def display_preferences(self):
        self.text("Wygląd ekranu", (28, 28), 28)
        self.text("Wygaszacz podczas muzyki", (28, 104), 24, TEXT, 540)
        enabled = self.settings_draft["saver_enabled"]
        self.button((588, 92, 184, 48), "Włączony" if enabled else "Wyłączony",
                    "saver_enabled", selected=enabled)
        self.text("Po bezczynności", (28, 166), 18, MUTED)
        for index, seconds in enumerate(SAVER_TIMEOUTS):
            label = f"{seconds} s" if seconds < 60 else f"{seconds // 60} min"
            self.button((28 + index * 190, 196, 174, 56), label, "saver_seconds", seconds,
                        selected=seconds == self.settings_draft["saver_seconds"], enabled=enabled)
        self.text("Pierwszy dotyk pokazuje sterowanie.", (28, 274), 20, MUTED, 744)
        if self.settings_error:
            self.text(self.settings_error, (28, 303), 16, AMBER, 744)
        self.button((28, 338, 174, 56), "Anuluj", "settings_cancel")
        self.button((598, 338, 174, 56), "Zapisz", "settings_save", selected=True)

    def stations(self, state):
        self.text("Stacje radiowe", (28, 91), 28)
        self.button((648, 80, 124, 48), "Wróć", "stations")
        stations = state["stations"]
        pages = max(1, (len(stations) + 3) // 4)
        self.page %= pages
        for slot, station in enumerate(stations[self.page * 4:self.page * 4 + 4]):
            index = self.page * 4 + slot
            self.button((28 + (slot % 2) * 388, 144 + (slot // 2) * 78, 356, 64),
                        station["name"], "station", station["id"],
                        state["source"] == "radio" and index == state["station"])
        if not stations:
            self.text("Nie dodano jeszcze żadnej stacji.", (28, 180), 24, MUTED, 744)
        if pages > 1:
            self.button((28, 310, 124, 48), "Wstecz", "page", -1, enabled=self.page > 0)
            self.text(f"{self.page + 1} / {pages}", (370, 325), 20, MUTED)
            self.button((648, 310, 124, 48), "Dalej", "page", 1, enabled=self.page < pages - 1)

    def dashboard(self, state, now):
        pg = self.pg
        self.text(now.strftime("%H:%M"), (24, 91), 70)
        days = ("poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela")
        self.text(days[now.weekday()], (28, 178), 20, TEXT, 250)
        self.text(now.strftime("%d.%m.%Y"), (28, 207), 18, MUTED)
        weather = state["weather"]
        stale = bool(weather) and time.time() - weather.get("fetched_at", 0) > self.cfg["weather"]["interval"] * 2
        if self.weather_details:
            if weather:
                stamp = datetime.fromtimestamp(weather.get("fetched_at", 0), ZoneInfo(self.cfg["timezone"]))
                self.text("Aktualizacja: " + stamp.strftime("%d.%m %H:%M"), (28, 257), 16,
                          AMBER if stale else TEXT, 250)
                self.text(f'Odcz. {weather["apparent_temperature"]:.0f}° · {weather["wind_speed_10m"]:.0f} km/h',
                          (28, 281), 16, MUTED, 250)
            else:
                self.text("Brak danych pogodowych", (28, 257), 18, MUTED, 250)
            self.text("Dane: Open-Meteo.com", (28, 305), 14, MUTED, 250)
        else:
            self.text(self.cfg["weather"]["city"].upper(), (28, 248), 14, ACCENT, 250)
            if weather:
                self.text(f'{weather["temperature_2m"]:.0f}°', (25, 272), 48, TEXT, 100)
                self.text(weather_description(weather["weather_code"]), (115, 285), 16, MUTED, 163)
            else:
                self.text("Pogoda niedostępna", (28, 285), 20, MUTED, 250)
        self.button((28, 326, 250, 48), "Wróć" if self.weather_details else
                    "Nieaktualna pogoda · szczegóły" if stale else "Szczegóły pogody", "weather")
        if stale:
            pg.draw.rect(self.canvas, AMBER, (28, 326, 250, 48), width=2, border_radius=12)
        pg.draw.line(self.canvas, (43, 57, 62), (294, 88), (294, 374))
        self.button((312, 88, 224, 48), "RADIO", "station" if state["stations"] else "stations",
                    state["station_id"] or (state["stations"][0]["id"] if state["stations"] else None),
                    state["source"] == "radio")
        self.button((548, 88, 224, 48), "SPOTIFY", "spotify", selected=state["source"] == "spotify")
        self.cover((312, 156, 192, 192))
        self.buttons.append((pg.Rect(312, 156, 192, 192), "fullscreen", None))
        # A visible affordance makes the cover's touch action discoverable.
        pg.draw.rect(self.canvas, PANEL, (456, 300, 48, 48), border_radius=8)
        for dx, dy, sx, sy in ((466, 310, 1, 1), (494, 310, -1, 1),
                               (466, 338, 1, -1), (494, 338, -1, -1)):
            pg.draw.lines(self.canvas, TEXT, False, ((dx, dy + sy * 8), (dx, dy), (dx + sx * 8, dy)), 2)
        title, artist = self.track_text(state)
        self.wrapped_text(title, (524, 163), 28, 248)
        self.wrapped_text(artist, (524, 239), 18, 248, MUTED)
        if state["source"] == "radio":
            self.button((524, 300, 248, 48), "Wybierz stację", "stations")
        elif not state["api"]:
            self.text("Steruj w telefonie", (524, 309), 16, MUTED, 248)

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
        # Apply persisted night mode at first render too.
        if self.last_playback is None:
            self.night_override = {"auto": None, "on": True, "off": False}[document["night_mode"]]
        tick = time.monotonic()
        playback = (state["source"], state["state"])
        if playback != self.last_playback:
            self.last_touch = tick
            self.saver_active = False
            self.last_playback = playback
        if (state["state"] != "playing" or state["error"] or state["stations_error"] or state["busy"]
                or self.settings_open or self.station_list or not self.display_settings["saver_enabled"]):
            self.last_touch = tick
            self.saver_active = False
        elif (self.display_settings["saver_enabled"]
              and tick - self.last_touch >= self.display_settings["saver_seconds"]
              and tick >= self.wake_until):
            self.saver_active = True
        raw = state["art"]
        if raw != self.last_art:
            self.art_surface = pg.image.load(io.BytesIO(raw)).convert() if raw else None
            self.art_thumbnail = self.scaled_cover(192)
            self.art_full = self.scaled_cover(320)
            self.last_art = raw
        scheduled = is_night(now, document["night_start"], document["night_end"])
        desired = scheduled if self.night_override is None else self.night_override
        self.night = desired and tick >= self.wake_until
        try:
            self.backlight.set_night(self.night)
        except OSError:
            if not self.backlight_failed:
                logging.warning("Backlight unavailable; using visual night mode")
                self.backlight_failed = True
        self.canvas.fill((0, 0, 0) if self.night else BG)
        self.buttons = []
        if self.night:
            if state["state"] == "playing":
                self.fullscreen(state, now, passive=True)
                self.canvas.blit(self.dim_overlay, (0, 0))
            else:
                for value, size, y, color in ((now.strftime("%H:%M"), 116, 142, (78, 83, 78)),
                                          (now.strftime("%d.%m.%Y"), 20, 290, (62, 66, 63)),
                                          ("Dotknij, aby obudzić ekran", 16, 425, (53, 59, 55))):
                    self.text(value, ((800 - self.fonts[size].size(value)[0]) // 2, y), size, color)
            self.present()
            return
        if self.settings_open:
            self.display_preferences()
            self.present()
            return
        if self.saver_active:
            self.fullscreen(state, now, passive=True)
            self.present()
            return
        if self.full_player:
            self.fullscreen(state, now)
        else:
            self.text("D A Y T O N E", (28, 18), 20, ACCENT)
            self.button((492, 10, 144, 48), "Ekran", "settings")
            mode = "Noc: auto" if self.night_override is None else "Noc: wł." if self.night_override else "Noc: wył."
            self.button((648, 10, 124, 48), mode, "night")
            pg.draw.line(self.canvas, (43, 57, 62), (28, 68), (772, 68))
            if self.station_list:
                self.stations(state)
            else:
                self.dashboard(state, now)
        controls = bool(state["stations"]) if state["source"] == "radio" else state["api"]
        self.button((28, 402, 68, 56), "|<", "previous", enabled=controls)
        self.button((108, 402, 140, 56), "PAUZA" if state["state"] == "playing" and state["source"] == "spotify"
                    else "STOP" if state["state"] == "playing" else "GRAJ", "toggle", selected=True, enabled=controls)
        self.button((260, 402, 68, 56), ">|", "next", enabled=controls)
        if state["source"] == "spotify":
            self.button((340, 402, 94, 56), "STOP", "stop")
        self.button((494, 402, 62, 56), "−", "volume", -5, enabled=controls)
        self.text(f'{state["volume"]}%', (571, 418), 20, TEXT)
        self.button((644, 402, 62, 56), "+", "volume", 5, enabled=controls)
        if state["error"] or state["stations_error"] or state["preferences_error"] or self.settings_error or state["busy"]:
            message = (state["error"] or state["stations_error"] or state["preferences_error"]
                       or self.settings_error or "Przełączanie…")
            if self.full_player:
                pg.draw.rect(self.canvas, (54, 42, 30), (368, 332, 404, 60), border_radius=8)
                self.wrapped_text(message, (380, 340), 16, 380, AMBER)
            else:
                pg.draw.rect(self.canvas, (54, 42, 30), (28, 374, 744, 24), border_radius=4)
                self.text(message, (36, 376), 14, AMBER, 727)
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
        if self.night or self.saver_active:
            if self.night:
                self.wake_until = tick + self.cfg["night"]["wake_seconds"]
            if self.player.snapshot()["state"] == "playing":
                self.full_player = True
            self.night = False
            self.saver_active = False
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
                        self.page = (self.player.snapshot()["station"] or 0) // 4
                elif action == "weather":
                    self.weather_details = not self.weather_details
                elif action == "fullscreen":
                    self.full_player = not self.full_player
                elif action == "settings":
                    self.settings_draft = dict(self.display_settings)
                    self.settings_error = ""
                    self.settings_open = True
                    self.settings_revision = self.preferences_document["revision"]
                elif action == "saver_enabled":
                    self.settings_draft["saver_enabled"] = not self.settings_draft["saver_enabled"]
                elif action == "saver_seconds":
                    self.settings_draft["saver_seconds"] = value
                elif action == "settings_cancel":
                    self.settings_open = False
                elif action == "settings_save":
                    if self.save_preferences(self.settings_draft, self.settings_revision):
                        self.display_settings = dict(self.settings_draft)
                        self.settings_open = False
                        self.saver_active = False
                else:
                    if action == "station":
                        self.station_list = False
                    self.player.submit(action, value)
                break

    def save_preferences(self, fields, revision):
        try:
            if self.settings_path is None:
                document = dict(self.preferences_document, **fields, revision=revision + 1)
            else:
                document = Preferences(self.settings_path, self.cfg).save(fields, revision)
        except PreferencesConflict:
            self.settings_error = "Ustawienia zmieniono w panelu. Otwórz je ponownie."
        except (OSError, ValueError):
            self.settings_error = "Nie zapisano ustawień. Spróbuj ponownie."
        else:
            self.preferences_document = document
            self.player.update(display_settings=document)
            self.settings_error = ""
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
            frames += 1
            if args.frames and frames >= args.frames:
                running = False
            clock.tick(2 if ui.night or ui.saver_active else 10)
        if args.screenshot:
            ui.pg.image.save(ui.canvas, args.screenshot)
    finally:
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
