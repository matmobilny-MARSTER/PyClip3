"""Small Polish fault-label catalogue. No repair commands or vehicle I/O."""
CATALOG_VERSION = "2026.12.04.2"
GENERIC_SOURCE = "https://carscan.app/en/codes/"
RENAULT_SOURCE = "https://www.infoclio.com/interpr_eacute_tation_des_d_eacute_fauts-193.html"
GENERIC = {
    "P0300": "Wykryto wypadanie zapłonów, bez jednoznacznego wskazania cylindra",
    "P0301": "Wypadanie zapłonów — cylinder 1",
    "P0302": "Wypadanie zapłonów — cylinder 2",
    "P0303": "Wypadanie zapłonów — cylinder 3",
    "P0304": "Wypadanie zapłonów — cylinder 4",
    "P0171": "Zbyt uboga mieszanka — bank 1",
    "P0172": "Zbyt bogata mieszanka — bank 1",
    "P0106": "Sygnał ciśnienia w kolektorze poza oczekiwanym zakresem",
    "P0116": "Nieprawidłowy zakres sygnału temperatury cieczy",
    "P0130": "Nieprawidłowość obwodu pierwszej sondy lambda, bank 1",
    "P0420": "Sprawność katalizatora poniżej progu, bank 1",
    "P0562": "Zbyt niskie napięcie instalacji",
}
# Exact recorded program 24, VDIAG 04 only until version mapping is qualified.
DF_5NR_24_04 = {
    "DF003": "Obwód pomiaru temperatury powietrza dolotowego",
    "DF004": "Obwód pomiaru temperatury cieczy chłodzącej",
    "DF018": "Obwód grzałki sondy lambda przed katalizatorem",
    "DF045": "Sygnał czujnika ciśnienia w kolektorze dolotowym",
    "DF061": "Obwód cewki zapłonowej cylindrów 1 i 4",
    "DF006": "Nieprawidłowość obwodu czujnika spalania stukowego",
    "DF010": "Obwód wolnego biegu wentylatora chłodnicy",
    "DF014": "Obwód zaworu odpowietrzania pochłaniacza par paliwa",
    "DF062": "Obwód cewki zapłonowej cylindrów 2 i 3",
    "DF064": "Nieprawidłowa informacja o prędkości pojazdu",
    "DF076": "Nieprawidłowość obwodu przekaźnika głównego",
    "DF084": "Obwód wtryskiwacza cylindra 1",
    "DF085": "Obwód wtryskiwacza cylindra 2",
    "DF086": "Obwód wtryskiwacza cylindra 3",
    "DF087": "Obwód wtryskiwacza cylindra 4",
    "DF102": "Nieprawidłowa praca sondy lambda przed katalizatorem",
    "DF106": "Nieprawidłowa praca katalizatora",
}

def describe_fault(module_id, code, identity=None):
    if module_id != "engine" or not isinstance(code, str):
        return None
    if code in GENERIC:
        return {"label": GENERIC[code], "scope": "generic_engine",
                "source": GENERIC_SOURCE, "catalog_version": CATALOG_VERSION}
    if not isinstance(identity, dict):
        return None
    if (identity.get("family"), identity.get("program"), identity.get("vdiag")) != ("5NR", "24", "04"):
        return None
    if code not in DF_5NR_24_04:
        return None
    return {"label": DF_5NR_24_04[code], "scope": "recorded_5NR_24_04",
            "source": RENAULT_SOURCE, "catalog_version": CATALOG_VERSION}
