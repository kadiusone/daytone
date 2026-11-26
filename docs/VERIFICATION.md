## Końcowy odbiór grupy — 23 listopada 2026

Właściciel jednoznacznie zaakceptował wszystkie zadania grupy „Czytelny interfejs
i pełnoekranowy odtwarzacz” i polecił jej zamknięcie. Grupa i wszystkie 13 kart
mają status Complete. Wcześniejsze zapisy oczekiwania na odbiór wygaszacza,
ochrony, ustawień i poprawek UX są historyczne. Karta podświetlenia spoza grupy
nie została objęta tą zmianą.

Osobna kontrolowana próba cofnięcia OTA na Pi nie została wykonana; właściciel
zaakceptował zamknięcie całego zakresu bez tej dodatkowej bramki. Nie zmienia to
dowodów ani nie oznacza wykonania prób awarii lub utraty zasilania. Zachowano
procedury cofnięcia i ograniczenia skuteczności ochrony wyświetlacza.

## Odstępy formularza Ekran i noc — 1.4.1, 23 listopada 2026

Odsunięto ikonę dropdownu o 15 px od prawej krawędzi, zapewniono miejsce na tekst
przez prawy padding 48 px. Przyciski zapisu/odczytu mają gap 12 px, na telefonie
układają się pionowo. Natywne selecty zachowują obsługę klawiatury; w trybie forced
colors wraca natywny wygląd. Oceniono lokalną przeglądarkę desktop i 390×844.
Podgląd: Mac `outputs/settings-spacing-desktop.png`. Zmiana wizualna nie wymagała
nowych testów jednostkowych; kontrola składni JS i whitespace przeszła.

Podpisane OTA: current=1.4.1-16f6088dc3263050, previous=1.4.0-cdf6a95a8edf11dd,
phase=success, wersja 1.4.1 i świeży status potwierdzone na Pi. Preferencje odczytane
przed i po aktualizacji były identyczne. Pozostaje ocena wyglądu przez właściciela.

## Wygaszacz i ochrona wyświetlacza 1.4.0 — 23 listopada 2026

Wdrożono na Pi przez produkcyjne OTA. Dziennik verifying → starting → success,
current=1.4.0-cdf6a95a8edf11dd, previous=1.3.0-096b5896b2ae3664. API potwierdziło
wersję, świeży status procesu i aktywne kadius-clock oraz mpd. Soloist był nieaktywny
przed i po aktualizacji. Zmian preferencji produkcyjnych i celowego testu audio
nie wykonywano. Zachowane domyślne jasności wygaszacza na tym urządzeniu: 70%/3%.
Ochrona pozostaje wyłączona, czas całkowitego wygaszenia Nigdy.

122 testy lokalne przeszły. Render 800×480 i panel na telefonie/komputerze sprawdzone;
w lokalnej przeglądarce zapisano i ponownie odczytano ochronę, jasność i czas 15 min.
Dane testowe nie trafiły na Pi. Starszy display.json pozostaje zachowany dla 1.3,
nowe zapisy trafiają do display-v2.json. Dokładny kontrakt, artefakty i ograniczenia:
[SCREENSAVER.md](SCREENSAVER.md).

Do odbioru przez właściciela: fizyczny ruch zegara/okładki, jasność dnia/nocy,
wygaszenie do zera i wybudzenie dotykiem. Nie deklarowano długotrwałej skuteczności
przeciw powidokom ani osobnej próby cofnięcia lub awarii OTA na urządzeniu.

## Odbiór właściciela po instalacji — 23 listopada 2026

Właściciel potwierdził: „zainstalowane wszystko działa”. Instalacja/migracja panelu
HTTP 1.3.0, opcjonalne hasło i normalne działanie urządzenia zostały odebrane.
Trzy zadania HTTP, hasła oraz migracji oznaczono Complete w Planbanie. Wcześniejsze
zapisy oczekiwania na ich instalację i odbiór są historyczne. Potwierdzenie pochodzi
od właściciela; agent nie deklaruje niezależnej weryfikacji przez SSH.

Osobno pozostaje rzeczywista próba podpisanej aktualizacji OTA i kontrolowanego
cofnięcia na Pi. Ogólny odbiór nie dokumentuje próby awarii, restartu w pending ani
utraty zasilania. Dotychczasowe 110 testów lokalnych zachowuje opisane ograniczenia.

