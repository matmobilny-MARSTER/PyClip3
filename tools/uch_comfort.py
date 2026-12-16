"""X65 Phase 2 comfort settings. No arbitrary commands or session unlocks."""
from time import sleep
from tools.clio_live_identity import decode_identity

UCH_DIGEST = "849cf27befabf8db1e49c666e04d19616699c9be595d906d23380935e4dfeba0"
# DDT FirstByte counts from one including 61 D0. Big-endian offset zero is MSB.
# Logical name -> Polish name, 1-based data octet, bit number.
COMFORT = {
    "courtesy_light": ("Czasowe oświetlenie wnętrza", 2, 7),
    "extra_wipe": ("Dodatkowe przetarcie po spryskaniu szyby", 1, 3),
}


def eligible(payload):
    clip = decode_identity("26", payload.hex())
    return bool(clip and clip["matched"] and payload[8:11] == b"C9F"
                and payload[16:20] == bytes.fromhex("00040007"))


def state(raw, key):
    _, octet, bit = COMFORT[key]
    if len(raw) != 5 or raw[:2] != b"\x61\xd0":
        raise ValueError("Niepełna konfiguracja UCH")
    return bool(raw[octet + 1] & (1 << bit))


def apply_comfort(engine, snapshot, key, enable, backup):
    from tools.renault_diagnostics import positive_response
    if key not in COMFORT or type(enable) is not bool or snapshot.get("profile") != UCH_DIGEST:
        raise ValueError("Niepotwierdzony profil lub funkcja")
    with engine.transport_session():
        if snapshot.get("link") != engine.console.connection_id:
            raise ValueError("Zmieniono połączenie. Odczytaj UCH ponownie.")
        identity = engine.connect_ecu("26")
        if not eligible(identity) or identity.hex() != snapshot.get("ecu_hex"):
            raise ValueError("Identyfikacja UCH niezgodna. Zapis zablokowany.")
        before = engine.request("21D0", "26", "61D0")
        if before.hex() != snapshot.get("config_hex") or state(before, key) == enable:
            raise ValueError("Konfiguracja uległa zmianie. Powtórz odczyt.")
        _, octet, bit = COMFORT[key]
        expected = bytearray(before)
        expected[octet + 1] ^= 1 << bit
        backup({"identity": identity.hex(), "before": before.hex(), "feature": key,
                "requested": enable, "expected": expected.hex()})
        try:
            ack = engine.console.transport.setComfort(key, enable)
            sleep(.25)
            after = engine.request("21D0", "26", "61D0")
            if after != expected:
                raise ValueError("Odczyt po zapisie różni się od oczekiwanego")
            positive_response(f"3BD0{bit:02X}{octet:02X}{int(enable):02X}", ack, b"\x7b", "26")
        except Exception as exc:
            raise ValueError("Wynik zapisu niepewny. Odczytaj UCH ponownie. " + str(exc)) from exc
        return after.hex()
