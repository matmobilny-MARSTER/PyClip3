"""Standard SAE J1979 Mode 01 values used by the X65 dashboard."""

# Fields are label, unit, byte count and numerical conversion.
PARAMETERS = {
    "0104": ("Obciążenie silnika", "%", 1, lambda b: b[0] * 100 / 255),
    "0105": ("Temperatura płynu", "°C", 1, lambda b: b[0] - 40),
    "0106": ("Korekta krótkoterminowa, bank 1", "%", 1, lambda b: b[0] * 100 / 128 - 100),
    "0107": ("Korekta długoterminowa, bank 1", "%", 1, lambda b: b[0] * 100 / 128 - 100),
    "010B": ("Ciśnienie w kolektorze MAP", "kPa", 1, lambda b: b[0]),
    "010C": ("Obroty silnika", "rpm", 2, lambda b: int.from_bytes(b, "big") / 4),
    "010D": ("Prędkość pojazdu", "km/h", 1, lambda b: b[0]),
    "010E": ("Wyprzedzenie zapłonu", "°", 1, lambda b: b[0] / 2 - 64),
    "010F": ("Temperatura powietrza dolotowego", "°C", 1, lambda b: b[0] - 40),
    "0111": ("Położenie przepustnicy", "%", 1, lambda b: b[0] * 100 / 255),
    "0114": ("Napięcie sondy B1S1", "V", 2, lambda b: b[0] / 200),
    "0115": ("Napięcie sondy B1S2", "V", 2, lambda b: b[0] / 200),
    "0121": ("Dystans ze świecącą kontrolką MIL", "km", 2, lambda b: int.from_bytes(b, "big")),
    "0142": ("Napięcie rejestrowane przez ECU", "V", 2, lambda b: int.from_bytes(b, "big") / 1000),
}
STATUS = {
    "0101": ("Kontrolka MIL i gotowość monitorów", 4),
    "0103": ("Stan układu paliwowego", 2),
    "0113": ("Mapa zainstalowanych sond lambda", 1),
    "011C": ("Standard diagnostyki emisji", 1),
}
MASKS = tuple(f"01{base:02X}" for base in range(0, 256, 32))


def describe_status(command, data):
    if command == "0101":
        lamp = "włączona" if data[0] & 0x80 else "wyłączona"
        return f"MIL {lamp}, licznik DTC: {data[0] & 0x7F}, monitory: {data[1:].hex(' ').upper()}"
    if command == "0103":
        states = {0: "brak wskazania", 1: "pętla otwarta, rozgrzewanie",
                  2: "pętla zamknięta", 4: "pętla otwarta, obciążenie lub odcięcie",
                  8: "pętla otwarta, usterka", 16: "pętla zamknięta, usterka sprzężenia"}
        return " / ".join(states.get(x, f"nieznany stan 0x{x:02X}") for x in data)
    if command == "0113":
        sensors = [f"B{i // 4 + 1}S{i % 4 + 1}" for i in range(8) if data[0] & (1 << i)]
        return ", ".join(sensors) or "brak wskazanych sond"
    return f"Identyfikator standardu 0x{data[0]:02X}"


def numeric_value(command, payload):
    parameter = PARAMETERS.get(command)
    if parameter is None or len(payload) != parameter[2]:
        return None
    return parameter[3](payload)