## Panel HTTP i opcjonalne hasło — 23 listopada 2026

Implementacja lokalna 1.3.0 gotowa do migracji. Domyślny HTTP na 8080, przełącznik
logowania i nowe hasło w Urządzenie → Dostęp do panelu. Automatyczna sesja bez
logowania zachowuje CSRF, Host/Origin i ograniczenie do LAN. Stary hash migruje bez
zmiany dotychczasowego logowania, zmiana polityki unieważnia sesje. Podpisy OTA
pozostają wymagane. Helper rozpoznaje HTTP i starszy HTTPS, z weryfikacją certyfikatu.

110 testów przeszło lokalnie, w tym rzeczywiste połączenia HTTP/HTTPS, trwałość
ustawień, ponowne włączenie hasła, konflikty i błędy zapisu. Przeglądarka na danych
testowych: wejście bez logowania, sekcja dostępu, widok telefonu i komputera.
Mac: `outputs/panel-http-access-mobile.png`. Pełny kontrakt, pakiet, migracja i
cofnięcie: [WEB-ACCESS.md](WEB-ACCESS.md).

Nie potwierdzono migracji ani stanu poprzedniego instalatora na Pi. Ostatnia próba
SSH: Permission denied (publickey,password). Dane i klucze urządzenia nie były
modyfikowane. Zadania pozostają In Progress do instalacji i odbioru właściciela.

## OTA — 23 listopada 2026

Implementacja lokalna gotowa do pierwszej instalacji. Podpisane paczki Ed25519,
atomowe wydania, osobny uprzywilejowany aktualizator, kontrola rzeczywiście narysowanej
klatki i nowego panelu HTTPS, automatyczny powrót oraz odzyskanie dziennika przed
startem usług po przerwaniu. Dane i konfiguracja poza wydaniami. Interfejs OTA w
sekcji Urządzenie. Pełny kontrakt, ograniczenia, klucze i cofnięcie: [OTA.md](OTA.md).

99 testów przeszło lokalnie. Rzeczywiste podpisy OpenSSL 3, błędne paczki, ścieżki,
dowiązania, niezgodność, brak miejsca, przerwanie przełączenia i błędny start,
przywracanie ręczne, autoryzacja, limity uploadu, lokalny protokół gniazda i blokady.
Testy lokalnych połączeń HTTP/Unix wykonano poza ograniczeniem sieci sandboxa.
Składnia Python, JavaScript i skryptów bash poprawna. Przeglądarka: logowanie i widok
Urządzenie z formularzem OTA przy 390×844 oraz 1280×900, na danych testowych.
Mac: `outputs/ota-mobile.png`.

Nie wykonano instalatora na Pi, testu jednostek systemd na urządzeniu, rzeczywistego
OTA, restartu z pending ani fizycznego odbioru audio/ekranu. SSH: Permission denied
(publickey,password). Paczka startowa i skrypt `scripts/setup-ota-from-mac.sh`
przygotowane do lokalnego wykonania przez właściciela. Karta pozostaje In Progress.

## Regulacja podświetlenia — 23 listopada 2026

Stan bieżący tego zakresu: implementacja lokalna gotowa do wdrożenia. Właściciel potwierdził ręcznie, że `/sys/class/backlight/10-0045/brightness` zmienia fizyczną jasność: 10 przyciemnia, 255 daje maksimum.

Usunięto ciemną nakładkę na player i przyciemnione kolory zegara nocnego. Jasność dnia/nocy jest zapisywana w `display.json`, z domyślnymi 100%/4% dla nowej konfiguracji. Ekran i panel WWW obsługują 1–100%; dotyk przywraca czasowo poziom dzienny. Demo nie zapisuje do sterownika. Starsze ustawienia zachowują wartości wygaszacza i harmonogramu.

Lokalnie: 79 testów przeszło, w tym zmiana poziomu w tym samym trybie, zapis i walidacja jasności, starsze ustawienia, wybudzenie i powrót do nocy. Testy HTTP wymagały uruchomienia poza ograniczeniem sieci sandboxa. Składnia JavaScript i skryptu wdrożenia poprawna; render ustawień 800×480 sprawdzony wizualnie: `outputs/brightness-settings.png`.

