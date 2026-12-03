# MAT OBD2 — zakres dedykowany Clio II X65 2003 1.2 16V

Stan: specyfikacja funkcjonalna, nie implementacja. Profil pojazdu wymaga identyfikacji ECU; D4F/5NR VDIAG 04 i UCH N2/N3 są kandydatami. Nie zakładamy dostępności poszczególnych funkcji ani pełnej zgodności adaptera.

## P0 — fundament
- Identyfikacja rodziny ECU, wersji programu, VDIAG i dostępnych modułów.
- Skanowanie odczytowe z rozróżnieniem: wykryty, nieobsługiwany, brak odpowiedzi, niezainstalowany (tylko gdy potwierdzone).
- Ograniczony budżet zapytań K-Line, pojedyncza kolejka, time-out i jawna ważność próbki. Bez automatycznego ponawiania operacji modyfikujących.
- Diagnostyka wyłącznie na postoju pod nadzorem osoby kompetentnej. Brak zapisu ECU, kasowania błędów, testów wykonawczych, kodowania kluczy i adaptacji.

## P1 — diagnostyka
- Silnik: obroty, temperatura cieczy i dolotu, MAP, napięcie ECU, przepustnica, położenie pedału, korekty mieszanki, obie sondy lambda, status regulacji, błędy wypadania zapłonów, statusy klimatyzacji. Każdy parametr musi zostać potwierdzony dla zidentyfikowanego ECU.
- UCH: stany drzwi i klapy, dostępne statusy oświetlenia i wycieraczek, ogrzewanie szyby, odczyt konfiguracji komfortu; rozpoznanie N2/N3.
- ABS, SRS, EPS: identyfikacja oraz odczyt informacji o usterkach; żadnych zmian lub aktywacji.
- Licznik i HVAC: identyfikacja, dostępne dane i usterki.
- Błędy DF i standardowe DTC: opis zależny od rodziny i wersji ECU, status obecny/zapisany/nieznany, powiązane dane jeżeli dostępne. Nie utożsamiać kodu z pewną przyczyną.

## P2 — analiza
- Wykresy temperatury, obrotów, MAP, korekt mieszanki i sond, porównanie zapisanych sesji offline.
- Raporty problemów: nierówny bieg jałowy, rozgrzewanie, błędy mieszanki, napięcie zasilania; wskazówki informacyjne i zalecenie weryfikacji serwisowej, nie procedury ingerencji.
- Eksport CSV/JSON z czasem, jednostką, źródłem, jakością i wersją ECU. Brak próbki != zero.
- Historia błędów i różnice pomiędzy raportami; zapis lokalny, bez domyślnego przesyłania danych.

## P3 — katalog konfiguracji komfortu (odczyt)
- Ryglowanie automatyczne i ponowne, czasowe oświetlenie wnętrza, zmienny interwał wycieraczek, czujnik deszczu, światła dzienne, sygnał kierunkowskazów: dostępność zależna od wyposażenia i wersji UCH.
- Domykanie szyb, komfortowe kierunkowskazy, Coming Home: niepotwierdzone; nie prezentować jako dostępne bez dowodu.
- Statusy: udokumentowane dla rodziny, wykryte w aucie, nieobsługiwane, nieznane. Bez możliwości zmiany ustawień pojazdu w MAT OBD2; eksport informacji dla serwisu.

## Audyt upstream
W andru666/pyclip3 potwierdzono nazwy funkcji skanowania ECU i odczytu identyfikacji (mod_scan_ecus.py), prezentacji usterek, CSV, dumpów i poleceń (mod_ecu.py), komunikacji ELM (mod_elm.py), obsługi ZIP (mod_zip.py). Nie dowodzi to zgodności z konkretnym autem, Androidem 16 ani kompletności bazy. MAT OBD2 posiada na razie profil JSON, testy ELF i aplikację smoke; nie ma zintegrowanego silnika diagnostycznego.

## Źródła
- PyRen: https://gitlab.com/py_ren/pyren
- PyClip3: https://github.com/andru666/pyclip3
- Dokumentacja UCH: https://www.infoclio.com/pr_eacute_liminaire-244.html
- Dokumentacja 5NR: https://www.infoclio.com/interpr_eacute_tation_des_d_eacute_fauts-193.html
- Dokumentacja liczników: https://www.infoclio.com/pr_eacute_liminaire-240.html
- Dokumentacja elektryczna (wariant eksportowy, nie przenosić konfiguracji bez identyfikacji): https://manualzz.com/doc/53328156/renault-clio-2---electrical-equipment-workshop-manual

## Warunek odbioru
Testy offline z syntetycznymi odpowiedziami ECU, kwalifikacja Android 16, potwierdzenie praw do kodu/bazy i odczytowa weryfikacja rzeczywistego wyposażenia przez osobę kompetentną. Nie publikować cudzych baz ani źródeł bez uprawnień.
