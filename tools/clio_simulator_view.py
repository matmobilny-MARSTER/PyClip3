"""Isolated Kivy modal: no access to current session, storage or network."""
from tools.clio_simulator import demo_text


def open_simulator():
    from kivy.metrics import dp
    from kivy.uix.boxlayout import BoxLayout
    from kivy.uix.button import Button
    from kivy.uix.label import Label
    from kivy.uix.popup import Popup
    from kivy.uix.scrollview import ScrollView
    from kivy.uix.textinput import TextInput

    panel = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))
    panel.add_widget(Label(text="SYMULACJA — brak połączenia z pojazdem",
                           size_hint_y=None, height=dp(38)))
    entry = TextInput(hint_text="Opcjonalnie: lokalny catalog.json v3 (etap 03)",
                      multiline=True, size_hint_y=None, height=dp(84))
    panel.add_widget(entry)
    output = Label(text="", size_hint_y=None, halign="left", valign="top")
    output.bind(width=lambda w, value: setattr(w, "text_size", (value, None)))
    output.bind(texture_size=lambda w, value: setattr(w, "height", value[1]+dp(12)))
    scroll = ScrollView()
    scroll.add_widget(output)
    panel.add_widget(scroll)
    popup = Popup(title="Emulator offline — X65", content=panel, size_hint=(0.96, 0.94))

    def run(faults):
        output.text = "Brak wyników symulacji."
        try:
            output.text = demo_text(entry.text, faults)
        except (ValueError, TypeError, KeyError, ArithmeticError, RecursionError):
            output.text = "SYMULACJA: nieprawidłowy katalog. Brak wyników."
        scroll.scroll_y = 1

    actions = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(4))
    for label, callback in (
        ("Próbki", lambda *_: run(False)),
        ("Awarie", lambda *_: run(True)),
        ("Zamknij", popup.dismiss),
    ):
        button = Button(text=label)
        button.bind(on_release=callback)
        actions.add_widget(button)
    panel.add_widget(actions)
    run(False)
    popup.open()