Paczka: `outputs/daytone-brightness-20261123.tar.gz`. Skrypt `scripts/deploy-brightness.sh` zachowuje kod, konfigurację, regułę udev i stan uprawnień w `/var/backups/kadius/brightness-*`; przy błędzie przywraca kopię. Nie podmienia stacji, danych logowania ani kluczy odtwarzacza. Nie sprawdzono wykonania instalatora na Pi, restartu urządzenia ani fizycznego przejścia dzień/noc po aktualizacji: dostęp SSH z tego hosta nie jest obecnie uwierzytelniony.

# Weryfikacja

## Daytone — 22 listopada 2026

Repozytorium przemianowano na `kadiusone/daytone`; pozostaje prywatne. Zmieniono branding ekranu, panelu WWW, komunikatów i domyślną nazwę Spotify. Wszystkie 77 testów przeszło lokalnie oraz na Pi (22,875 s). Render demo z nową nazwą sprawdzono wizualnie. Zachowano wewnętrzne nazwy usług, modułu Python i katalogów oraz adres HTTPS zgodny z istniejącym certyfikatem.

Właściciel uruchomił na Pi `sudo bash /home/admin/daytone-update-20261122/scripts/deploy-daytone.sh`. Skrypt sprawdza manifest plików, zachowuje prywatną kopię kodu i konfiguracji w `/var/backups/kadius/daytone-<czas>-<pid>/`, podmienia branding i ustawia `spotify_device_name` na `Daytone`. Restartuje aktywny Soloist, zegar i panel WWW; nie zmienia klucza Soloist, hasła panelu, stacji ani ustawień ekranu. Przy błędzie wdrożenia przywraca kopię. Nie uruchamiano ponownie pełnego instalatora ani nie zmieniano hostname/certyfikatu.

Wdrożenie potwierdzone po wykonaniu skryptu: `kadius-clock`, `kadius-web`, `kadius-soloist` i `kadius-pulse` active/running, Result=success, NRestarts=0. SHA-256 siedmiu podmienionych modułów i HTML zgodne z lokalnym kodem. Konfiguracja odbiornika: `spotify_device_name=Daytone`; Soloist odpowiada lokalnie (paused). Inicjalizacja fbdev 800×480 i odczyt rzeczywistego framebuffera potwierdziły napis DAYTONE, okładkę i metadane. Nie uruchamiano odtwarzania ani fizycznego testu dotyku.

HTTPS sprawdzono z zaufaniem do wcześniej pobranego certyfikatu i kontrolą nazwy hosta: nowy branding w HTML, brak KADIUS w serwowanym HTML, API bez logowania 401, obcy Host 403. Adres panelu nadal `https://192.0.2.10:8443`. Kopia przed zmianą na Pi: `/var/backups/kadius/daytone-20261122T142429Z-1351/`. Cofnięcie: przywrócić `kadius_clock/` do `/opt/kadius/kadius_clock/` i `clock.json` do `/etc/kadius/clock.json`, następnie zrestartować aktywny Soloist, zegar i panel. Zachować stacje, ustawienia i prywatne klucze. Repozytorium GitHub i lokalny origin wskazują `kadiusone/daytone`; fizyczny odbiór nowej nazwy pozostaje u właściciela.

## Panel WWW — 21 listopada 2026

Panel wdrożony na Pi, uruchomiony przez HTTPS i gotowy do odbioru pierwszego logowania przez właściciela. 77 testów potwierdzone lokalnie oraz na Pi. Panel jest osobną usługą, bez roota. Obsługuje CRUD stacji, wspólne ustawienia wygaszacza/harmonogramu nocy oraz wybrane dane stanu i usług. OTA pozostaje osobnym etapem.

