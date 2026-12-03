# Baseline Android 16 — 2026-12-03

Wejście: PyClip3-0.02.00-armeabi-v7a_arm64-v8a-release.apk (przesłany do audytu; nie jest publikowany).

Test: tools/check_elf_pages.py; blob Git 06f7acaa32b91fb8e8f0a20a186274e36c01213e, zgodny z lokalną kopią.

Wynik: 110 bibliotek ELF AArch64, 110 niezgodnych z kryterium wyrównania 16 KiB, kod wyjścia 1. Z tego 10 ELF bezpośrednio w APK i 100 w archiwum libpybundle.so.

To wynik statyczny; nie dowodzi awarii na każdym urządzeniu Android 16 (istnieją urządzenia 4 KiB i tryb zgodności). Nie uruchomiono APK, nie wykonano kompilacji, nie testowano połączenia z samochodem.

Blokada importu upstream: nie znaleziono jednoznacznej licencji PyClip3. Przed redystrybucją kodu, zmodyfikowanego APK lub bazy danych należy potwierdzić uprawnienia. Zakres kwalifikacji: wyłącznie odczyt diagnostyczny.
