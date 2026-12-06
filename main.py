"""MAT OBD2 offline preview. No Bluetooth or vehicle control."""
import json
from pathlib import Path
from kivy.app import App
from kivy.core.clipboard import Clipboard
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
from tools.elm_console import OfflineConsole
from tools.clio_compare import comparison_text

class MatObdApp(App):
    title = "MAT OBD2"

    def build(self):
        self.views = {}
        self.current_session = None
        self.console = OfflineConsole()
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
        for names in (("Sterowniki", "Parametry", "Usterki"), ("UCH", "Historia", "ELM327"), ("Konsola",)):
            bar = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(4))
            for name in names:
                button = Button(text=name)
                if name == "ELM327":
                    button.bind(on_release=self.open_elm)
                elif name == "Konsola":
                    button.bind(on_release=self.open_console)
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

    def open_console(self, *_):
        # The console is deliberately disconnected from all vehicle transports.
        panel = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))
        panel.add_widget(Label(text="SYMULACJA OFFLINE • brak połączenia z ECU",
                               size_hint_y=None, height=dp(42)))
        entry = TextInput(hint_text="Polecenie lub nazwa parametru", multiline=False,
                          size_hint_y=None, height=dp(44))
        panel.add_widget(entry)
        chooser = ScrollView(size_hint_y=0.36)
        choices = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(2))
        choices.bind(minimum_height=choices.setter("height"))
        chooser.add_widget(choices)
        panel.add_widget(chooser)
        output = TextInput(text=self.console.export(), readonly=True, multiline=True)
        panel.add_widget(output)
        status = Label(text="Wybierz podpowiedź lub wpisz kod.", size_hint_y=None,
                       height=dp(44))
        status.bind(size=lambda w, s: setattr(w, "text_size", (s[0], s[1])))
        panel.add_widget(status)
        popup = Popup(title="Konsola ELM327", content=panel, size_hint=(0.97, 0.95))

        def select(code):
            entry.text = code
            entry.focus = False

        def refresh(*_):
            choices.clear_widgets()
            for code, label, _, _unit in self.console.suggestions(entry.text):
                mark = "* " if code in self.console.favorites else ""
                button = Button(text=mark + code + "  " + label,
                                size_hint_y=None, height=dp(43))
                button.bind(on_release=lambda _button, c=code: select(c))
                choices.add_widget(button)

        def execute(*_):
            try:
                code, label, _, _decoded = self.console.execute(entry.text)
                output.text = self.console.export()
                output.cursor = (0, len(output.text.splitlines()) - 1)
                status.text = code + ": " + label + " • symulacja"
                entry.text = ""
                entry.focus = False
            except ValueError as exc:
                status.text = str(exc)

        def favorite(*_):
            try:
                self.console.toggle_favorite(entry.text)
                refresh()
                status.text = "Zmieniono ulubione (bieżąca sesja)"
            except ValueError as exc:
                status.text = str(exc)

        def clear_history(*_):
            self.console.history.clear()
            output.text = self.console.export()
            status.text = "Wyczyszczono historię symulacji"

        def copy_history(*_):
            Clipboard.copy(self.console.export())
            status.text = "Skopiowano historię symulacji"

        actions = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        for label, callback in (("Wykonaj", execute), ("Ulubione", favorite),
                                ("Kopiuj log", copy_history)):
            button = Button(text=label)
            button.bind(on_release=callback)
            actions.add_widget(button)
        panel.add_widget(actions)
        bottom = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        for label, callback in (("Wyczyść", clear_history), ("Zamknij", popup.dismiss)):
            button = Button(text=label)
            button.bind(on_release=callback)
            bottom.add_widget(button)
        panel.add_widget(bottom)
        entry.bind(text=refresh, on_text_validate=execute)
        refresh()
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
            self.status.text = "Brak pliku demonstracyjnego"
            self.body.text = "Nie wczytano danych."
            return
        self.load_report()

    def load_report(self, *_):
        self.views = {}
        self.current_session = None
        self.body.text = "Brak danych."
        try:
            raw = decode_session(self.entry.text)
            report = build_report(raw, raw.get("previous_fault_inventory"))
            self.views = sections(report)
            self.current_session = raw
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
