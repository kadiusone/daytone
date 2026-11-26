# Aktualizacje Daytone

## Odbiór końcowy — 23 listopada 2026

Właściciel zaakceptował wszystkie zadania grupy i polecił jej zamknięcie.
Zakres tej dokumentacji jest odebrany; wcześniejsze bramki odbioru są historyczne.
Nie oznacza to wykonania dodatkowej próby awarii, kontrolowanego cofnięcia lub
utraty zasilania na Pi. Właściciel zaakceptował zamknięcie bez tych dodatkowych
prób. Dowody i procedury odzyskania poniżej pozostają zachowane.

## Bieżący stan — wydanie 1.3.0

Właściciel zlecił HTTP i opcjonalne hasło. Aktualna migracja, instalacja oraz
wpływ na cofnięcie: [WEB-ACCESS.md](WEB-ACCESS.md). Użyj
`scripts/setup-web-http-from-mac.sh` zarówno przy już zainstalowanym OTA, jak i przed
pierwszą instalacją. Nowy helper obsługuje gotowość HTTP i wcześniejszego HTTPS.
Poniższy opis pierwszego wydania 1.2 zachowano jako historię; jego skrypt startowy
nie jest aktualną ścieżką instalacji. Podpisy, układ wydań i procedury odzyskania
pozostają aktualne, z różnicami schematu/portu i hasła opisanymi w WEB-ACCESS.md.

## Historyczne wydanie 1.2

Mechanizm aktualizuje aplikację przez **Panel → Urządzenie → Aktualizacje aplikacji**.
Stacje, ustawienia, hasło panelu, certyfikat, konfiguracja systemu i klucze Spotify
pozostają poza wydaniami. System, MPD i Soloist nie są aktualizowane przez paczkę.

## Pierwsza instalacja na obecnym Pi

Na Macu, w Terminalu:

```bash
bash ~/daytone/scripts/setup-ota-from-mac.sh
```

Skrypt wysyła przygotowaną paczkę do `admin@192.0.2.10` i uruchamia instalator.
Hasła SSH oraz sudo wpisuje właściciel wyłącznie w swoim Terminalu. Zegar i panel
zostaną na chwilę zrestartowane. Skrypt zachowuje instalację sprzed OTA, weryfikuje
podpis, tworzy kopię w `/var/backups/kadius/ota-*` i uruchamia pierwsze wydanie 1.2.0.
Podczas instalacji wymagany jest działający panel HTTPS, 32-bitowy ARMv7, OpenSSL 3
i przynajmniej 128 MiB wolnego miejsca w `/opt`.

Przy instalacji bezpośrednio na Pi, po rozpakowaniu archiwum startowego i kontroli
`sha256sum --check SHA256SUMS`:

```bash
sudo bash scripts/install-ota.sh ota-public.pem daytone-1.2.0.daytone
```

Instalator jest jednorazowy i odmawia nadpisania już skonfigurowanego OTA. Stare
instalatory aplikacji odmawiają modyfikacji aktywnych wydań OTA. Kod aktualizatora
i klucz publiczny są instalowane przez administratora, poza katalogiem wydań.

## Kolejne aktualizacje

1. Zaloguj się do panelu HTTPS i otwórz **Urządzenie**.
2. Wybierz otrzymaną paczkę `.daytone` (maksymalnie 16 MiB).
3. Wybierz **Wgraj i zainstaluj**, potwierdź restart i zaczekaj na powrót panelu.
4. Zaloguj się ponownie i odczytaj wynik w tej samej sekcji. Przy błędzie podpisu
   obecna wersja pozostaje uruchomiona; po błędzie startu powraca poprzednia.

**Przywróć poprzednią** wymaga potwierdzenia wskazanego wydania. Pierwsza zachowana
wersja `baseline-*` pochodzi sprzed OTA, więc jej przywrócenie może usunąć z panelu
sekcję aktualizacji. To zachowany, wcześniej działający kod, bez nowego protokołu
potwierdzania ekranu; jego ręczny powrót nie deklaruje nowego testu gotowości UI.

## Format wydania i zaufanie

