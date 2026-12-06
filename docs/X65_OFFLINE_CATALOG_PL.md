# Katalog X65 — etap integracji offline

Ekran „Bazy ECU” prezentuje wyłącznie statystyki zatwierdzonego wcześniej raportu audytu z 04.12.2026, a nie rzeczywiste wykryte ECU. Nie zawiera surowych baz ani ich opisów, poleceń, VIN lub logów.

Lokalny importer inwentaryzacji: po legalnym rozpakowaniu DDT uruchom z katalogu repozytorium:

```
python -m tools.clio_db_catalog "/ścieżka/do/DDT" "/ścieżka/do/DDT/eculist.xml" > x65-local-inventory.json
python -m unittest discover -s tests -p test_clio_db_catalog.py
```

Importer rozpoznaje wyłącznie jawne znaczniki projektu X65 wewnątrz Target i relatywne atrybuty href. Liczy elementy XML, deduplikuje całe definicje po SHA-256, oznacza błędy odczytu. Nie kwalifikuje usług, nie mapuje automatycznie DTC ani nie odczytuje pojazdu. Wynik nie jest jeszcze zgodnym semantycznie katalogiem parametrów. Nie dodawać lokalnego wyniku ani surowych baz do publicznego repozytorium.

Ponownie pobrano 13 woluminów zawierających indeks oraz wszystkie 64 definicje X65, zweryfikowano CRC i długość każdego z tych plików. Analiza oryginalnego XML: 33010 Data, 4348 Request, 279 AutoIdent, 2854 Device, z czego 1657 z niepustym atrybutem DTC. Zbiory identyfikatorów indeksu i definicji zgodne dla 64/64 plików. Importer liczy właściwe rekordy, generuje lokalne skróty pełnych czteropolowych identyfikatorów DDT tylko dla wartości szesnastkowych; 26 rekordów nie spełnia tego zachowawczego kryterium. Nie utożsamia DiagVersion z VDIAG CLIP. Unikalny wynik jest kandydatem, nie dowodem zgodności fizycznego ECU. Kwalifikacja nowego kodu na oryginalnych plikach: PASS. Następny etap: dopasowanie pełnej identyfikacji ECU (rodzina, program, VDIAG), kwalifikacja jednostek i skalowania na zapisanych odpowiedziach oraz ekstrakcja InstallShield CAB z CLIP 149; polskie DocDB nie są potwierdzone dla X65. Brak zmian w sterownikach, transmisji, konfiguracji lub układach bezpieczeństwa.

## Kwalifikacja na rzeczywistych danych — 04.12.2026

Uruchomiono importer z commitu `89f8f4c62dadd3263dc79a34f5fc3b46bd773528`, blob `32138adea7e37993f2701d2d6e0cb929907bf70b` (lokalna kopia zgodna z hashem Git). Wynik: 2174 rekordy indeksu; 64 X65; 64 unikalne pliki; 0 błędów odczytu; 33010 Data, 1657 DTC, 4348 Request, 279 AutoIdent, 14501 Scaled, 15328 List. 253 klucze zgodne między indeksem i definicjami, wszystkie unikalne w tym katalogu; 48 definicji ma co najmniej jeden taki klucz, 16 nie ma. Klucze są kandydatami na podstawie dokładnej zgodności czterech pól DDT, nie potwierdzeniem wyposażenia samochodu. Wynik lokalny z hashami nie jest publikowany. Test nie obejmuje rzeczywistej identyfikacji egzemplarza ani walidacji skalowania i jednostek na zarejestrowanych odpowiedziach.

## Integracja z aplikacją

W widoku „Importuj DDT JSON” wklej lokalny wynik importera (maks. 512 KiB). Katalog pozostaje wyłącznie w pamięci aplikacji i można go usunąć. Walidator sprawdza schemat, zakres liczników, unikalność SHA-256, listy skrótów i zgodność sum. Raport odczytowy może zawierać `identity.ddt` z czterema pełnymi polami `DiagVersion`, `Supplier`, `Soft`, `Version` pochodzącymi z rzeczywistego zapisu. Brak danych, wieloznaczność, katalog niepełny, brak odpowiedzi i symulacja są wyświetlane osobno. Nie wyprowadza się tych pól z identyfikacji CLIP. Wynik nie potwierdza autentyczności zaimportowanego JSON ani zgodności fizycznego ECU. Brak komunikacji z pojazdem i publikacji danych użytkownika. Nowe testy są syntetyczne.

