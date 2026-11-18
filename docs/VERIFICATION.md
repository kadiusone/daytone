# Weryfikacja — 18 listopada 2026

## Testy automatyczne

**44 testy unittest przeszły lokalnie i na docelowym Raspberry Pi 3B+.**

- Mac: Python 3.9.6, Pygame 2.6.1 / SDL 2.28.4, Pillow 11.3.0.
- Pi: Raspbian 13/Trixie armhf, Python 3.13.5, Pygame 2.6.1 / SDL 2.32.4, pakiety APT.
- 31 testów logiki zegara, nocy, konfiguracji, MPD/ICY, wykluczania odtwarzaczy, błędów usług, OAuth/wyboru urządzenia, Retry-After, pogody, uprawnień plików, obrazów i UI.
- 7 dodatkowych testów: układ fb_var_screeninfo, konwersja RGB565 z zachowaniem paddingu, skalowanie/clamping dotyku, parser binarnych zdarzeń evdev, jeden klik na kontakt, ignorowanie drugiego palca i utrata zdarzeń.
- 6 testów Soloist: metadane i okładka, głośność zero, bezpieczny loopback, błąd CLI, wykluczenie źródeł i regresja stabilności stanu między odczytami.
- Testy UI mają SDL dummy; nie odtwarzają dźwięku i nie sterują kontem Spotify.
- compileall, bash -n, instalator --dry-run i kontrola whitespace przeszły lokalnie. systemd-analyze verify jednostki UI na Pi zakończyło się bez błędu.
- CI Linux przygotowano, ale zdalnego uruchomienia GitHub Actions nie potwierdzono.

## Faktyczne uruchomienie na Pi

Użytkownik uruchomił instalator i zrestartował Pi. Pierwszą instalację zatrzymał wadliwy mirror Raspbian; po skierowaniu repozytorium na https://archive.raspbian.org/raspbian instalacja zakończyła się sukcesem.

Pierwszy start ujawnił brak bibliotek EGL. Dodanie libegl1, libegl-mesa0, libgles2 i libgl1-mesa-dri usunęło wyjątek EGL not initialized; instalator już wymienia te pakiety jawnie. Następnie SDL KMSDRM nadal dawało czarny ekran mimo poprawnej klatki w pamięci. Próba LIBGL_ALWAYS_SOFTWARE=1 kończyła się SIGSEGV; wycofano ją. Próba Pygame SCALED również nie wyświetliła obrazu. To zaobserwowane objawy, nie przypisanie błędu konkretnemu komponentowi upstream.

Diagnostyka przez SSH potwierdziła:

- DSI-1 connected, aktywny tryb 800×480/60 Hz, sterownik jądra vc4-kms-v3d.
- Panel dotykowy 10-0038 generic ft5x06 (79), /dev/input/event0.
- /dev/fb0: 800×480, RGB565, stride 1600; dostęp grupy video.
- Niezależny wzorzec modetest był widoczny — użytkownik potwierdził kolory/wzór.
- Bezpośredni biały obraz framebuffera był widoczny — użytkownik potwierdził biały ekran.
- Nowy backend framebuffer działa jako kadius, bez root. Użytkownik potwierdził pełny obraz i fizyczny dotyk; odpowiadające komendy źródeł są widoczne w journald i MPD.
- Test ALSA przez dmix blokował się nawet dla jednosekundowego WAV. Bezpośredni test na Headphones był słyszalny. Usunięto dmix z nazwanego PCM, pozostawiono plug oraz wykluczanie źródeł przez aplikację.
- Użytkownik potwierdził słyszalne radio po poprawce. MPD zwraca playing i metadane stacji. Regulacja i przełączanie stacji wywoływane są dotykiem.
- Raspotify jest inactive podczas radia, active po wyborze Spotify; discovery opublikowane przez librespot 0.8.0. Połączenie z kontem i próba odtwarzania zostały wykonane: odbiornik był widoczny, ale utwory były pomijane z audio key error 0 1. Zainstalowane Raspotify 0.48.4 / librespot 0.8.0 jest aktualnym oficjalnym wydaniem; błąd odpowiada otwartemu problemowi upstream #1649. Odtwarzania Spotify nie uznajemy za działające. OAuth Web API nie było konfigurowane.
- Pogoda Kielce pobrana również przez Pi i zapisana jako ostatnie poprawne dane.
- Krótkie odczyty UI: około 47 MB RSS, około 24–37% jednego rdzenia w trybie dziennym. Cały system: około 172–183 MiB użytej pamięci z 920 MiB, swap 0 B, get_throttled=0x0. To próbki, nie pomiary szczytowe.
- Kontroler pamięci cgroups nie był aktywny na tej karcie; limity MemoryHigh/MemoryMax nie były egzekwowane.

