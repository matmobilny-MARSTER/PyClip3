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
