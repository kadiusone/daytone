# Weryfikacja — 18 listopada 2026

## Wykonane lokalnie

Środowisko: macOS arm64, Python 3.9.6, Pygame 2.6.1 / SDL 2.28.4, Pillow 11.3.0. Zależności pobrane do lokalnego `.venv`; system docelowy będzie korzystał z pakietów APT.

- **31 testów `unittest`**: harmonogram (przez północ, granice i przedział dzienny), walidacja konfiguracji, podświetlenie na symulowanym sysfs, atomowy zapis tokenów i uprawnienia, parser MPD/ICY/UTF-8, ACK i rozłączenie, wykluczenie źródeł i zachowanie przy błędzie zatrzymania Raspotify, brak fałszywego stanu „gra” po błędzie MPD, radio stop/wznowienie, głośność i zawijanie listy, utrzymanie metadanych po restarcie UI, hook sink/running, unieważnienie starej okładki, cache pogody offline, limit odpowiedzi HTTP, jednoznaczne wskazanie urządzenia Spotify, ignorowanie innych urządzeń, Retry-After, demo bez I/O, renderowanie UI, dotyk i wybudzanie.
- Kompilacja wszystkich plików Python przez `compileall`.
- `bash -n` instalatora i diagnostyki; `install.sh --dry-run` bez zmian systemowych.
- Smoke aplikacji: SDL dummy, trzy klatki, zapis PNG, poprawne zakończenie.
- Obejrzane renderingi 800×480: Spotify, radio oraz noc. `docs/preview.png` przedstawia dane demo.
- Pygame nie inicjalizuje miksera audio (sprawdzone testem).
- **Żywe API pogody Kielce** odpowiedziało poprawnymi polami temperatury, odczuwalnej, kodu WMO i wiatru.
- **Cztery żywe strumienie SomaFM**: Groove Salad, Drone Zone, Secret Agent i DEF CON zwróciły HTTP 200, `audio/mpeg`; z każdego odczytano 2048 bajtów. To sprawdzenie transportu, nie dekodowania ani odsłuchu. Powtórzenie: `python3 scripts/check_network.py`.
- Porównano konfigurację Raspotify i semantykę zdarzeń z aktualnymi źródłami upstream. Zweryfikowano dokumentację MPD, SDL KMSDRM, Raspberry Pi i Spotify Web API. Odnośniki w README.

## Wymagające urządzenia/konta

Nie uruchomiono instalatora na Raspberry Pi ani usług Linux. Lokalny Docker nie miał działającego demona, więc nie wykonano także walidacji jednostek przez `systemd-analyze` ani prawdziwego MPD w kontenerze. Testy protokołu MPD używają symulowanych odpowiedzi. CI zostało przygotowane, lecz jego zdalnego uruchomienia nie potwierdzono.

Do potwierdzenia na docelowym Pi: pakiety APT/Raspotify, start systemd po zimnym rozruchu, dostęp użytkownika do DRM master i aktywnego VT, tryb 800×480, kalibracja dotyku konkretnego panelu, ALSA dmix między dwoma użytkownikami, realne odtwarzanie jack, pomiar RAM/CPU/temperatury i próba 24 h. Bez danych modelu panelu nie można potwierdzić jego sterownika ani podświetlenia.

Nie podłączano konta Spotify, nie wykonywano OAuth ani prawdziwego Spotify Connect. Lokalne testy potwierdzają kontrakt żądań API i bezpieczne wskazywanie urządzenia, nie zgodność konta z serwisem. Obecny upstream Raspotify opisuje problemy zgodności po zmianach Spotify. Premium, poprawny kod i działające radio nie są dowodem działania Spotify. Procedura odbioru i diagnozy jest w README.