- 77 testów przeszło lokalnie. Testy serwera otwierają tymczasowe połączenia wyłącznie na loopback. Obejmują autoryzację, Host/Origin, CSRF, sesję/wylogowanie, limit logowania, CRUD i potwierdzenie, konflikty rewizji, limity żądań, filtrowanie statusu, wymóg HTTPS, hash hasła, migrację starszych ustawień i otrzymywanie ustawień WWW przez UI bez nadpisania równoległej zmiany.
- Przeglądarka na lokalnych danych testowych: udane logowanie, dodanie i edycja nowej stacji, anulowanie usunięcia z potwierdzenia, zapis czasu wygaszacza i wylogowanie. Oceniono widoki 390×844 oraz 1280×900. [Stacje na komputerze](ui-review-2026-11-21/web/stations-desktop.jpg), [ustawienia na telefonie](ui-review-2026-11-21/web/settings-mobile.jpg), [potwierdzenie usunięcia](ui-review-2026-11-21/web/delete-mobile.jpg), [logowanie](ui-review-2026-11-21/web/login-desktop.jpg). Testowa piąta stacja nie trafiła na Pi.
- HTTPS ma lokalny certyfikat z SAN IP/nazwy urządzenia. Hasło ustawiane przez getpass na Pi, solony PBKDF2-SHA256 600000 iteracji. Sesja produkcyjna używa Secure/HttpOnly/SameSite=Strict i tokenu CSRF. Panel nie udostępnia API MPD/Soloist ani kluczy. Tryb deweloperski HTTP jest ograniczony do 127.0.0.1.
- Instalator `scripts/install-web.sh` instaluje systemową bibliotekę, uruchamia wszystkie testy na Pi przed podmianą kodu, tworzy certyfikat, prosi lokalnie o hasło, zachowuje kopię i uruchamia jednostkę `kadius-web`. Wiąże usługę z adresem LAN Pi; jednostka ma NoNewPrivileges, PrivateDevices i ograniczenia zapisu. Nie skonfigurowano publicznego dostępu ani przekierowania portów.
- Pozostaje zakończenie instalacji na Pi, HTTPS z LAN, odbiór pierwszego logowania i operacji na fizycznym urządzeniu. Nie deklarowano fizycznego kliknięcia panelu przez użytkownika ani ciągłości audio podczas restartu panelu przed tą próbą.
- Pierwsza próba instalacji: systemowa biblioteka zainstalowana, 77 testów na Pi przeszło w 22,978 s. Konfiguracja hasła zatrzymała się na ModuleNotFoundError, ponieważ `/home/admin` ma tryb 0700 i użytkownik `kadius` nie mógł czytać pakietu z tego katalogu. Kod działającego zegara nie został podmieniony; usługa pozostała active/running, panel nie został jeszcze utworzony.
- Poprawiono `install-web.sh`: minimalny pakiet do konfiguracji hasła jest kopiowany do losowego, kontrolowanego przez roota katalogu `/var/tmp/kadius-web-setup.*` z dostępem do odczytu dla użytkownika usługi; bieżący katalog również zostaje tam przełączony. Katalog jest usuwany po zakończeniu lub przerwaniu. Nie zmieniano uprawnień `/home/admin`. Tryb `--check-setup` potwierdził na Pi udany import modułu jako `kadius`, bez ustawiania hasła i bez restartu.
- Użytkownik zgłosił później EOF z niedomkniętym cudzysłowem. Aktualna kopia przechodzi `bash -n` lokalnie i na Pi; tego błędu nie odtworzono. Aby wykluczyć zmianę czytanego pliku podczas publikacji, zapisano osobną kopię przez plik `.new` i atomowe `mv`: `/home/admin/kadius-web-20261121/scripts/install-web-verified-20261121.sh`, SHA-256 `6701e0bd68b3492811b5389068b850ee003a5e1b06c544369fea71c5b8158d27`.
- Kontrolne pełne wykonanie tej kopii przez SSH z TTY: 77 testów przeszło w 22,591 s; import jako `kadius` udany, następnie pojawiło się `Nowe hasło panelu (minimum 12 znaków):`. Przerwano bez wpisania hasła. Właściciel musi dokończyć ten krok lokalnie; dostępności panelu nadal nie zadeklarowano.

### Aktualny stan po zakończeniu instalacji

Użytkownik zakończył ustawienie hasła i instalację zweryfikowaną kopią. `kadius-clock` i `kadius-web`: active/running, Result=success, NRestarts=0. Panel nasłuchuje wyłącznie na `192.0.2.10:8443`.

Z komputera w LAN potwierdzono `https://192.0.2.10:8443/` oraz zasoby JS/CSS (200), API stacji/ustawień/statusu bez logowania (401), obcy Host (403). Certyfikat pobrano przez wcześniej zweryfikowane SSH i użyto jako zaufanego certyfikatu w walidacji TLS, z kontrolą nazwy hosta; nie wyłączano sprawdzania TLS. Odcisk SHA-256: `02:00:00:00:00:00:02:00:00:00:00:00:02:00:00:00:00:00:02:00:00:00:00:00:02:00:00:00:00:00:94:75`, ważność do 21.11.2027.