## Pozostały odbiór

Do potwierdzenia: próba 24 h i szczytowy RAM/CPU/temperatura. OAuth Web API dotyczy tylko starego backendu Raspotify i nie jest wymagane przez Soloist. Automatyczne sterowanie fizyczną jasnością panelu nie zostało jeszcze zaakceptowane.

Pliki aplikacji i profil framebuffer wdrożono do /opt/kadius oraz /etc/kadius/display.env; projekt roboczy na Pi również zsynchronizowano. Kopie wcześniejszych konfiguracji pozostały jako app.py.before-fbdev i asound.conf.before-dmix-fix. Harmonogram nocy wyłączono na potrzeby odbioru ekranu, następnie przywrócono oryginalną konfigurację z /etc/kadius/clock.json.before-display-test.

## Migracja do oficjalnego Soloist

Po zatwierdzeniu przez użytkownika zainstalowano Soloist 1.3.10.83, build 20261118, ARM32. Użytkownik zapisał własny klucz lokalnie bez echa przez dedykowany skrypt. Klucz pozostaje root/0600 poza repozytorium, przekazywany przez systemd LoadCredential; nie wypisano go w narzędziach ani czacie. Oficjalny daemon otrzymuje klucz jako argument, dlatego pełne argumenty procesu należy traktować jako prywatne.

Prywatny PulseAudio wykorzystuje gniazdo Unix w katalogu 0700 i analogowe wyjście ALSA bez mmap/tsched. Soloist API związane jest tylko z 127.0.0.1:9090. Użytkownik potwierdził odsłuch Spotify. Lokalne API potwierdziło pauzę, wznowienie i regulację głośności z przywróceniem poprzedniej wartości. Odczyt zasobów podczas Spotify: Soloist około 49 MB RSS, PulseAudio około 9 MB; cały system około 233 MiB z 920 MiB, swap 0 B. To próbki, nie pomiary szczytowe.

Wykryto i naprawiono regresję: puste zdarzenie starej ścieżki Raspotify nadpisywało stan playing pomiędzy odczytami Soloist. Test regresji i użytkownik potwierdzili stabilny napis, widoczną okładkę i działające PAUZA/GRAJ. Raspotify pozostaje wyłączone na docelowym Pi. Wydania Soloist wygasają po 90 dniach; aktualizacja jest ręczna przez ponowienie scripts/install-soloist.sh, z zachowaniem klucza i sesji.

Ostatni pełny restart po migracji potwierdzono przez zmianę boot_id. Po rozruchu kadius-clock, kadius-soloist i kadius-pulse miały ActiveState=active / SubState=running / Result=success. Log UI potwierdził inicjalizację fbdev 800×480. Soloist API odpowiadało na loopback, logged in=yes i active device=yes — sesja przetrwała restart. MPD pozostało w pauzie, więc radio nie uruchomiło się samoczynnie. Harmonogram nocny przywrócono do 22:00–07:00.

## Sieć i materiały

Żywe API Open-Meteo Kielce odpowiedziało poprawnymi polami temperatury, odczuwalnej, kodu WMO i wiatru. Cztery strumienie SomaFM (Groove Salad, Drone Zone, Secret Agent, DEF CON) zwróciły HTTP 200 / audio/mpeg; z każdego pobrano 2048 bajtów. Powtórzenie: python3 scripts/check_network.py.

Obejrzano lokalne renderingi Spotify/radio/noc oraz obraz rzeczywistego UI zapisany na Pi. Sam obraz w pamięci nie jest dowodem widoczności na panelu — rozróżnienie było kluczowe podczas diagnozy. Odnośniki do źródeł MPD, SDL, Raspberry Pi, Spotify i Open-Meteo są w README.
