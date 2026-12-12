"""Compact diagnostic cards shared by the read-only screens."""
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label


def card(title, detail):
    box = BoxLayout(orientation="vertical", size_hint_y=None, padding=dp(12), spacing=dp(5))
    box.bind(minimum_height=box.setter("height"))
    with box.canvas.before:
        Color(.12, .19, .27, 1)
        background = RoundedRectangle(pos=box.pos, size=box.size, radius=[dp(10)])

    def place(widget, _):
        background.pos, background.size = widget.pos, widget.size
    box.bind(size=place, pos=place)
    for content, font, color, bold in (
        (title, "15sp", (.94, .97, .99, 1), True),
        (detail, "13sp", (.72, .82, .9, 1), False),
    ):
        label = Label(text=str(content), font_size=font, bold=bold, color=color,
                      size_hint_y=None, halign="left")
        label.bind(width=lambda w, value: setattr(w, "text_size", (value, None)))
        label.bind(texture_size=lambda w, value: setattr(w, "height", value[1]))
        box.add_widget(label)
    return box


def card_list():
    box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(6))
    box.bind(minimum_height=box.setter("height"))
    return box