Krótka próbka ps: zegar 49236 KiB RSS / 32,5% CPU, panel 28408 KiB RSS / 2,0% CPU; bez deklaracji wartości szczytowych. Restart samego `kadius-web` zachował PID procesu zegara; HTTPS sprawdzono także po restarcie. Zachowane 4 stacje, ustawienia poprawnie odczytane, status odtwarzacza świeży. Hash hasła i klucz TLS mają 0600 i właściciela kadius; ich zawartości nie odczytywano. Hasła właściciela nie używano do testów, więc pierwsze produkcyjne logowanie i operacje WWW pozostają do odbioru użytkownika.

Wdrożone SHA-256: app.py `fc8e5ff13983f0cf202965f7fe2259459efececff594a761cd8eafde6af7f6e8`, player.py `bd21660e95063d7d3de31e43b6a19b43a5139770ebe379227b640071e5387054`, preferences.py `c4eb7761090980ff1a2efad0e2efd0a0a46afb86f1a6bc8f68e5ebdb05539d72`, web.py `be3272bced750d5cb13991f87bed34078882f4ed11585b3c38bac1e5b2555e83`.

Kopia kodu: `/var/backups/kadius/web-20261121T194757-3684/kadius_clock/`. Wyłączenie panelu: `sudo systemctl disable --now kadius-web`; zegar pozostaje aktywny. Cofnięcie kodu: `sudo cp -a /var/backups/kadius/web-20261121T194757-3684/kadius_clock/. /opt/kadius/kadius_clock/`, następnie `sudo systemctl restart kadius-clock`. Zachować dane stacji, ustawień, hasło i certyfikat prywatnie. Wcześniejsze zapisy oczekiwania na instalację w tym rozdziale są historią naprawy instalatora.

## Trwała lista stacji — 21 listopada 2026

Pierwszy etap zaakceptowanego rozszerzenia lista stacji → panel WWW → OTA jest wdrożony. Warstwa danych i CLI obsługują dodawanie, edycję i potwierdzane usuwanie. Ekran wybiera stacje po stałych ID; zapis i ponowny odczyt odbywają się poza rysowaniem. Panel WWW i OTA pozostają osobnymi zadaniami.

- 69 testów przeszło lokalnie i na Pi. Scenariusze obejmują migrację, trwałe puste dane, CLI i potwierdzenie usunięcia, walidację/limit 100, konflikt rewizji, osiem równoległych zapisów, błąd zapisu, uszkodzony plik, zachowanie wybranej stacji po zmianie indeksu, kolejkę starych ID, usuwanie aktywnej stacji, edycję jej URL, nieudane zatrzymanie i odczyt w pętli roboczej. Próby audio używają atrap; nie usuwano realnej aktywnej stacji użytkownika.
- Migracja na działającym Pi potwierdzona: 4 stacje, rewizja 1, unikalne ID, pełna zgodność nazw/adresów/logo z dotychczasową konfiguracją i uprawnienia 0600. Konfiguracja `/etc/kadius/clock.json` pozostaje źródłem początkowym, a aktywna lista to `/var/lib/kadius/stations.json`.
- Wdrożono `app.py`, `core.py`, `player.py` i nowy `stations.py`; SHA-256 zweryfikowane zgodnie z `/home/admin/kadius-stations-20261121/SHA256SUMS`. Usługa active/running, Result=success, NRestarts=0. Bez nowych zależności i bez uruchamiania serwera sieciowego.
- [Podglądy stacji na czcionce Pi](ui-review-2026-11-21/stations/index.html): lista poprawna, pusta lista, brak stacji w radiu i błąd odczytu. Wizualnie sprawdzono puste stany. Dynamiczny odczyt i bezpieczeństwo audio sprawdzono w testach na kopii danych; nie wykonywano próbnego usuwania wpisów z produkcyjnej listy.
- Kopia trzech poprzednich plików i konfiguracji: `/var/backups/kadius/stations-20261121/`. Cofnięcie: `sudo cp -p /var/backups/kadius/stations-20261121/app.py /var/backups/kadius/stations-20261121/core.py /var/backups/kadius/stations-20261121/player.py /opt/kadius/kadius_clock/`, następnie `sudo systemctl restart kadius-clock`. Nowy moduł może pozostać nieużywany. Zachować `stations.json` do odzyskania; starszy kod czyta pierwotną listę z `clock.json` i nie pokazuje późniejszych zmian z nowego pliku.

