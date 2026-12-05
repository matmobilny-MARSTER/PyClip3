"""CI-only Kivy runtime smoke probe. Not packaged in the normal ARM64 APK."""
import traceback
from kivy.clock import Clock
from kivy.uix.button import Button
from kivy.uix.popup import Popup
from kivy.core.window import Window

def button(root, label):
    matches = [w for w in root.walk() if isinstance(w, Button) and w.text == label]
    if len(matches) != 1:
        raise AssertionError("button unavailable: " + label)
    return matches[0]

def start(app):
    cases = iter([
        ("Bieg jałowy", "Parametry", "800.00"),
        ("Jazda", "Parametry", "2400.00"),
        ("Kod usterki", "Usterki", "P0130"),
        ("Brak odpowiedzi", "Sterowniki", "Brak odpowiedzi"),
        ("Błąd magistrali", "Sterowniki", "Brak odpowiedzi"),
    ])
    def guarded(fn):
        def run(dt):
            try:
                fn()
            except Exception:
                traceback.print_exc()
                print("MAT_RUNTIME_FAIL", flush=True)
        return run

    def next_case():
        case = next(cases, None)
        if case is None:
            print("MAT_RUNTIME_PASS cases=5", flush=True)
            return
        label, section, expected = case
        button(app.root, "Wirtualne ECU (offline)").dispatch("on_release")
        def select():
            popups = [w for w in Window.children if isinstance(w, Popup)]
            if len(popups) != 1:
                raise AssertionError("virtual popup not visible")
            button(popups[0], label).dispatch("on_release")
            def verify():
                button(app.root, section).dispatch("on_release")
                if expected not in app.body.text or not app.status.text.startswith("SYMULACJA"):
                    raise AssertionError("unexpected report view: " + label)
                if app.body.height <= 0 or app.body.texture_size[1] <= 0:
                    raise AssertionError("missing rendered label")
                if label in ("Brak odpowiedzi", "Błąd magistrali") and app.views["Parametry"]:
                    raise AssertionError("unexpected measurements")
                print("MAT_RUNTIME_CASE_PASS " + label, flush=True)
                Clock.schedule_once(guarded(next_case), 0.4)
            Clock.schedule_once(guarded(verify), 0.6)
        Clock.schedule_once(guarded(select), 0.4)
    Clock.schedule_once(guarded(next_case), 1.0)
