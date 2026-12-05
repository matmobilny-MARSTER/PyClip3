"""Polish presentation for the validated offline Clio II report."""
from tools.clio_fault_catalog import describe_fault

MODULE_NAMES = dict(engine="Silnik", uch="UCH – elektronika nadwozia",
                    abs="ABS", airbag="Poduszki powietrzne (SRS)",
                    eps="Wspomaganie kierownicy", instrument_cluster="Zestaw wskaźników",
                    hvac="Klimatyzacja")
SCAN_NAMES = dict(complete="Odczyt kompletny", partial="Odczyt częściowy",
                  no_response="Brak odpowiedzi", unsupported="Nieobsługiwany")
FAULT_NAMES = dict(present="Obecny", stored="Zapisany", pending="Oczekujący", unknown="Nieznany")
PARAM_NAMES = dict(engine_speed="Obroty silnika", vehicle_speed="Prędkość pojazdu", coolant_temperature="Temperatura cieczy",
                   intake_air_temperature="Temperatura dolotu", manifold_pressure="Ciśnienie MAP",
                   battery_voltage="Napięcie zasilania", fuel_trim_short="Korekta krótkoterminowa",
                   fuel_trim_long="Korekta długoterminowa", throttle_position="Położenie przepustnicy",
                   pedal_position="Położenie pedału", lambda_upstream_voltage="Sonda lambda przed katalizatorem",
                   lambda_downstream_voltage="Sonda lambda za katalizatorem")
CHANGE_NAMES = dict(unchanged="Bez zmiany", status_changed="Zmiana statusu",
                    newly_observed="Nowo zaobserwowany", previously_unverified="Poprzednio niezweryfikowany",
                    not_observed="Nie zaobserwowano ponownie", current_unverified="Obecnie niezweryfikowany")

def sections(report):
    """Return display text only. Unverified observations remain explicitly unknown."""
    modules, faults, params, uch, history = [], [], [], [], []
    for module in report["modules"]:
        name = MODULE_NAMES.get(module["module_id"], module["module_id"])
        if not module["records"]:
            modules.append(f"{name}: nie badano")
        for record in module["records"]:
            state = SCAN_NAMES[record["scan_state"]]
            modules.append(f"{name} • {record['ecu_id']}\n{state}")
            if not record["faults"]:
                faults.append(f"{name}: brak zapisanych obserwacji ({state})")
            for fault in record["faults"]:
                desc = describe_fault(module["module_id"], fault["code"], record.get("identity"))
                label = desc["label"] if desc else "Brak opisu dla tej wersji ECU"
                faults.append(f"{name} • {fault['code']} • {FAULT_NAMES[fault['status']]}\n{label}")
    for s in report["parameters"]["series"]:
        name = PARAM_NAMES.get(s["key"], s["key"])
        params.append(f"{name} • {s['ecu_id']}\nŚrednia {s['mean']:.2f} {s['unit']} | min {s['minimum']:.2f} | max {s['maximum']:.2f}\nLiczba próbek: {s['count']}")
        input_units = s.get("input_units", [])
        if input_units and input_units != [s["unit"]]:
            params[-1] += "\nJednostki źródłowe: " + ", ".join(input_units)
    rejected = report["parameters"].get("rejected", {})
    if rejected:
        params.append("Odrzucone próbki: " + str(sum(rejected.values())) +
                      "\nNie są uwzględniane w statystykach.")
    if report["uch"] is not None:
        for f in report["uch"]["features"]:
            state = ("Aktywna" if f["value"] else "Nieaktywna") if f["status"] == "observed" else ("Nieobsługiwana" if f["status"] == "unsupported" else "Niezweryfikowana")
            uch.append(f"{f['label']}: {state}")
    if report["fault_changes"] is not None:
        for change in report["fault_changes"]["events"]:
            history.append(f"{change['module_id']} • {change['code']}: {CHANGE_NAMES[change['event']]}")
    return {"Sterowniki": modules, "Parametry": params, "Usterki": faults,
            "UCH": uch, "Historia": history}
