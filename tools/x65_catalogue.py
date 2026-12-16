"""Presentation and offline lookup. Factory identifiers stay unchanged."""
import json
import re
import unicodedata
from contextlib import closing
from functools import lru_cache

SYSTEMS = {"7A": "Silnik", "26": "UCH • nadwozie", "01": "ABS/ESP",
           "2C": "SRS • poduszki", "04": "Wspomaganie", "29": "Klimatyzacja",
           "6E": "Skrzynia biegów", "13": "Audio", "79": "LPG",
           "07": "Oświetlenie", "3F": "Nawigacja", "08": "TPMS"}
ALL = "Wszystkie układy"
PAGE = 20


def fold(value):
    s = str(value).casefold().replace("ł", "l")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", "".join(
        c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))).split())


_TERMS = """
ppboucle avant conducteur|Obwód klamry pasa kierowcy
airbag lateral thorax avant conducteur|Boczna poduszka tułowia kierowcy
airbag lateral thorax avant passager|Boczna poduszka tułowia pasażera
capteur position siege avant conducteur|Czujnik położenia fotela kierowcy
alimentation du calculateur|Zasilanie sterownika
reseau can|Sieć CAN
airbag frontal conducteur adaptatif niveau 2|Czołowa poduszka kierowcy stopień 2
airbag frontal conducteur ou adaptatif niveau 1|Czołowa poduszka kierowcy standardowa lub stopień 1
num serie a ecrire|Numer seryjny do zapisu
airbag present|Obecność poduszki powietrznej
bva present|Obecność automatycznej skrzyni biegów
defaut memo com transpondeur|Zapisany błąd komunikacji z transponderem
defaut memo entete transpondeur|Zapisany błąd nagłówka transpondera
defaut memo vitesse erronnee|Zapisana usterka sygnału prędkości
defaut memo vitesse indisponible|Zapisany brak sygnału prędkości
regime moteur|Obroty silnika
engine rate|Obroty silnika
engine speed|Obroty silnika
consigne regime ralenti|Zadane obroty biegu jałowego
vitesse vehicule|Prędkość pojazdu
vehicle speed|Prędkość pojazdu
vitesse ard|Prędkość prawego tylnego koła
vitesse arg|Prędkość lewego tylnego koła
vitesse avd|Prędkość prawego przedniego koła
vitesse avg|Prędkość lewego przedniego koła
tension batterie|Napięcie akumulatora
battery voltage|Napięcie akumulatora
tension batterie mesuree|Zmierzone napięcie akumulatora
tension batterie apres relais|Napięcie akumulatora za przekaźnikiem
tension d alimentation|Napięcie zasilania
temperature eau mesuree|Zmierzona temperatura płynu chłodzącego
temperature air mesuree|Zmierzona temperatura powietrza
temperature d eau|Temperatura płynu chłodzącego
temperature eau|Temperatura płynu chłodzącego
temperature d air|Temperatura powietrza
temperature air|Temperatura powietrza
temperature estimee catalyseur|Szacowana temperatura katalizatora
pression collecteur admission|Ciśnienie w kolektorze dolotowym
pression collecteur absolue mesuree|Zmierzone ciśnienie bezwzględne w kolektorze
pression atmospherique|Ciśnienie atmosferyczne
pression de climatisation|Ciśnienie w układzie klimatyzacji
pression freon|Ciśnienie czynnika chłodniczego
temps injection|Czas wtrysku
temps injection reel|Rzeczywisty czas wtrysku
temps de charge bobine|Czas ładowania cewki
angle papillon|Kąt otwarcia przepustnicy
etat contact feux de stop|Stan włącznika świateł stop
etat fonction abs|Stan funkcji ABS
etat fonction ref|Stan rozdziału siły hamowania
nombre de dents|Liczba zębów
circonference pneu|Obwód opony
dimension du pneumatique|Rozmiar opony
angle volant|Kąt obrotu kierownicy
motor assistance torque|Moment wspomagania
current failure|Obecna usterka
historical failure|Usterka historyczna
standard fault|Usterka standardowa
specific fault|Usterka specyficzna
firstdtc|Pierwszy kod usterki
type of fault|Rodzaj usterki
type de defaut|Rodzaj usterki
n fournisseur|Numer dostawcy
n piece|Numer części
session name|Nazwa sesji
output control status|Stan sterowania wyjściem
output control command|Polecenie sterowania wyjściem
output temporary control list|Lista tymczasowego sterowania wyjściami
plafonnier temporise|Czasowe oświetlenie wnętrza
temporisation des plafonniers|Czas świecenia lampek sufitowych
alimentation temporisee|Zasilanie czasowe
presence capteur pluie|Obecność czujnika deszczu
presence capteur lumiere|Obecność czujnika światła
presence running lights|Obecność świateł dziennych
presence supercondamnation|Obecność podwójnego ryglowania
cadencement variable autorise|Zmienny interwał wycieraczek
variation cadencement par vitesse|Interwał wycieraczek zależny od prędkości
balayage supp apres lavage|Dodatkowe przetarcie po spryskaniu szyby
autorisation condamnation en roulant|Zezwolenie na ryglowanie podczas jazdy
autorisation recondamnation automatique|Automatyczne ponowne ryglowanie
car client active|Ryglowanie podczas jazdy aktywowane przez użytkownika
lave projecteurs|Spryskiwacze reflektorów
entree portes avant|Sygnał drzwi przednich
entree portes arrieres|Sygnał drzwi tylnych
portes condamnees can|Drzwi zaryglowane • CAN
entree feux de croisement|Sygnał świateł mijania
entree feux de route|Sygnał świateł drogowych
entree feux de detresse|Sygnał świateł awaryjnych
feux code|Światła mijania
feux de route|Światła drogowe
ligne capteur de pluie|Linia czujnika deszczu
defaut capteur de pluie|Usterka czujnika deszczu
lecture def generiques|Ogólne flagi usterek
lecture def can|Flagi usterek sieci CAN
lecture configuusine parametres generaux|Konfiguracja ogólna UCH
lecture configuration usine|Konfiguracja fabryczna
lecture entrees et etats vehicule|Wejścia i stany pojazdu
lecture etats des sorties|Stany wyjść
lecture etats alarme|Stany alarmu
lecture conf can|Konfiguracja CAN
lecture config tdb|Konfiguracja zestawu wskaźników
rdbli speed|Prędkości kół
rdbli vehicle configuration|Konfiguracja pojazdu
rdbli system status|Stan układu
rdbli odometerframe|Przebieg pojazdu
rdbli dates|Daty sterownika
rdbli process byte|Bajt procesu
trame a0 trame des entrees|Wejścia silnika
trame a1 trame des strategies|Strategie sterowania silnikiem
trame a2 trame des sorties|Wyjścia silnika
trame a3 trame de precision|Pomiary precyzyjne
trame a4 diagnostic eobd sondes|Diagnostyka sond EOBD
trame a5 eobd diagnostic sonde et catalyseur|Sonda i katalizator
trame a6 eobd fuel systeme et misfiring|Układ paliwowy i wypadanie zapłonów
"""
TERMS = dict(line.split("|", 1) for line in _TERMS.strip().splitlines())
for side, position in (("amont", "przed"), ("aval", "za")):
    for kind, prefix in (("", "Napięcie"), ("maximale ", "Maksymalne napięcie")):
        for sensor in ("sonde ", "sonde lambda "):
            TERMS["tension " + kind + sensor + side] = prefix + " sondy lambda " + (
                "przed katalizatorem" if position == "przed" else "za katalizatorem")


