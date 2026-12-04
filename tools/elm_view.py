"""Polish view of recorded ELM adapter responses, never a transport."""
from tools.elm_capture import classify_capture
from tools.clio_eobd_payload import decode_capture, describe_pid

LABELS = {
    "no_data": "Brak danych w zapisie",
    "no_connection": "Zapis wskazuje brak połączenia",
    "interrupted": "Przerwana odpowiedź",
    "bus_error": "Błąd magistrali w zapisie",
    "overflow": "Przepełnienie bufora adaptera",
    "data_error": "Błąd danych",
    "unsupported": "Nierozpoznane polecenie w zapisie",
    "acknowledged": "Potwierdzenie adaptera",
    "incomplete_or_multiple": "Niepełny zapis lub kilka odpowiedzi",
    "ambiguous": "Niejednoznaczna odpowiedź",
    "unverified_hex": "Niezidentyfikowane dane HEX",
    "empty": "Pusta odpowiedź",
}

def describe_capture(text):
    result = classify_capture(text)
    lines = [LABELS[result["status"]]]
    if result["frames"]:
        lines.append("Liczba zapisanych ramek: " + str(len(result["frames"])))
        lines.append("Dane HEX nie potwierdzają tożsamości ECU ani poprawności protokołu.")
    if result["status"] == "unverified_hex" and len(result["frames"]) == 1:
        decoded = decode_capture(text)
        if decoded["state"] in ("decoded", "raw_status", "invalid_length"):
            lines.extend(["", describe_pid(text)])
    lines.append("Analiza offline. Nie wykonano połączenia ani zapytania do pojazdu.")
    return "\n".join(lines)
