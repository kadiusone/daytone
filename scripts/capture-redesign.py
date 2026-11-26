#!/usr/bin/env python3
"""Capture the current renderer offline; fixtures are review material, not live data."""
import io
import argparse
import json
import os
from pathlib import Path
import sys
from datetime import datetime
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.update(SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy', PYGAME_HIDE_SUPPORT_PROMPT='1')
from PIL import Image, ImageDraw
from kadius_clock.app import UI
from kadius_clock.core import load_config
from kadius_clock.player import Player

OUT = ROOT / 'docs/redesign-2026-11-24'
FONT = Path('/tmp/daytone-review-DejaVuSans.ttf')
DAY = datetime(2026, 11, 24, 12, 34)
NIGHT = DAY.replace(hour=23)
STAMP = DAY.timestamp()


def fixture_art():
    image = Image.new('RGB', (320, 320), '#173d43')
    draw = ImageDraw.Draw(image)
    draw.ellipse((45, 45, 275, 275), fill='#9ec9aa')
    draw.rectangle((155, 25, 165, 295), fill='#173d43')
    draw.text((20, 298), 'SYNTHETIC UI FIXTURE', fill='white')
    stream = io.BytesIO()
    image.save(stream, format='PNG')
    return stream.getvalue()


def main():
    global OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=OUT)
    OUT = parser.parse_args().output
    assert FONT.is_file(), f'Missing review font: {FONT}'
    screens = OUT / 'screens'
    screens.mkdir(parents=True, exist_ok=True)
    art = fixture_art()
    # Each entry is a fresh UI and Player. There are no background services in demo mode.
    cases = []

    def add(id, title, category, state=None, ui=None, preferences=None, ticks=(100,), night=False, note=''):
        cases.append(dict(id=id, title=title, category=category, state=state or {}, ui=ui or {},
                          preferences=preferences or {}, ticks=ticks, night=night, note=note))

    music = dict(title='A moment of calm', artist='Daytone / demo interfejsu', art=art)
    radio = dict(source='radio', state='playing', title='Groove Salad', artist='Radio internetowe')
    add('dashboard-spotify-idle', 'Spotify · oczekiwanie', 'dashboard',
        dict(state='stopped', title='Wybierz Daytone w Spotify', artist='Spotify Connect • Premium'))
    add('dashboard-spotify-playing', 'Spotify · odtwarzanie', 'dashboard', dict(music, state='playing'))
    add('dashboard-spotify-paused', 'Spotify · pauza', 'dashboard', dict(music, state='paused'))
    add('dashboard-spotify-no-api', 'Spotify · sterowanie telefonem', 'dashboard', dict(music, state='playing', api=False))
    add('dashboard-radio-playing', 'Radio · odtwarzanie', 'dashboard', dict(radio, title='Synthetic radio session', artist='Demo wykonawca', art=art))
    add('dashboard-radio-stopped', 'Radio · zatrzymane', 'dashboard', dict(radio, state='stopped'))
    add('dashboard-radio-no-metadata', 'Radio · bez metadanych', 'dashboard', radio)
    add('dashboard-busy', 'Przełączanie źródła', 'dashboard', dict(busy=True))
    add('dashboard-error', 'Błąd odtwarzania', 'dashboard', dict(error='Nie można uruchomić radia. Spróbuj ponownie.'))
    add('fullplayer-radio', 'Pełny odtwarzacz · radio', 'fullplayer', dict(radio, art=art), dict(full_player=True))
    add('fullplayer-spotify', 'Pełny odtwarzacz · Spotify', 'fullplayer', music, dict(full_player=True))
    add('fullplayer-long-title', 'Pełny odtwarzacz · długi tekst', 'fullplayer',
        dict(music, title='Bardzo długi tytuł utworu do sprawdzenia zawijania tekstu oraz końcowego wielokropka na małym ekranie',
             artist='Długa nazwa wykonawcy i współpracujących artystów — sesja demonstracyjna'), dict(full_player=True))
    add('fullplayer-no-art', 'Pełny odtwarzacz · brak okładki', 'fullplayer', dict(music, art=None), dict(full_player=True))
    add('fullplayer-no-api', 'Pełny odtwarzacz · brak API', 'fullplayer', dict(music, api=False), dict(full_player=True))
    add('weather-details', 'Pogoda · szczegóły', 'weather', ui=dict(weather_details=True))
    add('weather-offline', 'Pogoda · brak danych', 'weather', dict(weather={}))
    add('weather-offline-details', 'Pogoda · szczegóły bez danych', 'weather', dict(weather={}), dict(weather_details=True))
    stale = dict(temperature_2m=8, apparent_temperature=6, weather_code=2, wind_speed_10m=11, fetched_at=STAMP-7200)
    add('weather-stale', 'Pogoda · nieaktualna', 'weather', dict(weather=stale))
    add('weather-stale-details', 'Pogoda · nieaktualne szczegóły', 'weather', dict(weather=stale), dict(weather_details=True))
    stations = [dict(id=f'fixture-{i}', name=name, url=f'https://example.invalid/{i}', cover='') for i, name in enumerate([
        'Groove Salad', 'Drone Zone', 'Secret Agent', 'DEF CON', 'Demonstracyjna stacja z bardzo długą nazwą',
        'Radio Jazz', 'Ambient Studio', 'Klasyka', 'Elektronika', 'Nocna audycja', 'Muzyka filmowa', 'Radio lokalne', 'Ostatnia stacja'])]
    for layout in ('list', 'tiles', 'dense'):
        add('stations-'+layout, 'Stacje · '+layout, 'stations', dict(radio, stations=stations), dict(station_list=True), dict(station_layout=layout))
    add('stations-page-2', 'Stacje · druga strona', 'stations', dict(radio, stations=stations, station=6), dict(station_list=True, page=1))
    add('stations-stopped', 'Stacje · wybrana i zatrzymana', 'stations', dict(radio, state='stopped', stations=stations), dict(station_list=True))
    add('stations-empty', 'Stacje · pusta lista', 'stations', dict(stations=[], station=None), dict(station_list=True))
    add('stations-error', 'Stacje · błąd odczytu', 'stations', dict(radio, stations_error='Nie można odczytać listy stacji. Zachowano konfigurację.'), dict(station_list=True))
    for page, name in enumerate(('general', 'brightness', 'protection', 'stations')):
        add('settings-'+name, 'Ustawienia · '+name, 'settings', ui=dict(settings_open=True, settings_page=page))
    add('settings-unsaved', 'Ustawienia · niezapisane zmiany', 'settings', ui=dict(settings_open=True),
        note='Draft day_percent=65 and saver_seconds=120; renderer has no explicit unsaved indicator.')
    add('settings-error', 'Ustawienia · błąd zapisu', 'settings', ui=dict(settings_open=True, settings_error='Nie zapisano ustawień. Spróbuj ponownie.'))
    add('saver-clock-day', 'Wygaszacz · zegar w dzień', 'saver', dict(state='paused'), ticks=(100, 160))
    add('saver-clock-night', 'Wygaszacz · zegar w nocy', 'saver', dict(state='paused'), night=True)
    add('saver-music', 'Wygaszacz · muzyka', 'saver', music, ticks=(100, 160))
    add('saver-music-night', 'Wygaszacz · muzyka w nocy', 'saver', music, night=True)
    add('saver-protection-clock', 'Ochrona · przesunięty zegar', 'saver', dict(state='paused'), preferences=dict(protection_enabled=True), ticks=(100, 160, 220))
    add('saver-protection-music', 'Ochrona · przesunięta muzyka', 'saver', music, preferences=dict(protection_enabled=True), ticks=(100, 160, 220))
    add('saver-blank', 'Ochrona · całkowite wygaszenie', 'saver', dict(state='paused'), preferences=dict(protection_enabled=True, blank_after_minutes=15), ticks=(100, 1000), note='Intentionally fully black; playback is paused. Playing must remain visible.')

    manifest = []
    for case in cases:
        cfg = load_config(ROOT / 'config/clock.json')
        player = Player(cfg, demo=True)
        ui = None
        try:
            with patch('kadius_clock.app.time.time', return_value=STAMP):
                player.start()
                player.update(**case['state'])
                document = dict(player.snapshot()['display_settings'], **case['preferences'])
                player.update(display_settings=document)
                ui = UI(cfg, player, windowed=True)
                ui.fonts = {size: ui.pg.font.Font(str(FONT), size) for size in ui.fonts}
                for key, value in case['ui'].items():
                    setattr(ui, key, value)
                if case['id'] == 'settings-unsaved':
                    ui.settings_draft.update(day_percent=65, saver_seconds=120)
                for tick in case['ticks']:
                    with patch('kadius_clock.app.time.monotonic', return_value=tick):
                        ui.render(NIGHT if case['night'] else DAY)
                if case['category'] == 'saver':
                    assert ui.saver_active or ui.night
                if case['id'] == 'saver-blank':
                    assert ui.screen_blank
                filename = f"screens/{case['id']}.png"
                ui.pg.image.save(ui.canvas, str(OUT / filename))
                assert Image.open(OUT / filename).size == (800, 480)
                snapshot = player.snapshot()
                state = {key: snapshot[key] for key in ('source', 'state', 'title', 'artist', 'api', 'busy', 'error', 'stations_error')}
                state.update(ui=case['ui'], preferences=case['preferences'], ticks=case['ticks'],
                             time=(NIGHT if case['night'] else DAY).isoformat(), station_count=len(snapshot['stations']),
                             weather=snapshot['weather'], art='synthetic-fixture' if snapshot['art'] else 'none',
                             saver_active=ui.saver_active, night=ui.night, screen_blank=ui.screen_blank)
                note = 'Offline demo fixtures. Synthetic geometric cover; not real media artwork.' if snapshot['art'] else 'Offline demo fixtures; native renderer fallback artwork and initials.'
                manifest.append(dict(id=case['id'], title=case['title'], category=case['category'], filename=filename, state=state, note=note+' '+case['note']))
        finally:
            player.close()
            if ui:
                ui.station_logos.close()
                ui.pg.quit()
    (OUT / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
    print(f'{len(manifest)} captures: {screens}')


if __name__ == '__main__':
    main()