## Automatyczny wygaszacz muzyczny — 21 listopada 2026

Wdrożono na Pi 21.11.2026 o 19:57 CET po wykonaniu skryptu sudo przez użytkownika. Hashe obu plików zgodne; usługa active/running, Result=success, NRestarts=0, inicjalizacja fbdev 800×480. Domyślnie po 60 s bez dotyku, tylko przy `state=playing`, wyświetlany jest player bez kontrolek. Pierwszy dotyk odsłania pełny player i nie wysyła komendy audio. Zmiana utworu nie zeruje czasu; pauza, STOP, zmiana źródła, błąd lub przełączanie źródła kończą automat. Lista stacji i ustawienia blokują wygaszacz.

- Przycisk „Ekran” otwiera ustawienia: włącz/wyłącz oraz 30 s / 1 / 2 / 5 min. Zapis atomowy w `/var/lib/kadius/display.json`, bez zmian `/etc/kadius/clock.json`; Anuluj zachowuje poprzednie ustawienia, błąd zapisu pozostawia formularz otwarty. Demo nie zapisuje ustawień.
- Harmonogram i ręczny wybór nocy zachowują pierwszeństwo jasności. Podczas grania noc pokazuje player na czarnym tle z przyciemnieniem obrazu; bez grania przygaszony zegar. Dotyk wybudza na istniejące 30 s, po czym wraca noc. Fizyczne podświetlenie zależy od skonfigurowanego sterownika i pozostaje niezweryfikowane.
- 58 testów przeszło lokalnie i na Pi. Dodano granicę 59/60 s, brak komendy przy wybudzeniu, aktualizację metadanych, bramki grania/źródła/błędu, wyłączony automat, 30-sekundowe wybudzenie nocne, powrót zegara po pauzie, poranek oraz zapis/anulowanie/błąd i odczyt ustawień po ponownym wczytaniu. Pozostaje odbiór prawdziwej bezczynności i dotyku na działającym panelu.
- [Galeria 12 stanów z czcionką Pi](ui-review-2026-11-21/saver/index.html). Sprawdzono wygląd ustawień, dziennego wygaszacza i przygaszonego playera nocnego. Renderowanie demo nie sterowało audio ani podświetleniem.
- Wykonany skrypt: `sudo sh /home/admin/kadius-saver-20261121/install-ui.sh`. Weryfikuje stare i nowe hashe, zapisuje kopię `app.py` i `core.py` w `/var/backups/kadius/ui-saver-20261121/` i restartuje wyłącznie `kadius-clock`. Przy błędzie startu przywraca kopię. Nowe hashe: app.py `5f73b85ebee6f965dcb69ce8dd3872eb2c1097639a82a9792615c88dc6882b5c`, core.py `6a9b8134086929f1d64882d23a72e959f20ce902a38ba119a8d04842efa4b7ca`.

- [Bieżący obraz po wdrożeniu](ui-review-2026-11-21/saver/live-panel.png) potwierdza przycisk „Ekran” i zachowanie panelu przy pauzie Spotify. Rzeczywisty cykl 60 s odtwarzania bez dotyku nie został zaobserwowany; pokrywa go test z kontrolowanym zegarem. Nie uruchamiano muzyki w celu tej kontroli.
- Cofnięcie na Pi: `sudo cp -p /var/backups/kadius/ui-saver-20261121/app.py /var/backups/kadius/ui-saver-20261121/core.py /opt/kadius/kadius_clock/`, następnie `sudo systemctl restart kadius-clock`. Pozostawienie pliku ustawień jest bezpieczne — poprzednia wersja go nie używa.

## Pełnoekranowy player — 21 listopada 2026

Wdrożono na Pi. Wejście dotknięciem okładki lub ikony powiększenia; powrót przez „Wróć”. Pełny widok pokazuje okładkę 320×320, tytuł do trzech wierszy, wykonawcę, zegar i wspólny pasek sterowania. Błędy mają osobny obszar obok okładki. Noc nadal pokazuje przygaszony zegar; wybudzenie przywraca pełny player bez uruchomienia przycisku pod palcem. Automatyczny wygaszacz pozostaje kolejnym zadaniem.

