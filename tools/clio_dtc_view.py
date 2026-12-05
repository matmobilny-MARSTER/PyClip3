"""Local-only DTC metadata modal; does not modify the diagnostic session."""
from tools.clio_dtc_import import decode_index, index_text


def open_dtc_index(report, catalog, synthetic):
    from kivy.metrics import dp
    from kivy.uix.boxlayout import BoxLayout
    from kivy.uix.button import Button
    from kivy.uix.label import Label
    from kivy.uix.popup import Popup
    from kivy.uix.scrollview import ScrollView
    from kivy.uix.textinput import TextInput

    panel = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))
    entry = TextInput(hint_text="Wklej JSON indeksu DTC z importera (etap 10)",
                      multiline=True, size_hint_y=None, height=dp(100))
    code = TextInput(hint_text="Opcjonalny dziesiętny ID DDT, nie DF/P",
                     multiline=False, size_hint_y=None, height=dp(44))
    output = Label(text="Dane lokalne, bez połączenia i zapisu.",
                   size_hint_y=None, halign="left", valign="top")
    output.bind(width=lambda w, value: setattr(w, "text_size", (value, None)))
    output.bind(texture_size=lambda w, value: setattr(w, "height", value[1]+dp(12)))
    scroll = ScrollView()
    scroll.add_widget(output)
    for widget in (entry, code, scroll):
        panel.add_widget(widget)
    popup = Popup(title="Indeks DTC DDT — X65", content=panel, size_hint=(0.96, 0.92))

    def evaluate(*_):
        output.text = "Brak wyniku."
        try:
            index = decode_index(entry.text)
            output.text = index_text(index, code.text, report, catalog, synthetic)
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            output.text = "Nieprawidłowy indeks lub identyfikator DDT. Brak wyniku."
        scroll.scroll_y = 1

    def clear(*_):
        entry.text = ""
        code.text = ""
        output.text = "Dane lokalne usunięte z widoku."

    actions = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
    for label, callback in (("Sprawdź", evaluate), ("Wyczyść", clear), ("Zamknij", popup.dismiss)):
        button = Button(text=label)
        button.bind(on_release=callback)
        actions.add_widget(button)
    panel.add_widget(actions)
    popup.open()