## Normalizacja jednostek pomiarowych (offline)

Wprowadzono jawne konwersje już zdekodowanych wartości do jednostek raportu: °F i K do °C, Pa/hPa/mbar/bar do kPa, mV do V oraz r/min i rev/min do rpm. Nie przeliczamy nieopisanych proporcji na procenty, nie rozpoznajemy jednostek heurystycznie i nie interpretujemy surowych ramek. Niepoprawne wartości i jednostki są odrzucane, a normalizacja odbywa się przed kontrolą duplikatów i konfliktów czasowych. Raport zachowuje listę jednostek źródłowych dla zaakceptowanych próbek. Przeliczenia jednostek nie zastępują kwalifikacji wzorów Scaled DDT, która wymaga oryginalnej definicji, pełnej identyfikacji i zapisanych odpowiedzi. Testy są syntetyczne; nie kwalifikują fizycznego ECU.

## Kwalifikacja arytmetyki Scaled — 04.12.2026

Ponownie odczytano 64 definicje X65 z dostępnych woluminów archiwum, kontrolując długość i CRC każdego pliku. Zbadano 14501 elementów Scaled: wszystkie współczynniki poprawne według ograniczonego parsera, brak dzielnika zero, 9774 bez określonej jednostki. Dla każdego rekordu wykonano cztery syntetyczne obliczenia (0, 1, 255, 65535): 58004 zakończone bez błędu arytmetycznego. Nie jest to weryfikacja poprawności fizycznych pomiarów, zakresów bitowych ani zgodności z konkretnym ECU. Wartości nie są interpretowane jako odczyty pojazdu.

Moduł tools/clio_ddt_scale.py implementuje wyłącznie (x*Step+Offset)/DivideBy dla wcześniej wyodrębnionej liczby całkowitej, zgodnie z opisem https://github.com/cedricp/ddt4all/blob/master/documentation/ddt4all/core/ecu/ecu_data.md. Domyślne współczynniki 1/0/1; Format nie wpływa na obliczenia. Brak jednostki pozostaje null. Moduł nie parsuje ramek, nie wykonuje żądań ani nie generuje poleceń, nie wprowadza wyników do raportu fizycznego pojazdu. Dane źródłowe i prywatne pozostają poza repozytorium. Kwalifikacja rzeczywistych zapisanych pomiarów i powiązania z identyfikacją ECU nadal wymagana. Dziewięć testów jednostkowych sprawdza przypadki poprawne i odrzucanie niepoprawnych danych.

## CLIP 149 — odzysk nagłówka InstallShield

