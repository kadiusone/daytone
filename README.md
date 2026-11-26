# Daytone

A touchscreen music clock for Raspberry Pi — internet radio, Spotify Connect, weather, and a quiet night display.

Dotykowy zegar muzyczny dla **Raspberry Pi 3B+ / 1 GB RAM / 800×480 / jack 3,5 mm / Spotify Premium**. Python + Pygame, Raspberry Pi OS Lite, MPD oraz Spotify Soloist (zalecany) lub Raspotify (backend pierwotny). Bez Chromium, X11 ani pulpitu; opcjonalny osobny panel WWW w sieci domowej. Interfejs w języku polskim.

**Na docelowym Pi potwierdzono obraz, dotyk, radio i Spotify przez Soloist, razem z okładką i sterowaniem.** Raspotify blokował znany `audio key error 0 1`; użytkownik zatwierdził migrację do oficjalnego Soloist. Oba backendy są w kodzie. Stan odbioru i ograniczenia: [docs/VERIFICATION.md](docs/VERIFICATION.md).

![Podgląd interfejsu](docs/preview.png)

## Nazwa projektu i zgodność instalacji

Projekt nosi teraz nazwę **Daytone**. Nowe instalacje używają nazwy odbiornika Spotify `Daytone`; można ją zmienić przez `spotify_device_name` w konfiguracji. Przy aktualizacji istniejący plik konfiguracji jest zachowywany, więc nazwa odbiornika pozostaje dotychczasowa do jej ręcznej zmiany. Dla Soloist po zmianie uruchom ponownie `kadius-soloist`; dla Raspotify zmień również `LIBRESPOT_NAME` w `/etc/raspotify/conf` i zrestartuj `raspotify`.

