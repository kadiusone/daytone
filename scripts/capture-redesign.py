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
from kadius_clock.player import PlaybackProgress, Player
from kadius_clock.stations import seed_stations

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
    parser.add_argument('--include-controls', action='store_true', help='Add menu and error states for DT-R03')
    parser.add_argument('--include-dashboard', action='store_true', help='Add date and weather cases for DT-R04')
    parser.add_argument('--include-notices', action='store_true', help='Add operation-specific notice cases for DT-R05')
    parser.add_argument('--include-progress', action='store_true', help='Add Spotify progress cases for DT-R06')
    args = parser.parse_args()
    OUT = args.output
    assert FONT.is_file(), f'Missing review font: {FONT}'
    screens = OUT / 'screens'
    screens.mkdir(parents=True, exist_ok=True)
    art = fixture_art()
    # Each entry is a fresh UI and Player. There are no background services in demo mode.
    cases = []

    def add(id, title, category, state=None, ui=None, preferences=None, ticks=(100,), night=False, note='', when=None, city=None):
        cases.append(dict(id=id, title=title, category=category, state=state or {}, ui=ui or {},
                          preferences=preferences or {}, ticks=ticks, night=night, note=note, when=when, city=city))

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
        note='Draft day_percent=65 and saver_seconds=120.')
    add('settings-error', 'Ustawienia · błąd zapisu', 'settings', ui=dict(settings_open=True, settings_error='Nie zapisano ustawień. Spróbuj ponownie.'))
    add('saver-clock-day', 'Wygaszacz · zegar w dzień', 'saver', dict(state='paused'), ticks=(100, 160))
    add('saver-clock-night', 'Wygaszacz · zegar w nocy', 'saver', dict(state='paused'), night=True)
    add('saver-music', 'Wygaszacz · muzyka', 'saver', music, ticks=(100, 160))
    add('saver-music-night', 'Wygaszacz · muzyka w nocy', 'saver', music, night=True)
    add('saver-protection-clock', 'Ochrona · przesunięty zegar', 'saver', dict(state='paused'), preferences=dict(protection_enabled=True), ticks=(100, 160, 220))
    add('saver-protection-music', 'Ochrona · przesunięta muzyka', 'saver', music, preferences=dict(protection_enabled=True), ticks=(100, 160, 220))
    add('saver-blank', 'Ochrona · całkowite wygaszenie', 'saver', dict(state='paused'), preferences=dict(protection_enabled=True, blank_after_minutes=15), ticks=(100, 1000), note='Intentionally fully black; playback is paused. Playing must remain visible.')
    if args.include_controls:
        add('controls-more', 'Spotify · Więcej', 'controls', music, dict(more_open=True))
        add('controls-more-busy', 'Spotify · Więcej podczas zapisu', 'controls',
            dict(music, busy=True), dict(more_open=True))
        add('controls-fullplayer-error', 'Pełny player · komunikat błędu', 'controls',
            dict(music, error='Nie udało się wykonać polecenia. Sprawdź połączenie.'), dict(full_player=True))

    if args.include_dashboard:
        unknown = dict(stale, temperature_2m=-12, weather_code=999, fetched_at=STAMP)
        city = 'Nowe Miasto nad Pilicą i okolice'
        monday = DAY.replace(month=10, day=26)
        wednesday = DAY.replace(day=25)
        add('dashboard-long-date', 'Długi poniedziałek i nieznany kod pogody', 'dashboard',
            dict(music, weather=dict(unknown, fetched_at=monday.timestamp())), when=monday, city=city)
        add('weather-long-city-details', 'Długie miasto w szczegółach pogody', 'weather',
            dict(weather=dict(unknown, fetched_at=wednesday.timestamp())), dict(weather_details=True),
            when=wednesday, city=city)

    if args.include_notices:
        retry_id = seed_stations(load_config(ROOT / 'config/clock.json')['stations'])[0]['id']
        failed = dict(radio, state='stopped', station_retry=retry_id,
                      station_play_error='Nie udało się połączyć ze stacją.')
        add('notice-radio-retry', 'Radio · ponów połączenie', 'notices', failed)
        add('notice-radio-retry-busy', 'Radio · ponawianie w toku', 'notices', dict(failed, audio_pending=True))
        add('notice-radio-removed', 'Radio · usunięta stacja', 'notices', dict(failed, stations=[], station=None))
        add('notice-settings-retry', 'Ustawienia · ponów zapis', 'notices',
            ui=dict(settings_open=True, settings_error='Nie zapisano ustawień.', settings_retry=True))
        add('notice-settings-conflict', 'Ustawienia · konflikt rewizji', 'notices',
            ui=dict(settings_open=True, settings_conflict=True,
                    settings_error='Ustawienia zmieniono w panelu. Otwórz je ponownie.'))
        add('notice-spotify-oauth', 'Spotify · autoryzacja', 'notices',
            dict(music, error='Ponownie autoryzuj Spotify na komputerze.'))
        add('notice-spotify-limit', 'Spotify · limit API', 'notices',
            dict(music, error='Limit Spotify. Poczekaj chwilę.'))

    if args.include_progress:
        progress = PlaybackProgress('demo-track', 'demo-device', 46000, 212000, True, 100)
        playing = dict(music, state='playing', playback_progress=progress)
        add('progress-playing', 'Spotify · rzeczywisty postęp', 'progress', playing, ticks=(100, 105))
        add('progress-zero', 'Spotify · początek odtwarzania', 'progress',
            dict(playing, playback_progress=progress._replace(progress_ms=0)))
        add('progress-paused', 'Spotify · zatrzymany postęp na pauzie', 'progress',
            dict(playing, state='paused', playback_progress=progress._replace(playing=False)), ticks=(100, 105))
        add('progress-stale', 'Spotify · pozycja nieaktualna', 'progress',
            dict(playing, spotify_sampled_at=100), ticks=(100, 116))
        add('progress-fullplayer', 'Spotify · postęp w pełnym odtwarzaczu', 'progress',
            playing, dict(full_player=True), ticks=(100, 108))
        add('progress-restricted', 'Spotify · tylko dozwolone akcje', 'progress',
            dict(playing, spotify_commands=frozenset({'pause', 'previous'})))
        add('progress-soloist-unknown', 'Soloist · działa bez danych o pozycji', 'progress',
            dict(music, state='playing', spotify_commands=frozenset({'pause', 'volume'})))
        add('progress-episode', 'Spotify · postęp odcinka podcastu', 'progress',
            dict(playing, title='Odcinek podcastu', artist='Audycja przykładowa',
                 playback_progress=progress._replace(item_id='demo-episode', duration_ms=1712000)),
            dict(full_player=True), ticks=(100, 112))

    manifest = []
    for case in cases:
        cfg = load_config(ROOT / 'config/clock.json')
        if case['city']:
            cfg['weather']['city'] = case['city']
        now = case['when'] or (NIGHT if case['night'] else DAY)
        player = Player(cfg, demo=True)
        ui = None
        try:
            with patch('kadius_clock.app.time.time', return_value=case['when'].timestamp() if case['when'] else STAMP):
                player.start()
                player.update(**case['state'])
                document = dict(player.snapshot()['display_settings'], **case['preferences'])
                player.update(display_settings=document)
                ui = UI(cfg, player, windowed=True)
                ui.fonts = {size: ui.pg.font.Font(str(FONT), size) for size in ui.fonts}
                for key, value in case['ui'].items():
                    setattr(ui, key, value)
                if case['id'] in ('settings-unsaved', 'notice-settings-retry', 'notice-settings-conflict'):
                    ui.settings_draft.update(day_percent=65, saver_seconds=120)
                for tick in case['ticks']:
                    with patch('kadius_clock.app.time.monotonic', return_value=tick):
                        ui.render(now)
                if case['category'] == 'saver':
                    assert ui.saver_active or ui.night
                if case['id'] == 'saver-blank':
                    assert ui.screen_blank
                filename = f"screens/{case['id']}.png"
                ui.pg.image.save(ui.canvas, str(OUT / filename))
                assert Image.open(OUT / filename).size == (800, 480)
                snapshot = player.snapshot()
                state = {key: snapshot[key] for key in ('source', 'state', 'title', 'artist', 'api', 'busy', 'error', 'stations_error')}
                sample = snapshot['playback_progress']
                if case['category'] == 'progress':
                    state.update(playback_progress=sample._asdict() if sample else None,
                                 spotify_commands=sorted(snapshot['spotify_commands']))
                state.update(ui=case['ui'], preferences=case['preferences'], ticks=case['ticks'],
                             time=now.isoformat(), station_count=len(snapshot['stations']), city=cfg['weather']['city'],
                             weather=snapshot['weather'], art='synthetic-fixture' if snapshot['art'] else 'none',
                             saver_active=ui.saver_active, night=ui.night, screen_blank=ui.screen_blank)
                note = 'Offline demo fixtures. Synthetic geometric cover; not real media artwork.' if snapshot['art'] else 'Offline demo fixtures; native renderer fallback artwork and initials.'
                hitboxes = [dict(rect=list(rect), action=action, value=value)
                            for rect, action, value in ui.buttons]
                manifest.append(dict(id=case['id'], title=case['title'], category=case['category'],
                                     filename=filename, state=state, hitboxes=hitboxes,
                                     note=(note+' '+case['note']).rstrip()))
        finally:
            player.close()
            if ui:
                ui.station_logos.close()
                ui.pg.quit()
    (OUT / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
    print(f'{len(manifest)} captures: {screens}')


if __name__ == '__main__':
    main()