- 53 testy przeszły lokalnie i na Pi. Nowe scenariusze sprawdzają wejście/powrót bez komend audio, aktualizację metadanych w pełnym widoku, sterowanie, noc/wybudzenie oraz zachowanie proporcji grafiki w obu rozmiarach. Test workerów potwierdza ograniczenie prostokątnego obrazu do 384×192.
- Pobierany obraz jest ograniczony do 384×384 bez kadrowania; limit 4 MB i 4 mln pikseli pozostaje. UI przechowuje dwa przeskalowane warianty tylko bieżącej okładki i nie skaluje ich w każdej klatce. Bez nowych zależności i zmian w komendach audio.
- [Galeria 13 stanów na docelowej czcionce Pi](ui-review-2026-11-21/full-player/index.html). Oceniono pełny widok Spotify, długi polski tytuł, błąd oraz wejście z ekranu głównego. [Bieżący framebuffer po wdrożeniu](ui-review-2026-11-21/full-player/live-panel.png) pokazuje nową ikonę powiększenia i rzeczywistą okładkę Spotify. Fizyczne wejście/powrót wymaga odbioru użytkownika.
- Hash `app.py`: `3df15e571c4e19441b9d99748021cad4aea0c5a7e22e5534ce5b1945909a71b4`; `player.py`: `39581d7e6bea5d99b6c7141f680a3bee13d65aa5e26e99a37719c95f71e2e0fe`. Potwierdzone active/running, Result=success, NRestarts=0. Odczyt MemoryCurrent nie jest dostępny na tym systemie; brak nowego pomiaru szczytowego RAM/CPU.
- Kopia poprzednich dwóch plików: `/var/backups/kadius/ui-full-player-20261121/`. Cofnięcie na Pi: `sudo cp -p /var/backups/kadius/ui-full-player-20261121/app.py /var/backups/kadius/ui-full-player-20261121/player.py /opt/kadius/kadius_clock/`, następnie `sudo systemctl restart kadius-clock`. Nie zmieniano konfiguracji, kluczy ani jednostek systemd.
- Użytkownik zaakceptował wygląd pierwszych dwóch zadań i polecił wdrożyć kolejne. Ich odbiór wizualny jest zakończony; próba 24 h i fizyczne podświetlenie pozostają ogólnymi ograniczeniami projektu.

## Galeria i przygotowanie wdrożenia — 21 listopada 2026

- 50 testów przeszło także na Raspberry Pi, na kopii nowej wersji w `/home/admin/kadius-ui-update-20261121`. Testy i renderowanie działały w SDL dummy, bez zmiany obrazu panelu i bez poleceń audio.
- [Galeria 23 stanów](ui-review-2026-11-21/pi-states/index.html) zawiera PNG 800×480 wygenerowane na Pi z docelową czcionką DejaVu. Utwory, pogoda i oznaczona okładka są demonstracyjne. Obejmuje odtwarzanie/pauzę/STOP, brak sesji/okładki, telefon, długie nazwy, radio/ICY, strony stacji, pogodę, błędy, przełączanie, 0/100% głośności, noc i wybudzenie. [ZIP wszystkich zrzutów](ui-review-2026-11-21/KADIUS-23-stany-Pi-20261121.zip).
- Plik interfejsu na Pi przed wdrożeniem odpowiada lokalnemu HEAD: SHA-256 `e27fb6f440e165769981651b6f272952f1367a55cd7c7faeb794ed948b54324b`. Nowy plik: `50f0a58ac131faf8a6d520888bdb1e2f8745b13d2469775fb6aa9ff242a2caea`.
- Wdrożenie wykonane przez użytkownika o 19:23 CET i potwierdzone przez SSH: hash nowej wersji zgodny, `ActiveState=active`, `SubState=running`, `Result=success`, `NRestarts=0`; log potwierdził fbdev 800×480. Konto SSH `arek` wymagało hasła sudo. Użyty skrypt na Pi: `sudo sh /home/admin/kadius-ui-update-20261121/install-ui.sh`. Sprawdza poprzedni hash, zachowuje kopię w `/var/backups/kadius/ui-20261121/app.py`, podmienia wyłącznie `app.py` i restartuje `kadius-clock`. Nie zmienia konfiguracji, kluczy ani usług Spotify/MPD. Przy błędzie startu przywraca kopię. Odczytano rzeczywisty framebuffer RGB565 800×480, stride 1600: [obraz panelu](ui-review-2026-11-21/live-panel.png) pokazuje nowy układ z rzeczywistą okładką i tytułem Spotify. To potwierdza obraz w framebufferze; ocena fizycznego panelu, dotyku i dłuższej stabilności pozostaje po stronie użytkownika.