Z rozpakowanego instalatora (archiwum wieloczęściowe) odczytano ponownie katalog ZIP: 621 wpisów, 534 pliki, 482 pliki puste. Z pierwszego woluminu odzyskano data1.cab (9238156 bajtów) i data1.hdr (2959631 bajtów); oba pliki mają sygnaturę ISc( i przeszły kontrolę długości, nagłówka ZIP oraz CRC32. W nagłówku wykryto 13 ciągów ASCII zawierających X65 lub TCOM_067 (w tym nazwy UCHX65P2.INI, UCHX65P3.INI i TCOM_067.Xml). To obecność nazw w nagłówku, nie potwierdzenie zawartości ani dopasowania ECU. Katalog ZIP wskazuje data2.cab o rozmiarze 988464318 bajtów, którego w tym przebiegu nie odzyskano. Lokalny brak unshield oraz niedostępność repozytorium pakietów (błąd DNS) blokują odczyt danych InstallShield. Nie uruchomiono żadnego programu CLIP i nie opublikowano plików źródłowych. Następny etap: pełna ekstrakcja data2.cab i odczyt przy użyciu unshield w środowisku wyposażonym w to narzędzie, a następnie porównanie identyfikacji i opisów z DDT bez zgadywania dopasowania.

## Stabilizacja kompilacji Android

CI 47429320661: regresja PASS, build APK FAIL z powodu próby instalacji niedostępnego build-tools;38.0.0rc1. Commit a54823c wymusza przygotowanie platform-tools, android-36 i stabilnego build-tools;36.0.0 z SDK managera runnera, kontrolę AIDL, zipalign i apksigner oraz wyłączenie automatycznych aktualizacji SDK w Buildozer 1.6.0 na czas CI. W przebiegu 47442777828 etap przygotowania SDK i regresja zakończyły się PASS; kompilacja APK nadal trwała przy zapisie tego raportu.

## Odzysk pełnego zestawu CAB — 05.12.2026

Odzyskano brakujące data2.cab z woluminów z01–z05 archiwum instalatora. Odczyt nagłówków lokalnych ZIP, kontrola strumienia DEFLATE, rozmiar i CRC32: 3/3 PASS. Zestaw lokalny: data1.cab 9 238 156 B, CRC 64dcc42c; data1.hdr 2 959 631 B, CRC b6eca7e9; data2.cab 988 464 318 B, CRC 3785da89. Obliczono SHA-256 wszystkich trzech plików. Nie uruchomiono instalatora ani nie opublikowano plików. Nadal brak działającego unshield i dostępu do pakietu binarnego w środowisku.

Nowy moduł `tools/clio_clip_inventory.py`: lokalna kontrola sygnatur, rozmiarów i SHA-256 zestawu CAB; inwentaryzacja XML/INI po niezależnej ekstrakcji, rozdzielenie jawnego znacznika X65 w XML od wskazówki nazwy, deduplikacja, odrzucanie DTD i symlinków. Brak automatycznego mapowania do ECU; nie wyprowadza kodów DTC z nazwy. Polecenia lokalne: `python -m tools.clio_clip_inventory cab /lokalny/katalog/cab` oraz po niezależnej ekstrakcji `python -m tools.clio_clip_inventory extracted /lokalny/katalog/definicji`. Testy syntetyczne. Plików wynikowych i surowych nie umieszczać w publicznym repozytorium. Kwalifikacja na właściwych rozpakowanych XML CLIP nadal wymagana.

CI 47442777828 zakończyło się SUCCESS po poprawce SDK. Testy statyczne 47443658880 i 47443651085 dla 0ba19f6b również SUCCESS.

## Powtarzalny odzysk CAB z archiwum wieloczęściowego

Moduł `tools/clio_clip_recover.py` pozwala powtórzyć wcześniejszy odzysk lokalnie, bez zależności od tymczasowych plików. Wymaga końcowego pliku ZIP oraz nazwanych oryginalnie woluminów .z01, .z02 itd. Odczytuje centralny katalog i nagłówki lokalne, obsługuje podział danych pomiędzy woluminami, strumieniowo weryfikuje długość, CRC32 i SHA-256. CLI wymaga zgodności rozmiarów i CRC32 trzech wybranych wpisów z poprzednim audytem. Inne wpisy nie są rozpakowywane. Nie obsługuje ZIP64 ani szyfrowania. Wymaga nowego katalogu docelowego, nie uruchamia instalatora. Dane wejściowe i wyjściowe należy przechowywać prywatnie, poza checkoutem repozytorium.

```
python -m tools.clio_clip_recover /prywatny/katalog/Archiwum_20261204_1553.zip /prywatny/katalog/clip-cab
python -m tools.clio_clip_inventory cab /prywatny/katalog/clip-cab
````
Dalsza ekstrakcja InstallShield wymaga osobnego, działającego unshield w prywatnym izolowanym środowisku. Nowe testy wykorzystują własne syntetyczne ZIP-y, nie bazę Renault. W tym przebiegu środowisko wykonawcze nie odpowiadało, dlatego nie potwierdzono ponownej ekstrakcji na rzeczywistym archiwum. Kompilacja 47543628980 oraz kwalifikacja 47543638738 dla b4485335: SUCCESS.

## Poprawka wyboru wpisów CLIP 149

Ponowny odczyt rzeczywistego katalogu centralnego: 621 wpisów, 6 nazw bazowych CAB/HDR. Trzy właściwe wpisy w `CAN_CLIP_149_FULL/`, trzy puste w `Simulation/Simu CLIP V76_EVO.4.0.6/`. Tryb ścisły wybiera wyłącznie dokładne ścieżki właściwego instalatora, nadal odrzuca duplikaty tych ścieżek i niezgodność manifestu. Dodano dwa testy regresji. Wprowadzono osobny workflow pobrania pakietów Debian unshield i libunshield0, bez przesyłania bazy CLIP ani danych samochodu; narzędzie ma działać lokalnie po zweryfikowaniu pakietów. Nie zmieniano prywatnego projektu Oracle ani jego ochrony gałęzi.

## Odzysk właściwego CLIP 149 — 06.12.2026

Pakiety Debian unshield/libunshield0 pobrano w izolowanym CI 47622016003, zweryfikowano SHA-256, rozpakowano bez instalacji systemowej. Unshield 1.5.1 uruchamia się, ale przy rzeczywistym data1.hdr zwraca SIGABRT po wykryciu wersji 16, 57 katalogów i 20821 rekordów. Próby wymuszenia wersji nie pomogły. Nie wyłączano kontroli bezpieczeństwa narzędzia. Niezależny odczyt Python ograniczony do tego formatu: 20821/20821 rekordów z poprawnym indeksem katalogu; 20439 nazwanych i 382 nienazwane rekordy techniczne z flagą 0x8 (same rekordy, nie pliki). Wszystkie niezerowe przesunięcia nazw mieszczą się w tablicy ciągów. Parser nie interpretuje nienazwanych rekordów jako plików. Z pięciu właściwych wpisów X65 odczytano strumienie DEFLATE; długość i MD5 5/5 PASS. TCOM_067.Xml ma jawne TCOM=67, vehTypeCode=X65, dotyczy Clio II faz 2/3/4; 11 EcuKind, 44 EcuRef, 28 unikalnych odwołań doc. Żadne z tych 28 odwołań nie ma dokładnego odpowiednika nazwy bez rozszerzenia w indeksie CAB. Nie oznacza to braku dokumentacji w pakietach zagnieżdżonych. Dwa pozostałe XML sprawdzono składniowo, dwa INI wyłącznie bajtowo; konfiguracja UCH nie jest importowana do aplikacji. Brak przypisania dokumentów DDT/CLIP do fizycznego ECU.

Nowy moduł `tools/clio_clip149_header.py` odtwarza ograniczony odczyt tego zestawu CAB (ścisłe SHA-256 trzech źródeł, granice tablic, pięć nazw, weryfikacja MD5, brak eksportu surowych danych). CLI: `python -m tools.clio_clip149_header /prywatny/katalog/clip-cab`. Testy kodu repozytorium i walidacja całej procedury są odrębne od lokalnego eksperymentu. Referencja formatu: https://github.com/twogood/unshield (MIT). Żadna baza, logi ani konfiguracje nie zostały opublikowane.

## Kolejna kwalifikacja — przygotowanie wydania 1.0, 06.12.2026

Ponownie odzyskano wszystkie trzy CAB (SHA-256 zgodne z audytem). Z 6915 nazwanych wpisów XML, 6912 posiada bezpośrednio dostępne skompresowane dane, 6912/6912 długość i MD5 PASS; 3 nie mają dostępnego przesunięcia. Wśród 414 wpisów DocDB ZIP żaden nie posiada bezpośredniego przesunięcia danych w tym nagłówku. Odczytano dwie wersje Uces.Xml: 1482 oraz 152 rekordy; tylko pierwsza ma odpowiedniki nazw wszystkich 44 referencji topologii TCOM 067. Dokładne porównanie par nazwa/dokument (obcięcie zewnętrznych spacji) daje 43/44 jednoznacznych dopasowań, 1 niejednoznaczne, 0 brakujących; 43 różne pary; 27 niepustych unikatowych identyfikatorów dokumentacji, wszystkie występują w jednoznacznych powiązaniach; 13 referencji bez dokumentu. Poprzednią liczbę 28 korygujemy do 27 po ponownym odczycie źródła. Treści opisów, odpowiedzi ECU i wyposażenie fizyczne pozostają niepotwierdzone. Nie publikujemy źródłowych rekordów.

Dodano dokładne łączenie topologii i indeksu Uces, import zapisanych plików Torque CSV (ściśle rozpoznane angielskie nagłówki, bez danych GPS) oraz tabeli time_s,payload z wcześniej wydzielonymi odpowiedziami standardowymi SAE J1979. Odtwarzanie fikcyjnego zestawu używa tej samej ścieżki dekodowania, nie jest emulatorem protokołu sprzętowego. Brak transmisji, automatycznych ustawień lub komend zapisu. Formuły porównano z https://obd-data.com/pids/ i https://help.emtronaustralia.com.au/emtune/Newtopic2.html; nagłówki Torque z https://torque-bhp.com/community/main-forum/not-all-tracks-available-in-map-view/. Import lokalnych plików przez CLI albo wklejenie CSV w aplikacji, kopiowanie tekstowego podsumowania. Testy są syntetyczne, bez uruchomienia na telefonie.
