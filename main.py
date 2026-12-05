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
from kivy.uix.popup import Popup
from tools.clio_full_report import build_report
from tools.clio_view import sections
from tools.clio_storage import decode_session, save_last, load_last
from tools.elm_view import describe_capture
from tools.clio_compare import comparison_text
from tools.clio_db_catalog import catalog_text
from tools.clio_catalog_link import decode_catalog, link_text
from tools.clio_simulator_view import open_simulator
from tools.clio_dtc_view import open_dtc_index
from tools.clio_clip_view import open_clip_faults

class MatObdApp(App):
    title = "MAT OBD2"

    def build(self):
        self.views = {}
        self.current_session = None
        self.current_report = None
        self.local_catalog = None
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
        demobar = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        demo.text = "Raport demo"
        demo.size_hint_y = 1
        demobar.add_widget(demo)
        simulator = Button(text="Emulator offline")
        simulator.bind(on_release=lambda *_: open_simulator())
        demobar.add_widget(simulator)
        root.add_widget(demobar)
        storage = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        save = Button(text="Zapisz lokalnie")
        save.bind(on_release=self.save_session)
        restore = Button(text="Ostatni raport")
        restore.bind(on_release=self.restore_session)
        storage.add_widget(save)
        storage.add_widget(restore)
        compare = Button(text="Porównaj")
        compare.bind(on_release=self.compare_saved)
        storage.add_widget(compare)
        root.add_widget(storage)
        dbbar = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        catalog = Button(text="Bazy ECU — X65")
        catalog.bind(on_release=self.open_catalog)
        dbbar.add_widget(catalog)
        importer = Button(text="Importuj DDT JSON")
        importer.bind(on_release=self.import_catalog)
        dbbar.add_widget(importer)
        dtc = Button(text="DTC DDT")
        dtc.bind(on_release=self.open_dtc)
        dbbar.add_widget(dtc)
        root.add_widget(dbbar)
        for names in (("Sterowniki", "Parametry", "Usterki"), ("UCH", "Historia", "ELM327"), ("CLIP DF",)):
            bar = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(4))
            for name in names:
                button = Button(text=name)
                if name == "ELM327":
                    button.bind(on_release=self.open_elm)
                elif name == "CLIP DF":
                    button.bind(on_release=self.open_clip)
                else:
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

    def open_clip(self, *_):
        synthetic = bool(self.current_session and (
            self.current_session.get("synthetic") is True or
            self.current_session.get("fault_inventory", {}).get("vehicle_id") == "DEMO-SYNTHETIC"))
        open_clip_faults(self.current_report, synthetic)

    def open_dtc(self, *_):
        synthetic = bool(self.current_session and (
            self.current_session.get("synthetic") is True or
            self.current_session.get("fault_inventory", {}).get("vehicle_id") == "DEMO-SYNTHETIC"))
        open_dtc_index(self.current_report, self.local_catalog, synthetic)

    def open_catalog(self, *_):
        self.scroll.scroll_y = 1
        if self.local_catalog is None:
            self.body.text = catalog_text()
        else:
            synthetic = bool(self.current_session and (
                self.current_session.get("synthetic") is True or
                self.current_session.get("fault_inventory", {}).get("vehicle_id") == "DEMO-SYNTHETIC"))
            self.body.text = link_text(self.current_report, self.local_catalog, synthetic)
        self.status.text = "Katalog źródeł • zgodność pojazdu niepotwierdzona"

    def import_catalog(self, *_):
        panel = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        panel.add_widget(Label(text="Wklej lokalny JSON z importera X65",
                               size_hint_y=None, height=dp(44)))
        entry = TextInput(multiline=True, hint_text="JSON katalogu, nie surowe XML")
        panel.add_widget(entry)
        result = Label(text="Dane tylko w pamięci, bez transmisji.",
                       size_hint_y=None, height=dp(44))
        panel.add_widget(result)
        actions = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        load = Button(text="Wczytaj")
        clear = Button(text="Usuń katalog")
        close = Button(text="Zamknij")
        popup = Popup(title="Lokalny katalog DDT", content=panel, size_hint=(0.95, 0.85))
        def evaluate(*_args):
            try:
                catalog = decode_catalog(entry.text)
            except (ValueError, TypeError, RecursionError, OverflowError):
                result.text = "Nieprawidłowy katalog. Poprzedni pozostaje bez zmian."
                return
            self.local_catalog = catalog
            popup.dismiss()
            self.open_catalog()
        def discard(*_args):
            self.local_catalog = None
            popup.dismiss()
            self.open_catalog()
        load.bind(on_release=evaluate)
        clear.bind(on_release=discard)
        close.bind(on_release=popup.dismiss)
        for button in (load, clear, close):
            actions.add_widget(button)
        panel.add_widget(actions)
        popup.open()

    def open_elm(self, *_):
        panel = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        panel.add_widget(Label(text="Analiza zapisanej odpowiedzi ELM327 (offline)",
                               size_hint_y=None, height=dp(44)))
        entry = TextInput(hint_text="Wklej pojedynczą zapisaną odpowiedź adaptera",
                          multiline=True)
        panel.add_widget(entry)
        result = Label(text="Nie wykonuje połączeń ani poleceń.",
                       size_hint_y=None, height=dp(110))
        result.bind(size=lambda w, s: setattr(w, "text_size", (s[0], s[1])))
        panel.add_widget(result)
        actions = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(4))
        analyze = Button(text="Analizuj")
        close = Button(text="Zamknij")
        popup = Popup(title="Diagnostyka ELM327", content=panel, size_hint=(0.95, 0.85))
        def evaluate(*_args):
            try:
                result.text = describe_capture(entry.text)
            except ValueError:
                result.text = "Nieprawidłowy lub zbyt długi zapis."
        analyze.bind(on_release=evaluate)
        close.bind(on_release=popup.dismiss)
        actions.add_widget(analyze)
        actions.add_widget(close)
        panel.add_widget(actions)
        popup.open()

    def compare_saved(self, *_):
        try:
            if self.current_session is None:
                raise ValueError("No current session")
            previous = load_last(self.user_data_dir)
            text = comparison_text(previous, self.current_session)
        except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
            self.status.text = "Brak porównywalnego raportu lokalnego"
            return
        self.scroll.scroll_y = 1
        self.body.text = text
        self.status.text = "Porównanie z zapisanym raportem • offline"

    def save_session(self, *_):
        try:
            if self.current_session is None:
                raise ValueError("No valid session")
            save_last(self.user_data_dir, self.current_session)
            self.status.text = "Raport zapisany lokalnie"
        except (OSError, ValueError, TypeError):
            self.status.text = "Nie zapisano raportu (brak danych lub symulacja)"

    def restore_session(self, *_):
        try:
            raw = load_last(self.user_data_dir)
            self.entry.text = json.dumps(raw, ensure_ascii=False)
        except (OSError, ValueError, TypeError, RecursionError):
            self.status.text = "Brak poprawnego zapisanego raportu"
            return
        self.load_report()

    def load_demo(self, *_):
        try:
            path = Path(__file__).resolve().parent / "demo" / "clio_session.json"
            self.entry.text = path.read_text(encoding="utf-8")
        except OSError:
            self.views = {}
            self.current_session = None
            self.current_report = None
            self.status.text = "Brak pliku demonstracyjnego"
            self.body.text = "Nie wczytano danych."
            return
        self.load_report()

    def load_report(self, *_):
        self.views = {}
        self.current_session = None
        self.current_report = None
        self.body.text = "Brak danych."
        try:
            raw = decode_session(self.entry.text)
            report = build_report(raw, raw.get("previous_fault_inventory"))
            self.views = sections(report)
            self.current_session = raw
            self.current_report = report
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