## Czytelniejszy układ — 21 listopada 2026

Drugie zadanie gotowe lokalnie do odbioru, bez wdrożenia na Pi. Wspólny panel obu źródeł ma okładkę 192×192, tytuł do dwóch wierszy i wykonawcę. Pogoda na głównym ekranie pokazuje temperaturę i opis; odczuwalna oraz wiatr są w szczegółach. Radio ma osobną paginowaną listę z powrotem bez zmiany strumienia. Nazwy stacji skracane są według szerokości tekstu, przyciski transportu mają rysowane ikony, a wszystkie cele dotykowe minimum 48×48 px. Przeskalowany obraz jest ponownie używany między klatkami.

- 50 testów unittest przeszło lokalnie. Trzy nowe scenariusze obejmują listę z piątą stacją, strony i wybór/powrót, długi polski tytuł oraz obszary dotyku i unieważnienie obrazu po zmianie okładki.
- Podglądy demo: [ui-review-2026-11-21/step-2](ui-review-2026-11-21/step-2/). Wizualnie sprawdzono Spotify, radio, listę stacji, długi tytuł, szczegóły pogody, stare dane i błąd; dodatkowo wygenerowano brak pogody/sesji i noc.
- `git diff --check` bez błędów. Brak zmian w backendach audio, częstotliwości odświeżania i zależnościach. Odbiór na Pi, font DejaVu oraz pomiar obciążenia sprzętu pozostają do wykonania. Dodawanie/usuwanie stacji i pełny player pozostają w kolejnych zadaniach.

## Uproszczenie interfejsu — 21 listopada 2026

Zmiana gotowa lokalnie do odbioru, bez wdrożenia na Pi. Usunięto stałe instrukcje Spotify podczas grania, MUSIC CLOCK, VOL i drugi STOP radia. Instrukcja połączenia pozostaje w stanie bez sesji; zatrzymanie odbiornika wskazuje ponowne użycie przycisku SPOTIFY. Czas aktualizacji i atrybucję pogody otwiera przycisk szczegółów; stare dane są nadal oznaczane na ekranie głównym.

- 47 testów unittest przeszło lokalnie, w tym trzy nowe scenariusze UI: szczegóły/powrót bez komend audio, pojedynczy transport radia i zachowany STOP Spotify, instrukcje bez sesji oraz ostrzeżenie o starych danych.
- Wygenerowano rendery demo 800×480: Spotify, pauza, brak sesji, STOP, radio, szczegóły pogody, stare dane, brak pogody, błąd i noc. Podglądy w [ui-review-2026-11-21/step-1](ui-review-2026-11-21/step-1/); wizualnie sprawdzono Spotify, brak sesji, radio, szczegóły, stare dane, błąd i noc.
- `git diff --check` bez błędów. Logika MPD/Soloist i konfiguracja usług bez zmian. Font zastępczy macOS różni się od DejaVu na Pi; czytelność na panelu i fizyczny dotyk pozostają do odbioru.

## Stan historyczny — 18 listopada 2026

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


## 2026-11-26 — owner acceptance and repository validation

Owner confirmed correct operation after the latest changes. Wi-Fi power saving was disabled on the active NetworkManager profile and immediately on wlan0 using native commands; SSH verified `Power save: off`, profile `disable`, link connected, and `throttled=0x0`. This system setting lives on the Pi, not in Git.

Repository checks before push: 168 Python unittest tests passed; station reorder Node regression suite passed; Wi-Fi helper fixture: 88 passed, 0 failed, 4 root-only scenarios skipped. The helper itself was not used to change the Pi and its root-only apply/rollback scenarios remain unverified. Local application follow-up changes are included in this repository update; this push does not perform a new Pi deployment.


## 2026-11-26 — deployment 1.6.2

Signed OTA update succeeded: `1.6.2-e8104f88a399566c`, previous `1.6.1-c1797c897727dee6`. Screen and web services active; app/player/JS hashes match source. Stations, settings and active station ID preserved. Wi-Fi connected, power saving off. See [release verification](ui-review-2026-11-26/reorder/RELEASE.md). Physical interaction remains for owner review.
