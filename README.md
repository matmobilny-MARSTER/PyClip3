# MAT OBD2 — kwalifikacja Android 16

**Nazwa docelowa aplikacji: MAT OBD2.** Proponowany identyfikator docelowego pakietu Android: `org.matdiagnostic.matobd2` (do zastosowania w kompilacji właściwej aplikacji). Obecny pakiet testowy toolchainsmoke pozostaje odrębny. Nazwa repozytorium pozostaje PyClip3.

Narzędzia zgodności dla Renault Clio II (2003, 1.2 16V), ELM327 Bluetooth i Androida 16. Zakres: diagnostyka odczytowa, bez zapisu konfiguracji ECU.

## Źródła

- https://github.com/andru666/pyclip3 (main, wersja 0.02.25 w chwili audytu)
- https://gitlab.com/py_ren/pyren
- https://developer.android.com/guide/practices/page-sizes

Nie importujemy źródeł ani baz danych bez potwierdzenia licencji. To repozytorium zawiera samodzielne narzędzia kwalifikacji, nie gotową aplikację Android.

## Test APK

`python3 tools/check_elf_pages.py aplikacja.apk`

Kontroluje segmenty PT_LOAD bibliotek ELF ARM64, również wewnątrz pakietu TAR Pythona. Kod 0: wszystkie znalezione biblioteki zgodne; kod 1: błędy lub brak bibliotek. Osobno wymagane są sprawdzenie podpisu i `zipalign -c -P 16 -v 4` oraz testy urządzenia. Test nie uruchamia APK.

## Kryteria wydania

1. Potwierdzenie praw do wykorzystania kodu i bazy.
2. Aktualizacja toolchainu: NDK r28+, AGP 8.5.1+, kompatybilny Python/Kivy/p4a, API 36.
3. Testy importu bazy i uprawnień Bluetooth oraz ograniczenie zbędnych uprawnień.
4. Kontrola ELF, ZIP i podpisu oraz uruchomienie na Androidzie 16 w trybie 4/16 KB. Testy na symulatorze ELM327 wyłącznie w trybie odczytu.
5. Wydanie APK dopiero po kwalifikacji. Nie wykonywać zmian konfiguracji samochodu podczas testów.

## Bieżące wydanie

Status gotowości do 1.0: [bramka wydania](docs/RELEASE_1_0_GATE_PL.md). Obecna aplikacja obsługuje raporty i import zapisanych pomiarów offline, nie ma zakwalifikowanego transportu Bluetooth/USB.
