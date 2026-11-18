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

from .core import Backlight, is_night, load_config, weather_description
from .player import Player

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
        pygame.display.set_caption("KADIUS Music Clock")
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
                      for size in (14, 16, 18, 20, 24, 28, 32, 70, 84, 116)}
        self.buttons = []
        self.page = 0
        self.night_override = None
        self.wake_until = 0
        self.night = False
        self.backlight = Backlight(cfg["backlight"])
        self.last_art = None
        self.art_surface = None
        self.backlight_failed = False

    def text(self, value, pos, size=18, color=TEXT, width=None):
        value = str(value).replace("\n", " ")
        font = self.fonts[size]
        if width and font.size(value)[0] > width:
            while value and font.size(value + "…")[0] > width:
                value = value[:-1]
            value += "…"
        self.canvas.blit(font.render(value, True, color), pos)

    def button(self, rect, label, action, value=None, selected=False, enabled=True):
        pg = self.pg
        rect = pg.Rect(rect)
        pg.draw.rect(self.canvas, ACCENT if selected else PANEL, rect, border_radius=12)
        color = BG if selected else TEXT if enabled else (75, 91, 95)
        label_surface = self.fonts[18].render(label, True, color)
        self.canvas.blit(label_surface, label_surface.get_rect(center=rect.center))
        if enabled:
            self.buttons.append((rect, action, value))

    def render(self, now=None):
        pg = self.pg
        now = now or datetime.now(ZoneInfo(self.cfg["timezone"]))
        state = self.player.snapshot()
        raw = state["art"]
        if raw != self.last_art:
            self.art_surface = pg.image.load(io.BytesIO(raw)).convert() if raw else None
            self.last_art = raw
        scheduled = is_night(now, self.cfg["night"]["start"], self.cfg["night"]["end"])
        desired = scheduled if self.night_override is None else self.night_override
        self.night = desired and time.monotonic() >= self.wake_until
        try:
            self.backlight.set_night(self.night)
        except OSError:
            if not self.backlight_failed:
                logging.warning("Backlight unavailable; using visual night mode")
                self.backlight_failed = True
        self.canvas.fill((0, 0, 0) if self.night else BG)
        self.buttons = []
        if self.night:
            for value, size, y, color in ((now.strftime("%H:%M"), 116, 142, (78, 83, 78)),
                                          (now.strftime("%d.%m.%Y"), 20, 290, (62, 66, 63)),
                                          ("Dotknij, aby obudzić ekran", 16, 425, (53, 59, 55))):
                self.text(value, ((800 - self.fonts[size].size(value)[0]) // 2, y), size, color)
            self.present()
            return
        self.text("K A D I U S", (28, 18), 20, ACCENT)
        self.text("MUSIC CLOCK", (168, 24), 14, MUTED)
        mode = "Noc: auto" if self.night_override is None else "Noc: wł." if self.night_override else "Noc: wył."
        self.button((648, 12, 124, 44), mode, "night")
        pg.draw.line(self.canvas, (43, 57, 62), (28, 68), (772, 68))
        self.text(now.strftime("%H:%M"), (24, 76), 84)
        days = ("poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela")
        self.text(f"{days[now.weekday()]} / {now:%d.%m.%Y}", (30, 177), 18, MUTED, 355)
        weather = state["weather"]
        self.text(self.cfg["weather"]["city"].upper(), (30, 224), 16, ACCENT)
        if weather:
            stale = time.time() - weather.get("fetched_at", 0) > self.cfg["weather"]["interval"] * 2
            self.text(f'{weather["temperature_2m"]:.0f}°', (27, 244), 70)
            self.text(weather_description(weather["weather_code"]), (157, 254), 18, TEXT, 215)
            self.text(f'Odcz. {weather["apparent_temperature"]:.0f}° · {weather["wind_speed_10m"]:.0f} km/h',
                      (157, 284), 16, MUTED, 216)
            stamp = datetime.fromtimestamp(weather.get("fetched_at", 0), ZoneInfo(self.cfg["timezone"]))
            self.text(("Nieaktualne / " if stale else "Aktualizacja / ") + stamp.strftime("%H:%M"),
                      (30, 328), 14, AMBER if stale else MUTED)
        else:
            self.text("Pogoda niedostępna", (30, 260), 24, MUTED)
            self.text("Zegar działa również bez sieci", (30, 305), 16, MUTED)
        self.text("Dane pogodowe: Open-Meteo.com", (30, 355), 14, MUTED)
        pg.draw.line(self.canvas, (43, 57, 62), (398, 88), (398, 374))
        self.button((422, 86, 169, 46), "RADIO", "station", state["station"], state["source"] == "radio")
        self.button((603, 86, 169, 46), "SPOTIFY", "spotify", selected=state["source"] == "spotify")
        if state["source"] == "radio":
            stations = self.cfg["stations"]
            pages = (len(stations) + 3) // 4
            self.page %= pages
            for slot, station in enumerate(stations[self.page * 4:self.page * 4 + 4]):
                index = self.page * 4 + slot
                self.button((422 + (slot % 2) * 181, 146 + (slot // 2) * 55, 169, 48),
                            station["name"][:17], "station", index, index == state["station"])
            if pages > 1:
                self.button((652, 259, 120, 44), f"Stacje {self.page + 1}/{pages}", "page")
            title_x = 422
            if self.art_surface:
                self.canvas.blit(pg.transform.smoothscale(self.art_surface, (56, 56)), (422, 309))
                title_x = 490
            self.text(state["title"], (title_x, 310), 24, TEXT, 772 - title_x)
            self.text(state["artist"], (title_x, 345), 16, MUTED, 772 - title_x)
        else:
            if self.art_surface:
                self.canvas.blit(pg.transform.smoothscale(self.art_surface, (152, 152)), (422, 148))
            else:
                pg.draw.rect(self.canvas, PANEL, (422, 148, 152, 152), border_radius=16)
                for radius in (56, 40, 24):
                    pg.draw.circle(self.canvas, (48, 74, 65), (498, 224), radius, 2)
                pg.draw.circle(self.canvas, ACCENT, (498, 224), 7)
            self.text("SPOTIFY CONNECT", (594, 155), 14, ACCENT)
            self.text("GRA" if state["state"] == "playing" else "GOTOWY / PAUZA", (594, 184), 16, MUTED)
            self.text("Premium · ta sama sieć", (594, 215), 14, MUTED, 180)
            self.text("Sterowanie: " + ("ekran + telefon" if state["api"] else "telefon"), (594, 244), 14, MUTED, 180)
            self.text(state["title"], (422, 313), 24, TEXT, 350)
            self.text(state["artist"], (422, 348), 16, MUTED, 350)
        controls = state["source"] == "radio" or state["api"]
        self.button((28, 402, 68, 56), "|<", "previous", enabled=controls)
        self.button((108, 402, 140, 56), "PAUZA" if state["state"] == "playing" and state["source"] == "spotify"
                    else "STOP" if state["state"] == "playing" else "GRAJ", "toggle", selected=True, enabled=controls)
        self.button((260, 402, 68, 56), ">|", "next", enabled=controls)
        self.button((340, 402, 94, 56), "STOP", "stop")
        self.button((494, 402, 62, 56), "−", "volume", -5, enabled=controls)
        self.text(f'{state["volume"]}%', (571, 418), 20, TEXT)
        self.button((644, 402, 62, 56), "+", "volume", 5, enabled=controls)
        self.text("VOL", (724, 423), 14, MUTED)
        if state["error"] or state["busy"]:
            pg.draw.rect(self.canvas, (54, 42, 30), (28, 374, 744, 24), border_radius=4)
            self.text(state["error"] or "Przełączanie…", (36, 376), 14, AMBER, 727)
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
        if self.night:
            self.wake_until = time.monotonic() + self.cfg["night"]["wake_seconds"]
            self.night = False
            return  # Waking touch never also activates a control.
        for rect, action, value in self.buttons:
            if rect.collidepoint(position):
                if action == "night":
                    self.night_override = {None: True, True: False, False: None}[self.night_override]
                    self.wake_until = 0
                elif action == "page":
                    self.page += 1
                else:
                    self.player.submit(action, value)
                break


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
            clock.tick(2 if ui.night else 10)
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
