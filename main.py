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
from tools.clio_recorded import torque_report, payload_report, simulated_report, report_text
from kivy.core.clipboard import Clipboard
import csv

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
        self.entry = TextInput(multiline=True)
        session_bar = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        load = Button(text="Importuj raport JSON")
        load.bind(on_release=self.open_session_import)
        demo = Button(text="Demo JSON")
        demo.bind(on_release=self.load_demo)
        session_bar.add_widget(load)
        session_bar.add_widget(demo)
        root.add_widget(session_bar)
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
        root.add_widget(dbbar)
        logbar = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        for title, action in (("Import logów", self.open_logs), ("Symulator", self.replay_fixture), ("Kopiuj raport", self.copy_report)):
            button = Button(text=title)
            button.bind(on_release=action)
            logbar.add_widget(button)
        root.add_widget(logbar)
        for names in (("Sterowniki", "Parametry", "Usterki"), ("UCH", "Historia", "ELM327")):
            bar = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(4))
            for name in names:
                button = Button(text=name)
                if name == "ELM327":
                    button.bind(on_release=self.open_elm)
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

    def open_session_import(self, *_):
        panel = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        entry = TextInput(multiline=True, hint_text="Wklej zapis sesji JSON")
        panel.add_widget(entry)
        actions = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        load = Button(text="Wczytaj")
        close = Button(text="Zamknij")
        popup = Popup(title="Import raportu JSON",content=panel,size_hint=(0.96,0.88))
        def evaluate(*_args):
            self.entry.text = entry.text
            popup.dismiss()
            self.load_report()
        load.bind(on_release=evaluate)
        close.bind(on_release=popup.dismiss)
        actions.add_widget(load)
        actions.add_widget(close)
        panel.add_widget(actions)
        popup.open()

    def present_recorded(self, report):
        # A recorded measurement summary is not the previously imported session.
        self.current_session = None
        self.current_report = None
        self.views = {}
        self.entry.text = ""
        self.scroll.scroll_y = 1
        self.body.text = report_text(report)
        self.status.text = ("SYMULACJA — brak rzeczywistej sesji" if report["synthetic"]
                            else "Pomiary z zapisanego logu — ECU niepotwierdzone")

    def replay_fixture(self, *_):
        self.present_recorded(simulated_report())

    def copy_report(self, *_):
        try:
            Clipboard.copy(self.body.text)
        except Exception:
            self.status.text = "Nie można skopiować raportu"
            return
        self.status.text = "Skopiowano widoczny tekst raportu"

    def open_logs(self, *_):
        panel = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        panel.add_widget(Label(text="Wklej zapis CSV Torque lub CSV time_s,payload",
                               size_hint_y=None, height=dp(44)))
        entry = TextInput(multiline=True, hint_text="CSV — maks. 2 MiB, bez połączenia z pojazdem")
        panel.add_widget(entry)
        message = Label(text="Dane lokalne. GPS nie jest importowany.", size_hint_y=None,height=dp(44))
        panel.add_widget(message)
        bar = BoxLayout(size_hint_y=None,height=dp(44),spacing=dp(4))
        popup = Popup(title="Import zapisanych pomiarów", content=panel,size_hint=(0.96,0.88))
        def evaluate(parser):
            try:
                result = parser(entry.text)
            except (ValueError,TypeError,OverflowError,UnicodeError,csv.Error):
                message.text = "Nieobsługiwany lub uszkodzony zapis CSV."
                return
            popup.dismiss()
            self.present_recorded(result)
        for name, parser in (("Torque CSV",torque_report),("HEX CSV",payload_report)):
            button = Button(text=name)
            button.bind(on_release=lambda _button,p=parser:evaluate(p))
            bar.add_widget(button)
        close=Button(text="Zamknij")
        close.bind(on_release=popup.dismiss)
        bar.add_widget(close)
        panel.add_widget(bar)
        popup.open()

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
