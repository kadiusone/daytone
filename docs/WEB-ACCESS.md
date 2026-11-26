# Panel HTTP i opcjonalne hasło

## Bieżący zakres — 23 listopada 2026

Właściciel zlecił domyślne HTTP w LAN oraz możliwość wyłączenia hasła. Właściciel
potwierdził po instalacji 1.3.0: „zainstalowane wszystko działa”. HTTP, opcjonalne
hasło i migracja zostały odebrane. Wcześniejszy brak potwierdzenia instalacji jest
historyczny; nie ma potrzeby ponownego uruchamiania migratora.

## Instalacja na obecnym urządzeniu

Jeżeli poprzedni instalator nadal czeka na sudo, najpierw zakończ go albo przerwij
w swoim Terminalu. Nie uruchamiaj dwóch instalatorów jednocześnie. Następnie na Macu:

```bash
bash ~/daytone/scripts/setup-web-http-from-mac.sh
```

Hasła SSH i sudo wpisuje właściciel lokalnie. Skrypt wysyła do nowego katalogu na
Pi paczkę `outputs/daytone-http-1.3.0.tar.gz`, sprawdza jej sumy i uruchamia migrację.
Nie zakłada, że poprzednie OTA zostało dokończone. Jeśli OTA istnieje, weryfikuje
wydanie kluczem już zaufanym na Pi, aktualizuje stały helper i jednostkę WWW z kopią,
a następnie instaluje podpisane wydanie. Przy braku OTA wykonuje pierwszą instalację.
Trwająca/przerwana operacja `pending` zatrzymuje migrację do jej rozstrzygnięcia.

Po powodzeniu otwórz **http://192.0.2.10:8080**. Dotychczasowe hasło nadal działa.
W **Urządzenie → Dostęp do panelu** wyłącz **Wymagaj hasła**, zapisz i potwierdź.
Panel od razu uzyska sesję bez logowania. Wyłączenie jest trwałe po restarcie.

Ponowne włączenie hasła wymaga zapisania zaznaczonego przełącznika i zalogowania się.
Można zostawić puste pola, aby zachować zapisane wcześniej hasło, albo podać nowe
hasło i jego powtórzenie (12–128 znaków). Zmiana dostępu unieważnia wszystkie
poprzednie sesje. Przycisk wylogowania jest ukryty, gdy hasło jest wyłączone.

## Wpływ na funkcje

