# Wygaszacz i ochrona wyświetlacza — 1.4.0

## Odbiór końcowy — 23 listopada 2026

Właściciel zaakceptował wszystkie zadania grupy i polecił jej zamknięcie.
Zakres tej dokumentacji jest odebrany; wcześniejsze bramki odbioru są historyczne.
Nie oznacza to wykonania dodatkowej próby awarii, kontrolowanego cofnięcia lub
utraty zasilania na Pi. Właściciel zaakceptował zamknięcie bez tych dodatkowych
prób. Dowody i procedury odzyskania poniżej pozostają zachowane.

## Działanie

Po ustawionym czasie bez dotyku wygaszacz pokazuje duży zegar z datą, gdy odtwarzanie
jest zatrzymane lub w pauzie. Podczas muzyki pokazuje okładkę, utwór i mały zegar.
Zmiana utworu, pauza i wznowienie nie wybudzają wygaszacza. Wygaszacz działa także
w dzień; noc korzysta z dotychczasowego harmonogramu i ręcznego trybu nocnego.
Wyłączenie dziennego wygaszacza zachowuje dotychczasowy nocny widok.

Jasność wygaszacza ma osobne wartości dzień/noc (1–100%). Przy pierwszym odczycie
starszej konfiguracji są kopiowane z dotychczasowych poziomów podświetlenia.
Pierwszy dotyk przywraca interfejs i jasność obsługi, nie wykonując akcji pod palcem.
Nocą utrzymuje wybudzenie przez dotychczasowe 30 sekund; kolejne dotyki je przedłużają.
Otwarty formularz ustawień lub lista stacji nie są zastępowane wygaszaczem.

## Ochrona jako opcja

Domyślnie **wyłączona**. Włączenie przesuwa całą zawartość wygaszacza co 60 sekund
pomiędzy dziewięcioma bezpiecznymi pozycjami. Zegar i data są szare na czarnym tle,
bez stałych instrukcji. Kompozycja muzyczna zmniejsza się do obszaru 640×336,
aby razem z okładką, tytułem i zegarem mogła zmieniać pozycję z marginesem 24 px.
Ruch nie dotyczy przycisków podczas normalnej obsługi.

**Całkowite wygaszenie**: Nigdy (domyślnie), 15, 30, 60 lub 120 minut bez dotyku.
Jest aktywne wyłącznie przy włączonej ochronie i pasywnym widoku. Renderuje czarną
klatkę i ustawia fizyczne podświetlenie na 0. Muzyka nie jest zatrzymywana. Pierwszy
dotyk budzi ekran. Wyłączenie ochrony wyłącza również wygaszanie, zachowując wybrany
czas do ewentualnego ponownego włączenia. Demo nie zapisuje do sterownika.

To ograniczanie ryzyka powidoków, nie gwarancja braku wypalenia ani wyłączenie
zasilania całego panelu. Fizyczny efekt poziomu 0 i skuteczność długotrwała wymagają
sprawdzenia na rzeczywistym ekranie.

## Ustawienia

- Panel: **Ekran i noc → Wygaszacz przez całą dobę / Jasność wygaszacza / Ochrona wyświetlacza**.
- Ekran Pi: **Ekran → Ogólne / Jasność / Ochrona**. Zmiany zatwierdza przycisk Zapisz.

Włącznik ochrony w WWW nazywa się **Przesuwaj obraz**. Wybór całkowitego wygaszenia
jest nieaktywny przy wyłączonej ochronie. Wszystkie interfejsy zapisują te same
ustawienia z kontrolą rewizji; przestarzały formularz nie nadpisuje nowszej zmiany.

## Zapis i cofnięcie OTA

Nowa aplikacja używa `state_dir/display-v2.json`. Przy braku tego pliku odczytuje
dawny `display.json`, zachowując rewizję, harmonogram, włącznik i poziomy jasności.
Pierwszy zapis tworzy atomowo pełną nową konfigurację; nie zmienia starego pliku.
Dzięki temu powrót do 1.3.0 nadal odczytuje poprawny, dawny format. Zmiany wykonane
w 1.4 pozostają w pliku v2 i wracają po ponownym uruchomieniu 1.4. Starsza wersja
po cofnięciu widzi ustawienia sprzed migracji, nie późniejsze zmiany v2.

Paczka: Mac użytkownika:
`~/daytone/outputs/daytone-1.4.0.daytone`.
Aktualizacja przez **Urządzenie → Aktualizacje aplikacji**, bez migracji usług
systemowych. Klucz podpisujący, dane logowania, stacje i konfiguracja odtwarzaczy
nie są podmieniane. Normalne i automatyczne cofnięcie używa istniejącego OTA.

## Weryfikacja lokalna — 23 listopada 2026

122 testy przeszły. Scenariusze obejmują zegar podczas pauzy/STOP, muzykę i zmiany
źródła, noc, wybudzanie bez komend audio, odrębne jasności, obraz i podświetlenie 0,
przesuwanie w granicach ekranu, wyłączenie ochrony, otwarte formularze, demo bez
sprzętu, zapis API, rewizje oraz zachowanie starego pliku do cofnięcia. Hardware jest
w tych testach plikiem tymczasowym, a upływ czasu jest sterowany.

Sprawdzono sześć renderów 800×480: zegar, przesunięty zegar, przesuniętą kompozycję
muzyczną i trzy zakładki ustawień. Lokalna przeglądarka: zapis ochrony, jasności
i 15 minut wygaszenia, odczyt ponowny oraz widok telefonu. Dane testowe nie trafiły
na Pi. Font zastępczy macOS różni się od DejaVu na urządzeniu.

Podglądy na Macu: `outputs/saver-settings-2.png`, `outputs/saver-clock-protected.png`,
`outputs/saver-music-protected.png`, `outputs/saver-web-mobile.png` w repozytorium.
Odbiór fizyczny po aktualizacji pozostaje u właściciela.

## Wdrożenie na Pi — 23 listopada 2026

Podpisana paczka została przesłana przez istniejący panel HTTP i zaakceptowana
przez OTA. Dziennik przechodził verifying → starting → success. Nowe wydanie:
`1.4.0-cdf6a95a8edf11dd`, zachowane poprzednie: `1.3.0-096b5896b2ae3664`.
API potwierdziło wersję 1.4.0, świeży status renderującego procesu oraz aktywne
kadius-clock i mpd. Soloist był nieaktywny przed i po aktualizacji; nie uruchamiano
Spotify ani nie przerywano celowo odtwarzania w ramach testu funkcji.

Odczyt ustawień z Pi: ochrona wyłączona, całkowite wygaszenie Nigdy, jasności
wygaszacza 70%/3% zachowane ze starszych ustawień. Agent nie włączał ochrony ani
nie zmieniał preferencji produkcyjnych w ramach weryfikacji. Faktyczne zmiany
pozycji na fizycznym ekranie, skuteczne wygaszenie do 0, dotyk i odsłuch pozostają
odbiorem właściciela. To jest pierwsza potwierdzona aktualizacja aplikacji przez
produkcyjne OTA; osobny kontrolowany test cofnięcia na Pi pozostaje do wykonania.
