# MAT OBD2 – etap 08: emulator w interfejsie

Gałąź oparta na katalogu offline X65. Przyciski Raport demo i Emulator offline są odrębne. Emulator działa w osobnym oknie bez dostępu do stanu bieżącej sesji, zapisu raportów, Bluetooth, sieci ani pojazdu.

Domyślny katalog zawiera wyłącznie wymyślone dane testowe. Opcjonalnie można wkleić lokalny catalog.json v3 z paczki etapu 03; pozostaje w pamięci okna. Nie umieszczać pliku w publicznym repozytorium. Próbki używają syntetycznej liczby 1, a nie ramek ECU. Tryb Awarie odtwarza cztery rodzaje problemów. Każdy wynik jest synthetic=true i qualified=false. Szerokość domniemana, niejednoznaczne przypisanie lub nieobsługiwane skalowanie blokują wartość; nie ma trybu obchodzenia tych blokad w UI.

Test: python -m unittest discover -s tests -v. Nie kwalifikuje fizycznego ECU, mapowania DF, Bluetooth, CAN, K-Line ani APK. Nie zawiera danych producenta, identyfikacji egzemplarza ani logów. Laboratorium lab/virtual-ecu jest odrębnym etapem transportowym.