Stacje, ustawienia, status i przesyłanie paczek OTA działają przez HTTP. Panel używa
standardowych formularzy i żądań do własnego serwera, bez API wymagających secure
context. HTTP w LAN nie stanowi secure context ([MDN](https://developer.mozilla.org/en-US/docs/Web/Security/Defenses/Secure_Contexts)).
Sesja HTTP ma inną nazwę, HttpOnly i SameSite=Strict, bez flagi Secure wymagającej
HTTPS ([MDN: cookies](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Cookies)).
Nie zmienia się sposób działania radia, Spotify, ekranu ani fizycznej jasności.

Po wyłączeniu hasła każde urządzenie w LAN może korzystać z panelu. HTTP przesyła
dane panelu, w tym hasło przy włączonym logowaniu, bez szyfrowania transportu.
To zaakceptowany przez właściciela zakres domowej sieci. Podpisy OTA i klucz
publiczny pozostają wymagane: wyłączenie logowania nie pozwala instalować paczek
bez poprawnego podpisu.

Serwer wiąże się z konkretnym prywatnym IP, odrzuca publiczne/nieokreślone adresy
nasłuchu oraz obce Host i Origin. Żądania modyfikujące nadal wymagają sesji i tokenu
CSRF. Bez hasła przeglądarka dostaje anonimową sesję automatycznie; brak hasła nie
oznacza usunięcia ochrony przed wywołaniami obcych stron. Panel nie ufa adresowi
klienta z nagłówków proxy ani nie włącza CORS. Nie dodano publicznego routingu.

## Dane i kompatybilność

Nowy atomowy `state_dir/web-access.json` zawiera rewizję, flagę logowania i opcjonalny
hash PBKDF2. Dotychczasowy `web-auth.json` jest odczytywany, jeśli nowego pliku brak.
Wyłączenie hasła zachowuje hash dla ponownego włączenia. API zwraca tylko flagi
i rewizję; nigdy hasła ani hasha. Zapis z przestarzałą rewizją jest odrzucany.
Uszkodzona lub niekompletna konfiguracja nie otwiera panelu automatycznie.

Stary plik hasła i istniejące certyfikaty pozostają zachowane do cofnięcia.
Nowa instalacja samego panelu nie generuje certyfikatów. Stacje, `display.json`,
konfiguracja odtwarzaczy, klucze Soloist i klucz podpisujący nie są modyfikowane.

Kontrola gotowości OTA sprawdza świeżą klatkę zgodnego procesu i odpowiedź zgodnego
wydania panelu, próbując HTTP, a następnie wcześniejszego HTTPS z weryfikacją
certyfikatu. Port jest odczytywany z root-owned `web.env`, domyślnie historyczne
8443, po migracji 8080. Dzięki temu cofnięcie do 1.2 może uruchomić HTTPS na 8080.
Sama paczka `.daytone` nie wystarczy do migracji starego helpera: pierwszą zmianę
transportu wykonaj powyższym skryptem administracyjnym.

## Cofnięcie i lokalna obsługa dostępu

Migrator zachowuje helper, jednostkę WWW, `web.env`, dziennik i aktywne wskazanie w
`/var/backups/kadius/http-*`. Błąd odtwarza te pliki i poprzednie wydanie. Pierwsza
instalacja OTA ma własną kopię `/var/backups/kadius/ota-*`. Dane dostępu nie są
cofane automatycznie w trakcie aktualizacji aplikacji.

Ręczne przywrócenie starszego wydania może wrócić do HTTPS i starego hasła. Na
jednostce po migracji adres takiej wersji to **https://192.0.2.10:8080**; starszy
kod nie rozumie `web-access.json`. Pełne cofnięcie administracyjnej migracji
przywraca także dawny port i schemat z kopii `web.env` oraz jednostki. W razie
potrzeby stosuj procedurę odzyskania opisaną w [OTA.md](OTA.md), po odczycie stanu.

Lokalne ustawienie hasła lub wyłączenie logowania (jako użytkownik usługi):

```bash
sudo -u kadius env PYTHONPATH=/opt/kadius python3 -m kadius_clock.web --set-password
# albo jawne wyłączenie:
sudo -u kadius env PYTHONPATH=/opt/kadius python3 -m kadius_clock.web --disable-password
```

Nowy panel odczytuje zmianę przy kolejnym żądaniu; starsze sesje tracą ważność.
Nowe hasło trafia do nowej polityki. Cofnięty stary kod nadal czyta dawny plik hasła.

## Weryfikacja

110 testów lokalnych przeszło, w tym wyłączenie, ponowne włączenie i zmiana hasła,
rewizje, nieudany zapis, trwałość ustawienia, unieważnienie sesji, CSRF i podpisy
OTA. Kontrolę gotowości sprawdzono również przez rzeczywisty lokalny serwer HTTP
i serwer HTTPS z zaufanym certyfikatem testowym. Testy połączeń wykonano poza
ograniczeniem sieci sandboxa.

Podgląd lokalny: automatyczne wejście bez logowania, ukryte wylogowanie, sekcja
dostępu i pola hasła w widoku telefonu i komputera. Dane testowe nie dotykały Pi.
Właściciel potwierdził instalację/migrację i działanie urządzenia. Agent nie
przeprowadził niezależnej kontroli SSH. Osobna próba rzeczywistego OTA i
kontrolowanego cofnięcia na Pi pozostaje do wykonania; nie deklarowano próby awarii
lub odcięcia zasilania. Instrukcje instalacji powyżej pozostają runbookiem, nie
poleceniem ponownej instalacji.