Pakiet dystrybucyjny nazywa się `daytone`, a polecenia to `daytone`, `daytone-web`, `daytone-stations` i `daytone-spotify-auth`. Dotychczasowe polecenia pozostają dostępne dla zgodności. Moduł Python `kadius_clock`, usługi systemd, ścieżki `/etc/kadius`, `/opt/kadius`, `/var/lib/kadius` oraz zmienne `KADIUS_*` zachowują dotychczasowe nazwy. Repozytorium: [kadiusone/daytone](https://github.com/kadiusone/daytone). Adres lokalny pozostaje bez zmian dla zgodności z certyfikatem TLS; poniższe instrukcje nadal wskazują obecne ścieżki systemowe.

## Funkcje

- Zegar i data w `Europe/Warsaw`, zmiana czasu przez `zoneinfo`; synchronizacja czasu przez system operacyjny.
- Pogoda Kielce: temperatura, odczuwalna, wiatr, opis WMO; Open-Meteo co 15 minut, ostatnie poprawne dane na dysku, oznaczenie nieaktualności po 30 minutach. Brak klucza API.
- Radio MPD: osobna lista otwierana przez „Wybierz stację”, cztery stacje na stronie, poprzednia/następna, start/stop, głośność, metadane ICY przekazane przez MPD, opcjonalny obraz stacji z konfiguracji. Radio na żywo zatrzymuje i ponownie otwiera strumień zamiast pozorować pauzę z buforem.
- Spotify Connect przez Raspotify: wybór muzyki i pełne sterowanie w telefonie. Lokalne zdarzenia librespot dostarczają tytuł, artystę i okładkę, jeżeli dana wersja je emituje. Nie wymagają aplikacji deweloperskiej.
- Oficjalny Soloist: lokalne sterowanie dotykowe, metadane i okładki przez własne API na loopback. Wymaga klucza Soloist i sparowania przez telefon; nie wymaga OAuth Web API.
- Opcjonalny OAuth PKCE / Spotify Web API: pauza, wznowienie, następny, poprzedni, głośność i odczyt metadanych z ekranu. Bez `client_secret`. Polecenia zawsze wskazują urządzenie Daytone, nigdy przypadkowy aktywny telefon.
- Tryb nocny 22:00–07:00: czarne tło i zmniejszona jasność podświetlenia, dotyk budzi na 30 sekund bez uruchamiania przycisku pod palcem. Przycisk przełącza auto → noc włączona → wyłączona → auto. Regulacja podświetlenia w ustawieniach ekranu i panelu WWW.
- Szczegóły pogody otwierane dotykiem: czas aktualizacji i źródło Open-Meteo. Nieaktualne dane mają ostrzeżenie na ekranie głównym. Radio ma jeden przycisk GRAJ/STOP; wskazówki połączenia Spotify pojawiają się przy braku sesji.
- Wspólny panel radia i Spotify: okładka 192×192, tytuł do dwóch wierszy i wykonawca; po lewej zegar, data i skrócona pogoda. Przyciski transportu korzystają z ikon, obszary dotyku mają minimum 48×48 px.
- Dotknięcie okładki lub ikony powiększenia otwiera pełny player: okładka do 320×320 z zachowaniem proporcji, większy tytuł, wykonawca, mały zegar i przycisk „Wróć”. Sterowanie działa w obu widokach, a zmiana widoku nie wysyła poleceń audio. Harmonogram nocy nadal ma pierwszeństwo; podczas grania dotyk odsłania pełny player ze sterowaniem.
- Całodobowy wygaszacz po 30 s / 1 / 2 / 5 min bez dotyku: zegar i data przy pauzie/STOP, okładka z utworem podczas grania. Osobna jasność wygaszacza dzień/noc. Opcjonalna ochrona przesuwa obraz co minutę i może wygasić ekran po dłuższym czasie. Pierwszy dotyk tylko wybudza; muzyka nie jest zatrzymywana. Ustawienia: Ekran → Ogólne / Jasność / Ochrona lub panel WWW → Ekran i noc. [Szczegóły i odbiór](docs/SCREENSAVER.md). Widoki pasywne odświeżają się 2 FPS.
- Autostart systemd, restart po awarii, oddzielne wątki I/O, ograniczone kolejki i rozmiary pobieranych obrazów.

## Ważne granice Spotify

Opis ograniczeń Raspotify poniżej dotyczy backendu pierwotnego. Dla Soloist obowiązuje sekcja migracji i lokalnego sterowania; przyciski nie wymagają tam OAuth Web API.

**Premium nie gwarantuje działania nieoficjalnego klienta.** Raspotify opiera się na librespot. Aktualny upstream opisuje problemy „Audio Key Error” po zmianach Spotify. Projekt nie obchodzi tych zabezpieczeń i nie daje gwarancji zgodności kolejnej wersji serwisu. Najpierw sprawdź sam Raspotify na swoim koncie. [Raspotify: wymagania i bieżące problemy](https://github.com/dtcooper/raspotify#regarding-audio-key-error-and-similar-messages).

Spotify Connect jest odbiornikiem, nie lokalną biblioteką: nie ma tu wyszukiwania katalogu, przeglądania playlist ani pobierania offline. Pierwsze odtwarzanie wybierz w oficjalnej aplikacji Spotify → „Połącz z urządzeniem” → **Daytone**. Wymagane działające połączenie z Internetem, początkowo ta sama sieć LAN i brak izolacji klientów Wi-Fi; discovery korzysta z mDNS. Zwykłe zdarzenia Raspotify nie pozwalają sterować odtwarzaczem w drugą stronę. [Raspotify](https://github.com/dtcooper/raspotify), [zdarzenia librespot](https://github.com/librespot-org/librespot/wiki/Events).

Dotykowe przyciski transportu i głośności Spotify pozostają nieaktywne bez OAuth. Lokalny **STOP** działa także bez OAuth: zatrzymuje usługę Raspotify, a tym samym usuwa odbiornik z discovery. Przycisk **SPOTIFY** uruchamia go ponownie; potem wybierz urządzenie w telefonie. Samo przełączenie zakładki nie rozpoczyna muzyki. Brak aktywnego kontekstu, ograniczone urządzenie, uprawnienia konta, limity Development Mode i odpowiedzi 403/404 mogą uniemożliwić Web API. Projekt pokazuje błąd, respektuje `Retry-After` dla 429 i zachowuje zegar. [Web API: urządzenia](https://developer.spotify.com/documentation/web-api/reference/get-a-users-available-devices), [limity](https://developer.spotify.com/documentation/web-api/concepts/rate-limits).

## Instalacja na Raspberry Pi

Instalator jest przeznaczony dla **dedykowanego Pi 3B+ z Raspberry Pi OS Lite Trixie (Debian 13)**, armhf lub arm64. Dla 1 GB RAM rozsądnym punktem startowym jest Lite 32-bit; pakiet Raspotify dobierany jest według architektury systemu. Inne wydania wymagają adaptacji i osobnej walidacji zależności. Instalator świadomie sprawdza model oraz wydanie systemu.

1. Wgraj Raspberry Pi OS Lite przez Raspberry Pi Imager, skonfiguruj Wi-Fi, SSH, własnego administratora i strefę `Europe/Warsaw`. Podłącz ekran, dotyk USB/DSI, aktywne głośniki do jack i dobry zasilacz 5 V / 2,5 A. Pi 3B+ nie zasila głośnika pasywnego przez jack.
2. Zaktualizuj system: `sudo apt update && sudo apt full-upgrade`. Ustaw czas: `sudo timedatectl set-timezone Europe/Warsaw` oraz `sudo timedatectl set-ntp true`.
3. W `/boot/firmware/config.txt` upewnij się, że jest `dtparam=audio=on` i nowoczesny sterownik `dtoverlay=vc4-kms-v3d`. Nie dodawaj zduplikowanych ustawień. Zrestartuj Pi.
4. Sprawdź `aplay -l`: karta analogowa zwykle ma ID `Headphones`. Ustaw poziom fizyczny `amixer -c Headphones sset PCM 85%`. Pozostała regulacja odbywa się osobno w MPD i Spotify. Zacznij od cichego wzmacniacza.
5. Sklonuj/skopiuj repozytorium na Pi i uruchom:

```bash
cd daytone
bash scripts/install.sh --dry-run
sudo bash scripts/install.sh --soloist
sudo reboot
```

Następnie zapisz klucz Soloist według sekcji poniżej. Bez `--soloist` instalowana jest pierwotna wersja Raspotify. Ponowna instalacja wykrywa istniejący wybór Soloist i zachowuje go.

Instalator pobiera oficjalny `.deb` Raspotify przez HTTPS, sprawdza nazwę pakietu i architekturę, instaluje zależności przez APT, kopiuje program do `/opt/kadius`, tworzy konfigurację i włącza usługi. Nie uruchamia pobranego `curl | sh`. Aby użyć wcześniej zweryfikowanej konkretnej wersji, przekaż `--raspotify-deb /pełna/ścieżka/raspotify.deb`. Wariant lokalnego `.deb` ułatwia powtarzalne wdrożenia; automatycznie pobierana wersja `latest` może się zmienić.

Skrypt przejmuje konfigurację MPD i Raspotify oraz konsolę tty1, wyłącza getty tty1, maskuje `mpd.socket`, aby socket activation nie otwierało MPD na interfejsach sieciowych. Istniejące pliki zarządzane kopiuje do `/var/backups/kadius/<czas>-<pid>`. Ponowna instalacja zachowuje `/etc/kadius/clock.json`, ale odtwarza konfiguracje usług z repozytorium. Nie jest instalatorem transakcyjnym: błąd APT lub zasilania może wymagać ponownego uruchomienia skryptu. SSH pozostaje sposobem administracji.

## Ekran i dotyk

Domyślny profil Pi używa **Pygame do rysowania w pamięci, `/dev/fb0` do wyświetlania i evdev do dotyku**. Sterownik jądra pozostaje `vc4-kms-v3d`; SDL działa w trybie `dummy`, bez EGL. To rozwiązuje potwierdzony na Pi 3B+ przypadek, w którym SDL KMSDRM tworzyło poprawny obraz w pamięci, ale panel pozostawał czarny. Usługa pracuje jako `kadius` z grupami `video`, `render`, `input`, `tty`, `audio`. Nie uruchamiaj jednocześnie pulpitu/compositora przejmującego wyjście obrazu. Program rysuje na płótnie 800×480; wynik jest konwertowany na faktyczny format RGB16/24/32 oraz stride framebuffera. Dla panelu użytkownika potwierdzono RGB565, 800×480, stride 1600.

`deploy/display.env` instalowane jest do `/etc/kadius/display.env` (istniejący plik jest zachowywany):

```ini
KADIUS_DISPLAY=framebuffer
KADIUS_FB_DEVICE=/dev/fb0
KADIUS_TOUCH_DEVICE=/dev/input/event0
```

Ścieżkę dotyku sprawdź w `/proc/bus/input/devices`: na przetestowanym panelu to `10-0038 generic ft5x06 (79)` z handlerem `event0`. Jeśli kolejność urządzeń się zmieni, popraw ścieżkę lub użyj trwałego symlinku udev. Obsługiwany jest pierwszy kontakt; współrzędne są skalowane według zakresów ABS, a ruch i kolejne palce nie generują dodatkowych kliknięć. Tryb framebuffer nie korzysta z konfiguracji dotyku X11/libinput. Obrót wymaga zgodnego mapowania osi w sterowniku — domyślna konfiguracja jest pozioma, bez obrotu.

Opcjonalny backend SDL KMSDRM pozostaje dostępny przez `KADIUS_DISPLAY=sdl`. Bezpośrednia obsługa framebuffera w aplikacji nie używa starego sterownika SDL `fbcon` ani `SDL_FBDEV`.

Model ekranu nie został wskazany. Oficjalny stary panel DSI 7″ zwykle zgłasza 800×480 automatycznie; ekran HDMI/USB lub SPI może potrzebować konfiguracji producenta. Dla HDMI, jeśli EDID nie daje odpowiedniego trybu, sprawdź nazwę złącza w `/sys/class/drm/` i dodaj odpowiedni parametr KMS do **jedynej linii** `/boot/firmware/cmdline.txt`, np. `video=HDMI-A-1:800x480M@60D`. To przykład zależny od panelu, nie uniwersalna konfiguracja. Obrót obrazu wymaga również dopasowania transformacji dotyku w sterowniku/libinput; SDL musi widzieć zmapowane współrzędne. [Dokumentacja Raspberry Pi](https://www.raspberrypi.com/documentation/computers/configuration.html).

Jeżeli opcjonalny backend SDL zgłasza brak sterownika `kmsdrm`, sprawdź kompilację SDL2/Pygame w swojej dystrybucji. Próba ręczna tego backendu, po zatrzymaniu usługi, na fizycznej aktywnej tty1:

```bash
sudo systemctl stop kadius-clock
sudo chvt 1
sudo -u kadius env PYTHONPATH=/opt/kadius SDL_VIDEODRIVER=kmsdrm \
  /usr/bin/python3 -m kadius_clock.app --display sdl --config /etc/kadius/clock.json
```

Nie uruchamiaj tego testu z sesji, która nie ma dostępu do aktywnej konsoli. Logi: `journalctl -b -u kadius-clock`. Opcjonalne zmienne SDL zapisuj w `/etc/kadius/display.env` (`NAZWA=wartość`, składnia systemd EnvironmentFile).

Jeśli starsza wersja instalatora zakończyła się sukcesem, ale aplikacja zgłasza `pygame.error: EGL not initialized`, uzupełnij biblioteki grafiki. SDL KMSDRM wymaga EGL/GLES i sterownika Mesa także przy rysowaniu interfejsu 2D. Instalator wymienia je teraz jawnie, ponieważ używa `--no-install-recommends`:

```bash
sudo systemctl stop kadius-clock
sudo apt-get install -y --no-install-recommends libegl1 libegl-mesa0 libgles2 libgl1-mesa-dri
sudo systemctl reset-failed kadius-clock
sudo systemctl start kadius-clock
```

Jeżeli błąd pozostaje, sprawdź logi usługi, urządzenia `/dev/dri/`, konfigurację KMS i dostęp do GPU — sam komunikat EGL nie dowodzi braku pakietów. [Pakiet Mesa EGL](https://packages.debian.org/trixie/libegl-mesa0).

W backendzie SDL dotyk obsługuje `FINGERDOWN`; emulowane zdarzenia myszy są odfiltrowane. W trybie deweloperskim SDL obsługiwane są też mysz i Escape. Backend framebuffer odczytuje dotyk bezpośrednio z evdev; obsługa klawiatury/myszy SDL wymaga backendu SDL.

## Audio: jedno fizyczne wyjście, dwa odtwarzacze

MPD i Raspotify używają nazwanego PCM ALSA **`kadius`**, tj. `plug → hw:CARD=Headphones,DEV=0`. `plug` konwertuje format/częstotliwość. Dostęp współdzielony jest w czasie: tylko jedno źródło gra w danej chwili, z osobną głośnością programową każdego odtwarzacza. Pierwszy profil `dmix` blokował odtwarzanie na przetestowanym `bcm2835 Headphones`; test bezpośredni i radio przez `plug` zostały potwierdzone odsłuchem. Instalator dopisuje include `/etc/kadius/asound.conf` do `/etc/asound.conf`, nie zmienia domyślnego PCM.

Aplikacja serializuje przełączanie, aby oba odtwarzacze nie otwierały wyjścia jednocześnie:

| Wybór | Kolejność |
| --- | --- |
| Radio / zmiana stacji | stop usługi Spotify → MPD stop/clear/add/setvol/play |
| Spotify | MPD stop → start usługi Spotify → wybór muzyki w telefonie |
| Spotify zaczyna grać (Raspotify) | synchroniczny hook `sink/running` dodatkowo zatrzymuje MPD |
| STOP Spotify | zatrzymanie wybranej usługi; ponowne włączenie przyciskiem Spotify |

Wybrana usługa to `raspotify.service` albo `kadius-soloist.service`. Dla Soloist jego prywatny PulseAudio również korzysta z PCM `kadius` i jest zatrzymywany razem z odtwarzaczem. Dokładne reguły sudo są zmieniane podczas migracji; UI nadal nie otrzymuje dowolnego shella jako root.

Jeżeli zatrzymanie usługi Spotify nie powiedzie się, aplikacja **nie uruchamia radia**. Podczas słuchania radia klient Spotify jest wyłączony, więc telefon nie przejmuje audio w tle. Nie ma automatycznego powrotu radia po zakończeniu Spotify. Po restarcie urządzenie wraca do trybu odbiornika Spotify, radio nie startuje samoczynnie. Restart samego interfejsu nie przerywa działającego Connect. Ręczne uruchamianie odtwarzaczy poza aplikacją omija tę politykę.

Uprawnienia sudo użytkownika UI ograniczono do dwóch dokładnych komend start/stop wybranej usługi Spotify; nie ma dowolnego shella jako root. W usługach celowo nie włączono `NoNewPrivileges` dla UI, bo blokowałoby sudo. MPD słucha tylko na loopback. Lokalna sieć nie otrzymuje interfejsu sterowania MPD.

Jeżeli karta ma inne ID, przekaż np. `sudo bash scripts/install.sh --alsa-card TWOJE_ID`. Potwierdź rzeczywiste ID przez `aplay -l`. Po zmianie urządzenia zrestartuj oba odtwarzacze. Wyjście jack jest analogowe, jakość może być ograniczona; HDMI nie jest celem tej konfiguracji.

## Konfiguracja stacji, pogody i nocy

Edytuj `/etc/kadius/clock.json`, następnie `sudo systemctl restart kadius-clock`. Przykładowe stacje SomaFM to publiczne strumienie osobistego odsłuchu; dostępność adresów może się zmienić. Ich bezpośrednie adresy można odświeżyć na stronie nadawcy. [SomaFM: odnośniki Groove Salad](https://somafm.com/groovesalad/directstreamlinks.html).

```json
{"name": "Moja stacja", "url": "https://nadawca.example/live.mp3", "cover": "https://nadawca.example/logo.jpg"}
```

Podawaj **bezpośredni strumień HTTP(S)** obsługiwany przez MPD, nie stronę WWW ani playlistę `.pls`/`.m3u`. MPD `add` nie rozwiązuje tu takich playlist. Dodaj poprawne URL polskich stacji według nadawców. Wspierane jest 0–100 stacji, cztery na stronie. Po pierwszym uruchomieniu lista trafia do `state_dir/stations.json`; późniejsze zmiany sekcji `stations` w `clock.json` nie zastępują zapisanej listy. ICY często daje tylko jeden tekst tytułu albo samą nazwę stacji; okładki utworów radiowych nie są zgadywane. Pole `cover` jest statycznym obrazem/logo stacji; brak danych daje neutralną grafikę. Obrazy pobierane są tylko po HTTPS, do 4 MB / 4 mln pikseli i zmniejszane do maksymalnie 384×384 z zachowaniem proporcji. W pamięci pozostaje tylko bieżący obraz i jego warianty 192×192 oraz 320×320 do obu widoków.

`night.start` / `night.end`: `HH:MM`; jednakowe godziny wyłączają harmonogram. `wake_seconds`: czas chwilowego wybudzenia. Tryb nocny reguluje fizyczne podświetlenie, bez nakładki przyciemniającej obraz. Bez poprawnego `backlight.path` i uprawnień zapis nie zmieni jasności panelu. Jeśli panel udostępnia np. `/sys/class/backlight/rpi_backlight/brightness`:

```bash
ls /sys/class/backlight
sudo install -m 0644 deploy/99-kadius-backlight.rules /etc/udev/rules.d/99-kadius-backlight.rules
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=backlight
```

Wpisz znalezioną ścieżkę do `backlight.path`. Reguła pozwala grupie `video` zmieniać jasność; aplikacja odczytuje `max_brightness`, używa zapisanych poziomów `day_percent` / `night_percent` z `state_dir/display-v2.json` (początkowo ze starszego `display.json` lub `clock.json`) i przy prawidłowym zamknięciu przywraca wartość początkową. Nie zapisuje do sysfs w demo. Jeśli panel nie ma sterownika podświetlenia, potrzebuje rozwiązania producenta. Niektóre ekrany mają minimalną skuteczną jasność wyższą niż 1.

Na sprawdzonym panelu DSI ścieżka to `/sys/class/backlight/10-0045/brightness`, zakres 1–255. Domyślne poziomy: dzień 100%, noc 4% (10/255). W „Ekran” są przyciski −/+ co 1%, a panel WWW ma pola 1–100%. Zmiany stosowane są po zapisaniu, również bez zmiany trybu. Dotyk w nocy przywraca na 30 sekund poziom dzienny. Nie stosujemy dodatkowego przyciemnienia pikseli.

Aktualizacja istniejącego urządzenia: paczka `outputs/daytone-brightness-20261123.tar.gz`, następnie `sudo bash scripts/deploy-brightness.sh` w jej rozpakowanym katalogu. Skrypt sprawdza manifest, zachowuje kod i konfigurację w `/var/backups/kadius/brightness-*`, ustawia sterownik i uprawnienia oraz restartuje zegar i aktywny panel WWW. Błąd wdrożenia przywraca kopię; prywatne klucze i dane stacji pozostają zachowane.

## Zarządzanie stacjami — pierwszy etap

Lista ma stałe identyfikatory i numer rewizji. Zmiany zapisują się atomowo i pojawiają w odtwarzaczu po odczycie w tle (zwykle do około sekundy, dłużej przy trwającej operacji audio). Usunięcie grającej stacji lub edycja jej URL zatrzymuje radio; inna stacja nie rozpoczyna odtwarzania automatycznie. Zmiana nazwy/logo i usunięcie nieaktywnego wpisu nie przerywa strumienia. Pusta lista pozostawia dostęp do Spotify.

W tym etapie dostępne są polecenia administracyjne. Formularze na telefon, logowanie i serwer WWW są zaplanowane jako następne zadanie; OTA będzie osobnym etapem. Na Pi uruchamiaj polecenia jako użytkownik danych aplikacji:

```bash
sudo -u kadius env PYTHONPATH=/opt/kadius python3 -m kadius_clock.stations list
sudo -u kadius env PYTHONPATH=/opt/kadius python3 -m kadius_clock.stations add \
  --name "Moje radio" --url "https://example.com/stream"
sudo -u kadius env PYTHONPATH=/opt/kadius python3 -m kadius_clock.stations edit ID \
  --name "Nowa nazwa"
sudo -u kadius env PYTHONPATH=/opt/kadius python3 -m kadius_clock.stations delete ID --confirm ID
```

Zastąp `ID` identyfikatorem zwróconym przez `list`; pole `revision` pozwala chronić edycję przed konfliktem, np. dodając `--expected-revision 3` przed podkomendą. Adres w przykładzie jest demonstracyjny — podaj rzeczywisty strumień. `--cover` dodaje lub zmienia logo HTTPS, `edit ID --cover ""` usuwa logo.

Operacje używają blokady pliku i weryfikują rewizję w tej samej sekcji co zapis. Poprzednia wersja trafia do `stations.json.previous`. Błędny plik nie jest automatycznie zastępowany domyślną listą; aplikacja zachowuje ostatni poprawny stan, a przy starcie może wyświetlić konfigurację początkową z ostrzeżeniem. Plik stacji ma uprawnienia 0600. Konfiguracja i klucze pozostają oddzielne.

## Panel WWW w domowej sieci

Panel działa jako osobna usługa `kadius-web`. Udostępnia stacje (dodawanie, edycja i potwierdzane usuwanie), ustawienia wygaszacza i nocy oraz stan odtwarzacza i usług. Restart panelu nie restartuje zegara ani audio. Sekcja Urządzenie udostępnia podpisane aktualizacje OTA i ustawienia dostępu.

Pierwsza instalacja na Pi:

```bash
sudo bash scripts/install-web.sh
```

Instalator doinstaluje systemowy `python3-aiohttp`, uruchomi testy przed podmianą kodu i poprosi o własne hasło panelu (minimum 12 znaków). Hasło wpisujesz lokalnie bez echa; zapisywany jest solony hash PBKDF2, nigdy jawne hasło. Nie wpisuj hasła do konfiguracji ani czatu. Przed zmianami powstaje kopia `/var/backups/kadius/web-<czas>-<pid>/`.

Po instalacji otwórz `http://192.0.2.10:8080` (lub `http://kadius-music-clock.local:8080`). Telefon musi być w tej samej sieci. Serwer wiąże się z adresem LAN Pi i nie ustawia przekierowania portów.

HTTP jest domyślnym transportem. W **Urządzenie → Dostęp do panelu** można wyłączyć lub ponownie włączyć hasło. Dotychczasowe instalacje zachowują logowanie do świadomej zmiany. Po wyłączeniu hasła panel obsługują urządzenia w LAN; sesje, CSRF i podpisy OTA nadal obowiązują. Migracja istniejącego urządzenia: [docs/WEB-ACCESS.md](docs/WEB-ACCESS.md).

Ustawienia WWW i ekranu używają jednego `display-v2.json` z rewizją; stary `display.json` pozostaje zachowany do cofnięcia OTA. Konflikt edycji zachowuje poprzedni zapis i informuje o ponownym odczycie. Sesje trwają do 8 godzin i wygasają po restarcie panelu. Panel sprawdza Host/Origin, token CSRF i rozmiar żądań; logowanie ma limit prób. Status zawiera wyłącznie wybrane dane odtwarzacza, bez tokenów, konfiguracji Spotify i surowych logów.

Zmiana hasła lokalnie:

```bash
sudo -u kadius env PYTHONPATH=/opt/kadius python3 -m kadius_clock.web --set-password
sudo systemctl restart kadius-web
```

Wyłączenie samego panelu: `sudo systemctl disable --now kadius-web`. Ekran działa nadal. Pliki certyfikatu i hasha hasła w `/var/lib/kadius` są prywatne; nie dodawaj ich do repozytorium.

## Oficjalny Spotify Soloist — migracja i lokalne sterowanie

Soloist ma oficjalne wydanie ARM32 i działa na tym samym Raspbian Trixie. Wymaga własnego klucza z [panelu Soloist](https://developer.spotify.com/dashboard/soloist). To klucz Soloist, nie Client ID ani token Web API. Program jest pobierany wyłącznie od Spotify; repozytorium nie zawiera jego binariów. [Wydania i architektury](https://developer.spotify.com/documentation/soloist/reference/downloads-and-updates).

Po instalacji bazowej:

```bash
sudo bash scripts/install-soloist.sh
sudo python3 scripts/set-soloist-key.py
```

Drugie polecenie pyta o klucz lokalnie, bez echa i bez umieszczania go w historii shella. Zapisuje `/etc/kadius/soloist.key` jako root/0600; systemd przekazuje go usłudze przez LoadCredential. Oficjalny program przyjmuje klucz jako argument, dlatego pełna lista argumentów procesu może ujawniać go lokalnym administratorom/innym kontom z dostępem do procesów: nie publikuj `ps args`, pełnego `systemctl status kadius-soloist` ani nieprzejrzanych logów. Nie wpisuj klucza do czatu, konfiguracji JSON ani repozytorium.

Migracja ustawia `spotify_backend=soloist`, wyłącza Raspotify i zmienia dokładne reguły sudo UI na start/stop `kadius-soloist.service`. Tworzy konto `kadius-spotify` i prywatny PulseAudio z pojedynczym wyjściem ALSA `kadius`, z wyłączonym mmap/timer scheduling dla sterownika bcm2835. Pulse nie ma dostępu sieciowego: używa gniazda Unix w katalogu 0700. Jednostka Pulse jest zatrzymywana razem z Soloist przed radiem. Automatyczne jednostki PulseAudio użytkownika są wyłączane globalnie na tym dedykowanym urządzeniu.

Sterowanie Soloist i metadane używają lokalnego `soloist ctl` / WebSocket `127.0.0.1:9090`. API nie jest uwierzytelniane przez Soloist, więc wiążemy je tylko z loopback; nie wystawiaj tego portu do LAN ani Internetu. Przyciski pauzy, następny/poprzedni i głośność nie wymagają OAuth Web API. Pierwsze parowanie nadal wykonaj z oficjalnej aplikacji Spotify w tej samej sieci. [Lokalne sterowanie](https://developer.spotify.com/documentation/soloist/reference/soloist-ctl).

**Wydania Soloist wygasają po 90 dniach.** Aktualizacja jest ręczna: ponów `sudo bash scripts/install-soloist.sh`. Skrypt pobiera bieżące oficjalne wydanie, zachowuje klucz i katalog sesji, pozostawia poprzedni plik binarny jako `/usr/local/bin/soloist.previous`. Wykonuj aktualizację poza odsłuchem — restartuje usługę. Cache Soloist jest ograniczony do 100 MB na karcie SD, nie RAM. [Warunki wydania i aktualizacje](https://developer.spotify.com/documentation/soloist).

## Opcjonalne Spotify OAuth — tylko backend Raspotify

1. Utwórz aplikację w Spotify Developer Dashboard, włącz Web API, dodaj dokładny redirect URI **`http://127.0.0.1:8888/callback`**. W Development Mode upewnij się, że konto ma dostęp do aplikacji zgodnie z aktualnymi zasadami Spotify.
2. Skopiuj **Client ID** do `spotify_client_id` w `/etc/kadius/clock.json`. To identyfikator publiczny, nie sekret. Nazwa `spotify_device_name` musi odpowiadać `LIBRESPOT_NAME` z `/etc/raspotify/conf`. Jeżeli masz wiele urządzeń o tej nazwie, ustaw jednoznaczny `spotify_device_id`; identyfikatory mogą się zmieniać.
3. Zatrzymaj UI na czas autoryzacji, aby uniknąć równoczesnego odświeżania pliku tokena:

```bash
sudo systemctl stop kadius-clock
# W terminalu na komputerze otwórz tunel (pozostaw uruchomiony):
ssh -L 8888:127.0.0.1:8888 ADMIN@ADRES_PI
```

W tej sesji SSH uruchom na Pi:

```bash
sudo -u kadius env PYTHONPATH=/opt/kadius /usr/bin/python3 -m kadius_clock.spotify \
  --client-id TWOJ_CLIENT_ID --output /var/lib/kadius/spotify-token.json
```

4. Otwórz wyświetlony link na komputerze z tunelem. Skrypt nasłuchuje tylko na loopback przez maksymalnie 5 minut, sprawdza OAuth `state`, wymienia kod z PKCE, zapisuje token 0600. Nie wypisuje kodu ani tokenów w logach. Nie udostępniaj linku autoryzacji.
5. `sudo systemctl start kadius-clock`. Naciśnij **SPOTIFY**, wybierz odbiornik w oficjalnej aplikacji i rozpocznij utwór. Przyciski dotykowe korzystają teraz z Web API.

Zakresy: `user-read-playback-state`, `user-modify-playback-state`, `user-read-currently-playing`. Token odświeżany jest automatycznie z zachowaniem/rotacją refresh tokena. Konta/urządzenia ograniczone i brak kontekstu mogą wymagać telefonu; brak OAuth nie blokuje Connect. Cofnięcie dostępu: usuń aplikację w ustawieniach konta Spotify oraz plik tokena na Pi. Nie dodawaj pliku do repozytorium. [Oficjalny przepływ PKCE](https://developer.spotify.com/documentation/web-api/tutorials/code-pkce-flow).

## RAM, CPU i sieć

Interfejs odświeża się 10 FPS, w nocy 2 FPS; nie ma animowanego analizatora, skanowania biblioteki ani przeglądarki. Pygame inicjalizuje tylko ekran i fonty, **nie mikser audio**. Jeden wątek serializuje sterowanie/odczyt odtwarzacza, drugi pogodę i okładki. Timeout pojedynczego połączenia sieciowego: 6 s; komendy systemd: 20 s. UI pozostaje responsywne, choć komendy podczas awarii mogą poczekać na timeout. Zamknięcie ogranicza systemd `TimeoutStopSec`.

UI i Raspotify mają osobno `MemoryHigh=180M`, `MemoryMax=256M`; ich egzekwowanie wymaga kontrolera pamięci cgroups (na przetestowanej karcie nie był aktywny). MPD używa bufora 2 MB. W krótkim pomiarze prawdziwego Pi UI framebuffer zajmowało około 47 MB RSS; nie jest to pomiar szczytowy ani próba 24 h. Raspotify: 160 kb/s, wyłączony cache audio i cache poświadczeń. `TMPDIR=/var/cache/raspotify` przenosi ewentualne pliki tymczasowe strumienia z `/run` na kartę SD; wyłączenie cache nie oznacza całkowitego braku zapisów tymczasowych. Pogoda zapisuje mały JSON co 15 min; okładki bez cache na dysku. Monitoruj `free -h` i `systemd-cgtop`. Nie wyłączaj dostępnego swap/zram przed pomiarem; ogranicz logi journald na karcie SD według potrzeb. Wyłączony cache poświadczeń może wymagać ponownego wybrania odbiornika po restarcie.

## Uruchomienie i testy na komputerze

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m kadius_clock.app --config config/clock.json --demo --windowed
.venv/bin/python -m unittest discover -s tests -v
bash -n scripts/install.sh scripts/doctor.sh
bash scripts/install.sh --dry-run
SDL_VIDEODRIVER=dummy .venv/bin/python -m kadius_clock.app \
  --config config/clock.json --demo --frames 3 --screenshot /tmp/kadius.png
```

Demo nie używa sieci, MPD, systemd, audio ani podświetlenia; pogoda i utwór są danymi demonstracyjnymi. Testy UI używają SDL dummy i wymagają Pygame. Pozostałe testy używają standardowego `unittest` i symulowanych odpowiedzi na granicach usług. CI Linux instaluje zależności, uruchamia testy oraz smoke UI. Stan faktycznej weryfikacji: [docs/VERIFICATION.md](docs/VERIFICATION.md).

## Odbiór na docelowym urządzeniu

Uruchom `sudo bash scripts/doctor.sh`, a następnie wykonaj poniższe próby. Nieaktywny Raspotify jest oczekiwany podczas radia i po STOP; w takim stanie doctor może zwrócić niezerowy kod.

- Zimny start i restart: ekran 800×480, zegar i polskie znaki, właściwa strefa, dotyk we wszystkich narożnikach, brak konieczności logowania na tty1.
- Radio: każda skonfigurowana stacja gra przez jack; stop, start, ±5%, zmiana stacji i ICY. `ss -ltnp` potwierdza MPD wyłącznie na loopback, brak aktywnego `mpd.socket`.
- Spotify Premium: urządzenie widoczne w LAN, pierwszy utwór z telefonu, metadane i okładka (jeśli upstream je dostarcza), następnie lokalne sterowanie po OAuth. Potwierdź, że inne aktywne urządzenie nie jest sterowane.
- Co najmniej 10 przełączeń radio → Spotify → radio; nigdy dwóch źródeł jednocześnie ani „device busy”. Sprawdź także zatrzymanie/uruchomienie usługi w trakcie gry i restart UI. Ręczne odtwarzanie ALSA poza aplikacją omija wykluczenie źródeł.
- Wyłącz Wi-Fi: zegar i dotyk nadal działają, pogoda pozostaje z oznaczeniem wieku, błędy odtwarzania są widoczne. Przywróć sieć, odśwież stację/Connect.
- Przetestuj harmonogram nocy, ręczne ustawienia, wybudzanie, fizyczne podświetlenie jeśli dostępne. Sprawdź zmianę czasu letni/zimowy przez kontrolowany zegar w testach, nie zmieniaj NTP podczas Spotify.
- Pozostaw urządzenie na 24 h: zanotuj maksymalny RAM, temperaturę, CPU, stabilność audio, logi i `vcgencmd get_throttled`. Testy lokalne nie zastępują tej próby.

## Obsługa, aktualizacja i cofnięcie instalacji

```bash
sudo systemctl restart kadius-clock
sudo journalctl -b -u kadius-clock -u mpd -u raspotify
sudo systemctl show kadius-clock mpd kadius-soloist kadius-pulse -p ActiveState -p Result
```

Przed aktualizacją zachowaj konfigurację i kopię tokena w prywatnym miejscu. Zmień kod/pakiet Raspotify dopiero po sprawdzeniu zmian upstream, uruchom ponownie instalator, wykonaj próbę radia i Spotify. Zapisywana lista wersji pakietów jest w katalogu backupu. Nie publikuj pełnych logów librespot z `debug/trace` bez przeglądu — mogą zawierać dane sesji.

Cofnięcie wykonuj przez SSH: zatrzymaj i wyłącz `kadius-clock`, MPD oraz Raspotify; usuń `/etc/systemd/system/kadius-clock.service`, `/etc/systemd/system/raspotify.service.d/kadius.conf` i `/etc/sudoers.d/kadius-clock`; przywróć `/etc/mpd.conf`, `/etc/raspotify/conf` i `/etc/asound.conf` z wybranego backupu. Usuń opcjonalną regułę podświetlenia, jeśli ją instalowałeś. Wykonaj `systemctl daemon-reload`, `systemctl unmask mpd.socket` i przywróć wcześniejsze stany usług/getty według plików `*-enabled.txt` backupu. Włącz `getty@tty1`, jeśli wcześniej działało. Dane aplikacji w `/var/lib/kadius` zawierają prywatny token; zachowaj lub usuń świadomie. Pakiety APT i konta systemowe nie są automatycznie usuwane.

Przy cofaniu migracji Soloist zatrzymaj i wyłącz również `kadius-soloist` oraz `kadius-pulse`, usuń ich jednostki i świadomie zachowaj lub usuń prywatny klucz `/etc/kadius/soloist.key`, sesję `/var/lib/kadius-soloist` oraz cache. Przywróć reguły sudo właściwe dla wybranego backendu. Jeśli potrzebujesz ponownie zwykłego PulseAudio użytkownika, przywróć jego globalne jednostki użytkownika wyłączone przez migrację.

Kod: MIT. Pygame, Pillow, MPD, Raspotify/librespot, strumienie radiowe i Spotify mają własne licencje/warunki. Dane pogodowe: [Open-Meteo](https://open-meteo.com/en/docs), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); atrybucja jest również widoczna na ekranie. Projekt do osobistego użytku, bez certyfikacji Spotify ani Raspberry Pi.

## Aktualizacje aplikacji OTA

Podpisane paczki, przywracanie wersji i instrukcja pierwszej instalacji: [docs/OTA.md](docs/OTA.md). Po zainstalowaniu mechanizmu używaj **Panel → Urządzenie → Aktualizacje aplikacji**.