@lru_cache(maxsize=4096)
def translate(name):
    key = fold(name)
    if key in TERMS:
        return TERMS[key]
    stem, _, suffix = key.rpartition(" ")
    if stem in TERMS and re.fullmatch(r"(?:[a-z]?[0-9]+|ff)", suffix):
        return TERMS[stem] + " " + suffix.upper()
    return name.strip()


def bilingual(name):
    pl = translate(name)
    return pl if pl == name.strip() else pl + " • " + name.strip()


def addresses(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='addresses'").fetchone():
        return {}
    result = {}
    for digest, address in db.execute("SELECT profile,address FROM addresses"):
        result.setdefault(digest, set()).add(address)
    return result


def breakdown(index):
    with closing(index.connect()) as db:
        groups = addresses(db)
        totals = {}
        for profile in groups:
            for address in groups[profile]:
                totals.setdefault(address, [0, 0, 0])[0] += 1
        for col, table in enumerate(("parameters", "faults"), 1):
            for digest, count in db.execute(f"SELECT profile,count(*) FROM {table} GROUP BY profile"):
                for address in groups.get(digest, ()):
                    totals[address][col] += count
        return totals


class Catalogue:
    def __init__(self, index, table):
        columns = {"profiles": "digest,label,NULL", "parameters": "profile,name,layout",
                   "requests": "profile,name,command", "faults": "profile,name,code,domain"}
        self.rows = []
        self.table = table
        with closing(index.connect()) as db:
            groups = addresses(db)
            labels = dict(db.execute("SELECT digest,label FROM profiles"))
            for digest, name, extra, *domain in db.execute(
                    f"SELECT {columns[table]} FROM {table} ORDER BY 2 COLLATE NOCASE"):
                group = groups.get(digest, ())
                label = labels.get(digest, digest)
                title = translate(name)
                detail = label if table != "profiles" else digest[:12]
                terms = [title, name, label]
                if table == "faults":
                    code = str(extra)
                    if domain[0] == "DDT" and code.isdecimal() and len(code) <= 5 and int(code) <= 65535:
                        code += f" / 0x{int(code):04X}"
                    title = f"{domain[0]} {code} • {title}"
                    terms.append(code)
                elif table == "parameters":
                    unit = (json.loads(extra) or {}).get("scale", {}).get("Unit", "")
                    if unit:
                        detail += " • " + unit
                elif table == "requests" and extra:
                    terms.append(extra)
                    title = extra + " • " + title
                if translate(name) != name.strip():
                    detail = name.strip() + "\n" + detail
                systems = ", ".join(SYSTEMS.get(a, a) for a in sorted(group))
                if systems:
                    detail = systems + " • " + detail
                self.rows.append((group, fold(" ".join(terms)), title, detail))

    def search(self, address, query):
        tokens = fold(query).split()
        if self.table == "faults" and len(tokens) == 1 and re.fullmatch(r"(?:0x)?[0-9a-f]{4}", tokens[0]):
            digits = tokens[0].removeprefix("0x")
            return [(title, detail) for group, key, title, detail in self.rows
                    if (not address or address in group)
                    and (("0x" + digits) in key.split() or tokens[0] in key.split())]
        return [(title, detail) for group, key, title, detail in self.rows
                if (not address or address in group) and all(t in key for t in tokens)]


def import_index(index, contents):
    from io import BytesIO
    from zipfile import ZipFile
    if contents.startswith(b"PK"):
        with ZipFile(BytesIO(contents)) as archive:
            files = archive.infolist()
            if (len(files) != 1 or not files[0].filename.lower().endswith(".sqlite.gz")
                    or files[0].file_size > 4 * 1024 * 1024 or files[0].flag_bits & 1):
                raise ValueError("ZIP musi zawierać tylko jeden indeks .sqlite.gz do 4 MiB")
            contents = archive.read(files[0])
    if not contents.startswith(b"\x1f\x8b"):
        raise ValueError("Wybierz indeks .sqlite.gz lub ZIP z indeksem X65")
    return index.install(BytesIO(contents))
