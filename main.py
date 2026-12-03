"""MAT OBD2 offline preview. No Bluetooth or vehicle control."""
import json
from pathlib import Path
from kivy.app import App
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from tools.clio_full_report import build_report
from tools.clio_view import sections

MAX_INPUT = 512 * 1024

class MatObdApp(App):
    title = "MAT OBD2"

    def build(self):
        self.views = {}
        root = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        root.add_widget(Label(text="MAT OBD2 • Clio II 2003 1.2 16V",
                              size_hint_y=None, height=dp(44)))
        self.status = Label(text="Tryb offline • brak połączenia z pojazdem",
                            size_hint_y=None, height=dp(48))
        self.status.bind(size=lambda w, s: setattr(w, "text_size", (s[0], None)))
        root.add_widget(self.status)
        self.entry = TextInput(hint_text="Wklej JSON sesji diagnostycznej",
                               multiline=True, size_hint_y=None, height=dp(100))
        root.add_widget(self.entry)
        load = Button(text="Analizuj zapisany raport", size_hint_y=None, height=dp(44))
        load.bind(on_release=self.load_report)
        root.add_widget(load)
        demo = Button(text="Tryb demonstracyjny (symulacja)", size_hint_y=None, height=dp(44))
        demo.bind(on_release=self.load_demo)
        root.add_widget(demo)
        for names in (("Sterowniki", "Parametry", "Usterki"), ("UCH", "Historia")):
            bar = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(4))
            for name in names:
                button = Button(text=name)
                button.bind(on_release=lambda _button, n=name: self.show(n))
                bar.add_widget(button)
            root.add_widget(bar)
        scroll = self.scroll = ScrollView()
        self.body = Label(text="Brak danych. Wczytaj zapis sesji.",
                          size_hint_y=None, halign="left", valign="top")
        self.body.bind(width=lambda w, value: setattr(w, "text_size", (value, None)))
        self.body.bind(texture_size=lambda w, value: setattr(w, "height", value[1]+dp(24)))
        scroll.add_widget(self.body)
        root.add_widget(scroll)
        return root

    def load_demo(self, *_):
        try:
            path = Path(__file__).resolve().parent / "demo" / "clio_session.json"
            self.entry.text = path.read_text(encoding="utf-8")
        except OSError:
            self.views = {}
            self.status.text = "Brak pliku demonstracyjnego"
            self.body.text = "Nie wczytano danych."
            return
        self.load_report()

    def load_report(self, *_):
        self.views = {}
        self.body.text = "Brak danych."
        try:
            if len(self.entry.text) > MAX_INPUT:
                raise ValueError("Report exceeds input limit")
            raw = json.loads(self.entry.text)
            if not isinstance(raw, dict):
                raise ValueError("Expected session object")
            report = build_report(raw, raw.get("previous_fault_inventory"))
            self.views = sections(report)
            self.status.text = ("SYMULACJA • dane fikcyjne, nie z samochodu" if raw.get("synthetic") is True
                                else "Raport offline • dane z wprowadzonego zapisu")
            self.show("Sterowniki")
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            self.status.text = "Nieprawidłowy format raportu"
            self.body.text = "Nie wczytano danych. Sprawdź schemat JSON."

    def show(self, name):
        self.scroll.scroll_y = 1
        lines = self.views.get(name, [])
        self.body.text = name + "\n\n" + ("\n\n".join(lines) if lines else "Brak danych w tej sekcji.")

if __name__ == "__main__":
    MatObdApp().run()
