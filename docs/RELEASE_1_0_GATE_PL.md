# MAT OBD2 1.0 — bramka wydania

Stan: NO-GO dla oznaczenia 1.0. Oprogramowanie pozostaje wersją rozwojową do analizy offline.

| Kryterium | Stan |
|---|---|
| Kompilacja Android ARM64, ELF 16 KB, podpis | PASS poprzedni commit; nowy wymaga CI |
| Katalog DDT X65 i arytmetyka | PASS ograniczony zakres |
| CLIP TCOM–Uces | 43/44 jednoznaczne, 1 niejednoznaczne |
| Import danych Torque i zapisanych payloadów | implementacja, testy syntetyczne |
| Symulator odtwarzania | implementacja; brak emulatora transportu |
| Opisy DTC z CLIP | brak potwierdzonej mapy treści |
| Identyfikacja fizycznego ECU | brak potwierdzenia |
| ELM327 BT/USB | brak zakwalifikowanego transportu |
| Testy na Androidzie 16 | brak potwierdzenia uruchomienia aktualnego APK |
| Walidacja sprzętowa przez wykwalifikowanego dorosłego | brak |

Nie podnosić numeru do 1.0 i nie publikować jako gotowego wydania do czasu kwalifikacji. Surowe bazy Renault, VIN i logi prywatne pozostają poza repozytorium. Zakres: wyłącznie odczyt i analiza; brak sterowania pojazdem.
