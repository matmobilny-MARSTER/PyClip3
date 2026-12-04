# Katalog X65 — etap integracji offline

Ekran „Bazy ECU” prezentuje wyłącznie statystyki zatwierdzonego wcześniej raportu audytu z 04.12.2026, a nie rzeczywiste wykryte ECU. Nie zawiera surowych baz ani ich opisów, poleceń, VIN lub logów.

Lokalny importer inwentaryzacji: po legalnym rozpakowaniu DDT uruchom z katalogu repozytorium:

```
python -m tools.clio_db_catalog "/ścieżka/do/DDT" "/ścieżka/do/DDT/eculist.xml" > x65-local-inventory.json
python -m unittest discover -s tests -p test_clio_db_catalog.py
```

Importer rozpoznaje wyłącznie jawne znaczniki projektu X65 wewnątrz Target i relatywne atrybuty href. Liczy elementy XML, deduplikuje całe definicje po SHA-256, oznacza błędy odczytu. Nie kwalifikuje usług, nie mapuje automatycznie DTC ani nie odczytuje pojazdu. Wynik nie jest jeszcze zgodnym semantycznie katalogiem parametrów. Nie dodawać lokalnego wyniku ani surowych baz do publicznego repozytorium.

Brak rzeczywistych plików XML w aktualnym środowisku testowym: zgodność parsera z konkretnym indeksem wymaga walidacji na oryginale. Następny etap: dopasowanie pełnej identyfikacji ECU (rodzina, program, VDIAG), kwalifikacja jednostek i skalowania na zapisanych odpowiedziach oraz ekstrakcja InstallShield CAB z CLIP 149; polskie DocDB nie są potwierdzone dla X65. Brak zmian w sterownikach, transmisji, konfiguracji lub układach bezpieczeństwa.
