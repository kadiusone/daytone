#!/usr/bin/env python3
"""Render offline UI review fixtures, without audio, network or production data."""
import os
import sys
import argparse
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ['SDL_VIDEODRIVER'] = 'dummy'
os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'

from PIL import Image, ImageDraw, ImageFont
from kadius_clock.app import UI
from kadius_clock.core import load_config
from kadius_clock.player import Player


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--font', type=Path, help='Use the device font when rendering on another platform')
    args = parser.parse_args()
    target = ROOT / 'docs/ui-review-2026-11-24/stations'
    target.mkdir(parents=True, exist_ok=True)
    cfg = load_config(ROOT / 'config/clock.json')
    player = Player(cfg, demo=True)
    ui = UI(cfg, player, windowed=True)
    if args.font:
        ui.fonts = {size: ui.pg.font.Font(str(args.font), size) for size in ui.fonts}
    names = ['Groove Salad', 'Drone Zone', 'Secret Agent', 'DEF CON',
             'Polskie Radio — Muzyka na długi wieczór', 'Żółć i Łódź — kultura',
             'Jazz & Soul', 'Radio bez logotypu', 'Nocna fala', 'Radio Warszawa',
             'Klasyka', 'Muzyka filmowa', 'Stacja na kolejnej stronie']
    stations = [dict(id=f'{i:032x}', name=name, url=f'https://example.com/radio/{i}',
                     cover=f'https://example.com/logo/{i}' if i % 4 != 3 else '') for i, name in enumerate(names)]
    player.update(stations=stations, station=0, source='radio', state='playing')
    # Deliberately synthetic logo fixtures of different aspect ratios; no catalog access.
    colors = ['#b9dcca', '#a3c7d6', '#e5c692', '#d8a5ab']
    for i, station in enumerate(stations):
        if not station['cover']:
            continue
        size = [(64, 64), (64, 28), (28, 64)][i % 3]
        logo = Image.new('RGBA', size, colors[i % 4])
        draw = ImageDraw.Draw(logo)
        draw.text((size[0] // 2, size[1] // 2), str(i + 1), fill='#10221b', anchor='mm',
                  font=ImageFont.truetype(str(args.font), 18) if args.font else ImageFont.load_default())
        ui.station_logos.entries[station['cover']] = ((size, logo.tobytes()), 0)
    ui.station_list = True
    now = datetime(2026, 11, 24, 12)
    try:
        for layout in ('list', 'tiles', 'dense'):
            current = player.snapshot()['display_settings']
            player.update(display_settings=dict(current, station_layout=layout, revision=current['revision'] + 1))
            ui.page = 0
            ui.render(now)
            ui.pg.image.save(ui.canvas, str(target / f'{layout}.png'))
        player.update(error='Nie można połączyć się ze stacją. Wybierz inną lub spróbuj ponownie.')
        ui.render(now)
        ui.pg.image.save(ui.canvas, str(target / 'dense-error.png'))
        player.update(error='', state='stopped')
        ui.render(now)
        ui.pg.image.save(ui.canvas, str(target / 'dense-stopped.png'))
        player.update(stations=[], station=None)
        ui.render(now)
        ui.pg.image.save(ui.canvas, str(target / 'empty.png'))
        ui.settings_open = True
        ui.settings_page = 3
        ui.settings_draft = dict(player.snapshot()['display_settings'])
        ui.render(now)
        ui.pg.image.save(ui.canvas, str(target / 'settings.png'))
    finally:
        ui.station_logos.close()
        ui.pg.quit()
    print(target)


if __name__ == '__main__':
    main()
