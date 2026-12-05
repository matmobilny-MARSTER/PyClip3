"""Candidate label viewer. No persistent data or communication."""
from tools.clio_clip_bundle import import_bundle, candidate_faults, DF


def view_text(bundle, code, report, synthetic=False):
    lines = ["CLIP 149 — ABS 239 (kandydat)",
             "Lokalny import JSON; zawartość nie jest uwierzytelniona przez aplikację.",
             "Opisy nie potwierdzają fizycznego ECU ani diagnozy."]
    if code:
        if not DF.fullmatch(code):
            raise ValueError("Expected explicit DF code")
        label = bundle["labels"].get(code)
        lines.append(code + ": " + (label if label is not None else "Brak w tej definicji"))
    matches = candidate_faults(bundle, report, synthetic)
    lines.append("Powiązane rekordy raportu (wyłącznie kandydaci): " + str(len(matches)))
    lines.extend(r["code"] + ": " + r["label"] for r in matches)
    return "\n\n".join(lines)


def open_clip_faults(report, synthetic):
    from kivy.metrics import dp
    from kivy.uix.boxlayout import BoxLayout
    from kivy.uix.button import Button
    from kivy.uix.label import Label
    from kivy.uix.popup import Popup
    from kivy.uix.scrollview import ScrollView
    from kivy.uix.textinput import TextInput

    panel = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))
    entry = TextInput(hint_text="Lokalny JSON opisów CLIP (ABS 239)", multiline=True,
                      size_hint_y=None, height=dp(100))
    code = TextInput(hint_text="Opcjonalny kod DF", multiline=False,
                     size_hint_y=None, height=dp(44))
    output = Label(text="Kandydat offline. Nie wprowadzaj danych prywatnych.",
                   size_hint_y=None, halign="left", valign="top")
    output.bind(width=lambda w, value: setattr(w, "text_size", (value, None)))
    output.bind(texture_size=lambda w, value: setattr(w, "height", value[1]+dp(12)))
    scroll = ScrollView()
    scroll.add_widget(output)
    for widget in (entry, code, scroll):
        panel.add_widget(widget)
    popup = Popup(title="CLIP DF — lokalne opisy", content=panel, size_hint=(0.96, 0.92))

    def evaluate(*_):
        output.text = "Brak wyniku."
        try:
            output.text = view_text(import_bundle(entry.text), code.text.strip(),
                                    report, synthetic)
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            output.text = "Nieprawidłowy pakiet lub kod DF. Brak wyniku."
        scroll.scroll_y = 1

    def clear(*_):
        entry.text = code.text = ""
        output.text = "Dane usunięte z widoku."

    actions = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
    for label, callback in (("Sprawdź", evaluate), ("Wyczyść", clear), ("Zamknij", popup.dismiss)):
        button = Button(text=label)
        button.bind(on_release=callback)
        actions.add_widget(button)
    panel.add_widget(actions)
    popup.open()
