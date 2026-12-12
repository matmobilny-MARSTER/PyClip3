"""MAT OBD2 application entry point."""
import json
from kivy.app import App
from kivy.core.window import Window
from kivy.uix.gridlayout import GridLayout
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
from tools.clio_uch_inventory import build_inventory
from tools.diagnostic_sessions import recent_reports
from tools.live_console_ui import ConsoleView
from tools.diagnostic_cards import card, card_list

class MatObdApp(App):
    title = "MAT OBD2"

    def build(self):
        Window.clearcolor = (.055, .085, .12, 1)
        self.views = {}
        self.current_session = None
        self.current_report = None
        self.live = ConsoleView(self.user_data_dir)
        root = BoxLayout(orientation="vertical", padding=dp(16), spacing=dp(10))
        title = Label(text="MAT OBD2", font_size="29sp", bold=True,
                      size_hint_y=None, height=dp(56), halign="left")
        title.bind(width=lambda w, value: setattr(w, "text_size", (value, None)))
        root.add_widget(title)
        vehicle = Label(text="Renault Clio II • X65 / BB0W • 2003",
                        color=(.68, .77, .87, 1), size_hint_y=None, height=dp(25))
        root.add_widget(vehicle)
        scroll = ScrollView(do_scroll_x=False)
        grid = GridLayout(cols=2, spacing=dp(8), size_hint_y=None, padding=(0, dp(12), 0, dp(8)))
        grid.bind(minimum_height=grid.setter("height"))
        grid.bind(width=lambda widget, width: setattr(widget, "cols", 1 if width < dp(300) else 2))
        for mode in ("connect", "full", "faults", "live", "modules", "identity"):
            self.home_button(grid, ConsoleView.TITLES[mode],
                             lambda _, action=mode: self.live.open(action), mode in ("connect", "full"))
        self.home_button(grid, "Odczyt konfiguracji wyposażenia", self.show_equipment)
        self.home_button(grid, "Historia diagnostyki", self.show_history)
        for mode in ("console", "definitions"):
            self.home_button(grid, ConsoleView.TITLES[mode],
                             lambda _, action=mode: self.open_live(action))
        self.home_button(grid, "Ustawienia aplikacji", self.show_settings)
        scroll.add_widget(grid)
        root.add_widget(scroll)
        return root

    def open_live(self, action):
        self.live.offline_report = self.current_report
        self.live.offline_synthetic = bool(self.current_session and self.current_session.get("synthetic"))
        self.live.open(action)

    @staticmethod
    def home_button(parent, title, action, primary=False):
        button = Button(text=title, halign="center", valign="middle", font_size="15sp",
                        background_normal="", background_down="",
                        background_color=(.08, .43, .43, 1) if primary else (.12, .19, .27, 1),
                        size_hint_y=None, height=dp(72))
        button.bind(size=lambda w, s: setattr(w, "text_size", (s[0] - dp(16), s[1])))
        button.bind(on_release=action)
        parent.add_widget(button)

    def popup_panel(self, title):
        panel = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        popup = Popup(title=title, content=panel, size_hint=(.96, .91))
        return panel, popup

    def show_equipment(self, *_):
        panel, popup = self.popup_panel("Konfiguracja wyposażenia • UCH")
        uch = (self.current_report or {}).get("uch")
        features = (uch or build_inventory({"schema_version": 1, "scan_state": "unsupported",
                                           "observations": []}))["features"]
        source = ("Symulacja" if (self.current_session or {}).get("synthetic") else "Zapis offline")
        observations = card_list()
        for item in features:
            if item["status"] == "observed":
                state = "Aktywne" if item["value"] else "Nieaktywne"
            elif item["status"] == "unsupported":
                state = "Nieobsługiwane w zapisanym odczycie"
            else:
                state = "Stan nieustalony"
            if item["evidence"]:
                state += f" • {source} • {item['evidence']}"
            observations.add_widget(card(item["label"], state))
        scroll = ScrollView(do_scroll_x=False)
        scroll.add_widget(observations)
        panel.add_widget(scroll)
        ConsoleView.row(panel, (("Zamknij", popup.dismiss),))
        popup.open()

    def show_history(self, *_):
        panel, popup = self.popup_panel("Historia diagnostyki")
        reports = list(recent_reports(self.user_data_dir))
        select = Label(text="Wybierz zapis sesji" if reports else "Brak zapisanych sesji",
                       size_hint_y=None, height=dp(42))
        panel.add_widget(select)
        output = TextInput(readonly=True)
        if reports:
            from kivy.uix.spinner import Spinner
            labels = {f"{i + 1}  {r['created_utc']}  {r['title']}": r for i, r in enumerate(reports)}
            chooser = Spinner(text=next(iter(labels)), values=tuple(labels),
                              size_hint_y=None, height=dp(46))
            output.text = reports[0]["summary"]
            chooser.bind(text=lambda _, key: setattr(output, "text", labels[key]["summary"]))
            panel.add_widget(chooser)
        panel.add_widget(output)

        def open_import(*_):
            popup.dismiss()
            self.open_offline_reports()
        ConsoleView.row(panel, (("Raporty offline", open_import), ("Zamknij", popup.dismiss)))
        popup.open()

    def show_settings(self, *_):
        panel, popup = self.popup_panel("Ustawienia aplikacji")
        from kivy.uix.switch import Switch
        row = BoxLayout(size_hint_y=None, height=dp(52))
        row.add_widget(Label(text="Łącz ponownie z ostatnim adapterem"))
        option = Switch(active=self.live.preferences.get("reconnect", True), size_hint_x=.2)
        option.bind(active=lambda _, value: self.live.set_auto_reconnect(value))
        row.add_widget(option)
        panel.add_widget(row)
        from kivy.uix.widget import Widget
        panel.add_widget(Widget())
        ConsoleView.row(panel, (("Analiza logu ELM", self.open_elm), ("Zamknij", popup.dismiss)))
        popup.open()

    def open_offline_reports(self, *_):
        panel, popup = self.popup_panel("Raporty offline")
        self.status = Label(text="Otwórz wcześniej zapisany raport lub wklej JSON",
                            size_hint_y=None, height=dp(46))
        panel.add_widget(self.status)
        self.entry = TextInput(hint_text="JSON raportu", multiline=True,
                               size_hint_y=None, height=dp(95))
        panel.add_widget(self.entry)
        ConsoleView.row(panel, (("Analizuj", self.load_report), ("Ostatni", self.restore_session),
                                ("Zapisz", self.save_session), ("Porównaj", self.compare_saved)))
        ConsoleView.row(panel, tuple((name, lambda _, section=name: self.show(section))
                                     for name in ("Sterowniki", "Parametry", "Usterki", "UCH", "Historia")))
        self.scroll = ScrollView()
        self.body = Label(text="Brak danych", size_hint_y=None, halign="left", valign="top")
        self.body.bind(width=lambda w, value: setattr(w, "text_size", (value, None)))
        self.body.bind(texture_size=lambda w, value: setattr(w, "height", value[1] + dp(24)))
        self.scroll.add_widget(self.body)
        panel.add_widget(self.scroll)
        ConsoleView.row(panel, (("Zamknij", popup.dismiss),))
        popup.open()

    def on_pause(self):
        self.live.pause_live()
        return True

    def on_resume(self):
        if self.live.visible and self.live.mode == "live" and self.live.console.transport:
            from kivy.clock import Clock
            Clock.schedule_once(self.live.run_current, 0)

    def on_stop(self):
        self.live.stop()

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

    def load_report(self, *_):
        self.views = {}
        self.current_session = None
        self.current_report = None
        self.body.text = "Brak danych."
        try:
            raw = decode_session(self.entry.text)
            report = build_report(raw, raw.get("previous_fault_inventory"))
            self.views = sections(report)
            self.current_report = report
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