Paczka jest nieskompresowanym archiwum tar z `manifest.json`, podpisem Ed25519
`manifest.sig` oraz zwykłymi plikami Pythona i zasobami WWW. Manifest zawiera wersję,
protokół 1, cel `pi3-armhf-v1`, profil zależności `daytone-runtime-v1`, wymaganie
Python `>=3.9` i sumy SHA-256 wszystkich plików. Nie zawiera konfiguracji ani danych.
Podpis obejmuje dokładne bajty manifestu; weryfikacja używa systemowego OpenSSL
`pkeyutl -verify -pubin -rawin` ([dokumentacja OpenSSL](https://docs.openssl.org/3.0/man1/openssl-pkeyutl/)).

Aktualizator odrzuca dowiązania, ścieżki spoza aplikacji, duplikaty plików, urządzenia,
pliki sparse, zbyt duże paczki/pliki, niezgodny profil, podpis lub sumy. Nie wykonuje
skryptów instalacyjnych z paczki ani nie instaluje zależności. Wydanie wymagające
nowego profilu systemu lub aktualizacji samego uprzywilejowanego aktualizatora
wymaga osobnej instalacji administratora. Podpisany kod aplikacji jest kodem
zaufanego wydawcy, a nie izolowanym pluginem.

Klucz prywatny pozostaje na Macu:
`~/.config/daytone/release-signing.pem`, uprawnienia 0600.
Jego kopię należy zachować w prywatnym backupie. Na Pi trafia wyłącznie klucz
publiczny `/etc/kadius/ota-public.pem`, chroniony przed zapisem konta `kadius`.
Klucze nie są częścią repozytorium ani paczki aplikacji. Przykład budowy wydania:

```bash
.venv/bin/python scripts/build-release.py --version 1.2.1 \
  --key "$HOME/.config/daytone/release-signing.pem" \
  --public-key "$HOME/.config/daytone/release-signing.pub.pem" \
  --openssl /opt/homebrew/opt/openssl@3/bin/openssl \
  --output outputs/daytone-1.2.1.daytone
```

## Start, przerwanie i cofnięcie

Wydania leżą w `/opt/daytone/releases`. Atomowy symlink `/opt/daytone/current`
wskazuje aktywną wersję. `/opt/kadius/kadius_clock` wskazuje jej pakiet, dlatego
istniejące usługi nadal korzystają ze swoich ścieżek i danych. Nowe pliki należą
do roota; aplikacja nie może ich nadpisywać. Poprzednie wydania są zachowywane;
automatyczne czyszczenie historii nie należy do pierwszej wersji.

Przed przełączeniem zapisywany jest trwały dziennik z poprzednim i nowym wydaniem.
Po restarcie usług aktualizator przez maksymalnie 60 s oczekuje trzech kolejnych
potwierdzeń: świeży znacznik zapisany po rzeczywistym `present()` ekranu, zgodny PID
zegara i katalog wydania oraz odpowiedź nowej wersji panelu przez zweryfikowane TLS.
To potwierdza pętlę renderowania i dostępność WWW; nie zastępuje fizycznego odbioru
dotyku, odsłuchu radia i Spotify przez właściciela.

Brak gotowości przywraca poprzednie wydanie i restartuje zegar oraz panel. Dziennik
pozostaje `pending` do udanego przywrócenia. Po przerwaniu procesu lub utracie
zasilania `daytone-ota-recover` przywraca poprzednią wersję przed startem obu usług.
Błąd odzyskania blokuje start aplikacji przez zależność systemd zamiast uruchamiać
niepotwierdzoną wersję. Osobna usługa roota przyjmuje przez lokalne gniazdo tylko
status, paczkę i przywracanie. Panel działa nadal jako `kadius`, bez dodatkowego sudo.
Blokada procesu zapobiega równoczesnemu użyciu CLI i działającej usługi OTA.

Administracyjny powrót, gdy panel jest niedostępny:

```bash
sudo systemctl stop daytone-ota
sudo python3 -I /usr/local/lib/daytone-ota/ota.py recover
sudo python3 -I /usr/local/lib/daytone-ota/ota.py rollback
sudo systemctl start daytone-ota
```

`recover` służy tylko do przerwanej operacji; `rollback` przywraca zachowane poprzednie
wydanie. Jeśli wcześniejsza operacja zakończyła się już automatycznym powrotem,
najpierw odczytaj `/opt/daytone/state.json`, aby nie odwrócić tego powrotu. Dziennik
jest administracyjny i nie zawiera kluczy ani haseł. Do całkowitego usunięcia OTA
pozostaje oryginalny katalog `/opt/kadius/kadius_clock.pre-ota-baseline-*` i kopia
instalatora; usunięcie integracji jest osobnym działaniem administratora.

## Stan weryfikacji — 23 listopada 2026

99 testów przeszło lokalnie, w tym prawdziwe podpisy Ed25519, walidacja paczek,
cofnięcie, odzyskanie przerwanego przełączenia, brak miejsca, autoryzacja HTTP,
limity przesyłania, protokół gniazda, wykluczanie operacji i warunki gotowości.
Testy używają izolowanych katalogów i atrap restartu systemd. Stan `pending`
symuluje przerwanie, nie rzeczywiste odcięcie zasilania. Sprawdzono lokalny panel
w przeglądarce przy 390×844 i 1280×900; dane aktualizatora były testowe.

Pierwsza instalacja, systemd na Pi, produkcyjne OTA, restart z `pending`, odsłuch
i fizyczny odbiór ekranu pozostają niezweryfikowane. Dostęp SSH z Maca zakończył się
odmową uwierzytelnienia. Karta Planban pozostaje In Progress do wdrożenia i odbioru.
