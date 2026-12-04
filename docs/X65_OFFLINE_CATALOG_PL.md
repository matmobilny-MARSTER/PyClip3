# Katalog X65 — etap integracji offline

Ekran „Bazy ECU” prezentuje wyłącznie statystyki zatwierdzonego wcześniej raportu audytu z 04.12.2026, a nie rzeczywiste wykryte ECU. Nie zawiera surowych baz ani ich opisów, poleceń, VIN lub logów.

Lokalny importer inwentaryzacji: po legalnym rozpakowaniu DDT uruchom z katalogu repozytorium:

```
python -m tools.clio_db_catalog "/ścieżka/do/DDT" "/ścieżka/do/DDT/eculist.xml" > x65-local-inventory.json
python -m unittest discover -s tests -p test_clio_db_catalog.py
```

Importer rozpoznaje wyłącznie jawne znaczniki projektu X65 wewnątrz Target i relatywne atrybuty href. Liczy elementy XML, deduplikuje całe definicje po SHA-256, oznacza błędy odczytu. Nie kwalifikuje usług, nie mapuje automatycznie DTC ani nie odczytuje pojazdu. Wynik nie jest jeszcze zgodnym semantycznie katalogiem parametrów. Nie dodawać lokalnego wyniku ani surowych baz do publicznego repozytorium.

Ponownie pobrano 13 woluminów zawierających indeks oraz wszystkie 64 definicje X65, zweryfikowano CRC i długość każdego z tych plików. Analiza oryginalnego XML: 33010 Data, 4348 Request, 279 AutoIdent, 2854 Device, z czego 1657 z niepustym atrybutem DTC. Zbiory identyfikatorów indeksu i definicji zgodne dla 64/64 plików. Importer liczy właściwe rekordy, generuje lokalne skróty pełnych czteropolowych identyfikatorów DDT tylko dla wartości szesnastkowych; 26 rekordów nie spełnia tego zachowawczego kryterium. Nie utożsamia DiagVersion z VDIAG CLIP. Unikalny wynik jest kandydatem, nie dowodem zgodności fizycznego ECU. Kwalifikacja nowego kodu na rzeczywistym pliku i testy CI pozostają oddzielnymi czynnościami. Następny etap: dopasowanie pełnej identyfikacji ECU (rodzina, program, VDIAG), kwalifikacja jednostek i skalowania na zapisanych odpowiedziach oraz ekstrakcja InstallShield CAB z CLIP 149; polskie DocDB nie są potwierdzone dla X65. Brak zmian w sterownikach, transmisji, konfiguracji lub układach bezpieczeństwa.
