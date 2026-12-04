# MAT OBD2 – audyt archiwów (2026-12-04)

## Metoda i zakres
Pobrano wszystkie 48 części trzech dzielonych archiwów ZIP. Weryfikacja obejmowała odczyt katalogów centralnych, lokalnych nagłówków i danych z właściwych woluminów oraz kontrolę długości i CRC32 każdego wpisu (włącznie z katalogami). Analiza wyłącznie offline. Nie uruchamiano instalatorów ani plików wykonywalnych, nie kontaktowano się z ECU i nie publikowano surowych baz, VIN, logów ani danych osobowych.

| Zestaw | Części | Wpisy CRC PASS | Pliki | Katalogi | Pliki puste |
|---|---:|---:|---:|---:|---:|
| DDT2000 | 19 | 9326 | 8358 | 968 | 0 |
| CLIP 149 – rozpakowany instalator | 10 | 621 | 534 | 87 | 482 |
| CLIP 149 – pakiet RAR | 19 | 4 | 4 | 0 | 0 |

## DDT2000 X65
Indeks: 2174 rekordy Target, 144 funkcje, 64 rekordy z jawnym przypisaniem do X65. Wszystkie 64 wskazane definicje XML odczytano i zweryfikowano; 64 różne SHA-256. Liczby poniżej to rekordy definicji, nie liczba fizycznych sterowników ani lista funkcji gotowych do użycia.

| Grupa | Definicje | Dane | DTC | Kandydaci żądań odczytowych |
|---|---:|---:|---:|---:|
| Silnik | 29 | 21036 | 1241 | 1585 |
| Skrzynia biegów | 7 | 5898 | 49 | 188 |
| Airbag | 6 | 2956 | 218 | 85 |
| ABS/ESP | 4 | 249 | 8 | 15 |
| Klimatyzacja | 4 | 286 | 0 | 13 |
| Wspomaganie | 3 | 131 | 12 | 13 |
| UCH | 3 | 930 | 0 | 36 |
| Audio | 3 | 600 | 85 | 126 |
| LPG | 2 | 595 | 31 | 5 |
| Oświetlenie | 1 | 68 | 6 | 5 |
| Nawigacja | 1 | 64 | 7 | 9 |
| TPMS | 1 | 197 | 0 | 9 |
| Razem | 64 | 33010 | 1657 | 2089 |

Łącznie: 4348 rekordów żądań, 279 rekordów autoidentyfikacji, 14501 danych skalowanych, 15328 danych z listami wartości. 29656 nazw danych odwołanych przez syntaktycznych kandydatów odczytu (unikalność w obrębie profilu). 613 różnych par grupa/kod DTC; nie stanowią one podstawy do globalnego scalania opisów, ponieważ znaczenie może zależeć od sterownika i wersji. Kandydaci odczytu wymagają dalszej kwalifikacji semantycznej; nie są listą do automatycznego wysyłania.

Profil 5NR D4: 505 danych, 71 rekordów DTC, 16 kandydatów odczytu; profil ABS Bosch 8: 72 dane, 8 rekordów DTC, 9 kandydatów odczytu. Dokładne dopasowanie konkretnego egzemplarza powinno pozostać lokalne i być oparte na kompletnej identyfikacji ECU. Brak zapisu konfiguracji, resetów, procedur wykonawczych oraz operacji ingerujących w układy bezpieczeństwa.

## CLIP 149
Oryginalny obraz ISO odzyskano z czterech woluminów RAR, długość 3908698112 bajtów, zgodność CRC z nagłówkiem RAR. Katalog ISO: 618 wpisów, 531 plików, 81 pustych plików. W porównaniu z rozpakowaną kopią oryginał zawiera dane w 401 plikach wcześniej pustych.
Odzyskano 18 polskich archiwów DocDB i wykonano test CRC każdego: 18/18 PASS, 103911 wpisów, 103839 plików XML. W manifestach wszystkich 18 nie znaleziono jawnego przypisania X65/B65/C65/L65/BB0W. Nie importować opisów jako zgodnych z X65 bez dodatkowego dowodu.
Nagłówek InstallShield zawiera nazwy TCOM_067.Xml, UCHX65P2.INI, UCHX65P3.INI oraz ścieżki X65. To dowód obecności wpisów indeksu, nie odczyt treści tych plików. Właściwe rozpakowanie danych InstallShield CAB i ich porównanie z DDT jest nadal wymagane. W tym środowisku nie było działającego narzędzia unshield.

## Decyzja integracyjna
Najpierw kwalifikacja lokalnego importera DDT i profili odczytowych zgodnych z identyfikacją, następnie niezależne porównanie z danymi CLIP po rozpakowaniu CAB. Bez publikowania oryginalnych definicji lub opisów przed potwierdzeniem uprawnień licencyjnych. Raport nie jest potwierdzeniem gotowości aplikacji ani testem fizycznego pojazdu.
