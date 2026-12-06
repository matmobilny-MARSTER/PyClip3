"""Kivy live console. Android transports are loaded only on Android."""
from threading import Thread
import base64

from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.metrics import dp
from kivy.utils import platform
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput

from tools.elm_console import LiveConsole
from tools.definition_catalog import DefinitionLibrary

class ConsoleView:
    def __init__(self):
        self.console = LiveConsole()
        self.bridge = None
        self.library = DefinitionLibrary()
        self.busy = False
        self.closed = False
        self.file_callback = None

    def open(self):
        panel = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(4))
        self.status = Label(text="Rozłączono • diagnostyka tylko odczytowa",
                            size_hint_y=None, height=dp(48))
        self.status.bind(size=lambda w, s: setattr(w, "text_size", (s[0], s[1])))
        panel.add_widget(self.status)
        self.kind = Spinner(text="Bluetooth", values=("Bluetooth", "USB"),
                            size_hint_y=None, height=dp(42))
        self.kind.bind(text=self.reset_devices)
        panel.add_widget(self.kind)
        self.devices = Spinner(text="Wybierz adapter", values=(),
                               size_hint_y=None, height=dp(44))
        panel.add_widget(self.devices)
        self.baud = Spinner(text="38400", values=("38400", "115200", "9600", "57600"),
                            size_hint_y=None, height=dp(40))
        panel.add_widget(self.baud)
        self.row(panel, (("Lista urządzeń", self.list_devices),
                         ("Połącz", self.connect), ("Rozłącz", self.disconnect)))
        self.entry = TextInput(hint_text="Polecenie / parametr / nazwa z DDT",
                               multiline=False, size_hint_y=None, height=dp(42))
        self.entry.bind(text=self.refresh, on_text_validate=self.execute)
        panel.add_widget(self.entry)
        scroll = ScrollView(size_hint_y=0.42)
        self.choices = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(2))
        self.choices.bind(minimum_height=self.choices.setter("height"))
        scroll.add_widget(self.choices)
        panel.add_widget(scroll)
        self.output = TextInput(text="Brak odpowiedzi adaptera", readonly=True, multiline=True)
        panel.add_widget(self.output)
        self.row(panel, (("Odczytaj", self.execute), ("Ulubione", self.favorite),
                         ("Kopiuj log", self.copy_log)))
        self.row(panel, (("Import DDT XML", self.pick_definition),
                         ("Wyczyść", self.clear), ("Zamknij", self.close)))
        self.popup = Popup(title="Konsola ELM327", content=panel,
                           size_hint=(0.99, 0.97), auto_dismiss=False)
        self.refresh()
        self.popup.open()

    @staticmethod
    def row(parent, items):
        bar = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(3))
        for label, fn in items:
            button = Button(text=label)
            button.bind(on_release=fn)
            bar.add_widget(button)
        parent.add_widget(bar)

    def set_status(self, text):
        if not self.closed:
            self.status.text = text

    def init_bridge(self):
        if platform != "android":
            raise ValueError("Transport sprzętowy dostępny wyłącznie na Androidzie")
        if self.bridge is None:
            from jnius import autoclass
            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            self.bridge = autoclass("org.matdiagnostic.transport.ElmBridge")(activity)
        return self.bridge

    def work(self, fn, done, failed=None):
        if self.busy or self.closed:
            return
        self.busy = True
        self.set_status("Trwa operacja…")
        def worker():
            try:
                value = fn()
            except Exception as exc:
                message = str(exc)[:240]
                Clock.schedule_once(lambda dt: complete(None, message), 0)
            else:
                Clock.schedule_once(lambda dt: complete(value, None), 0)
        def complete(value, error):
            self.busy = False
            if self.closed:
                return
            if error is not None:
                if failed is not None:
                    failed()
                self.set_status("Błąd: " + error)
            else:
                done(value)
        Thread(target=worker, daemon=True).start()

    def bluetooth_permission(self, action):
        if platform != "android":
            self.set_status("Transport sprzętowy dostępny wyłącznie na Androidzie")
            return
        from jnius import autoclass
        if autoclass("android.os.Build$VERSION").SDK_INT < 31:
            action()
            return
        from android.permissions import check_permission, request_permissions
        permission = "android.permission.BLUETOOTH_CONNECT"
        if check_permission(permission):
            action()
        else:
            def result(_permissions, grants):
                def deliver(_dt):
                    if self.closed:
                        return
                    if grants and all(grants):
                        action()
                    else:
                        self.set_status("Nie przyznano dostępu Bluetooth")
                Clock.schedule_once(deliver, 0)
            request_permissions([permission], result)

    def reset_devices(self, *_):
        self.devices.values = ()
        self.devices.text = "Wybierz adapter"

    def list_devices(self, *_):
        if self.busy or self.console.transport is not None:
            return
        kind = self.kind.text
        def start():
            self.work(lambda: list(self.init_bridge().pairedBluetooth()
                                  if kind == "Bluetooth" else self.init_bridge().usbDevices()),
                      lambda values: self.show_devices(kind, values))
        if kind == "Bluetooth":
            self.bluetooth_permission(start)
        else:
            start()

    def show_devices(self, kind, values):
        if self.kind.text != kind:
            return
        self.devices.values = tuple(str(v) for v in values)
        self.devices.text = "Wybierz adapter"
        self.set_status("Wybierz urządzenie" if values else "Brak rozpoznanych adapterów")

    def connect(self, *_):
        if self.busy or self.console.transport is not None:
            return
        value = self.devices.text
        kind = self.kind.text
        if value not in self.devices.values:
            self.set_status("Najpierw wybierz rozpoznany adapter")
            return
        identifier = value.split(" | ", 1)[0]
        baud = int(self.baud.text)
        def operation():
            bridge = self.init_bridge()
            try:
                if kind == "Bluetooth":
                    bridge.connectBluetooth(identifier)
                else:
                    bridge.connectUsb(int(identifier), baud)
                identity = str(bridge.query("ATI")).strip()
                if not identity or identity.upper() in ("?", "NO DATA", "ERROR"):
                    raise ValueError("Brak odpowiedzi identyfikacyjnej adaptera")
                return identity
            except Exception:
                bridge.close()
                raise
        def ready(identity):
            self.console.transport = self.bridge
            self.kind.disabled = self.devices.disabled = self.baud.disabled = True
            self.set_status("Adapter odpowiada • ECU niepotwierdzone")
            self.output.text = "Identyfikacja adaptera:\n" + identity
        if kind == "Bluetooth":
            self.bluetooth_permission(lambda: self.work(operation, ready))
        else:
            self.work(operation, ready)

    def reset_connection(self):
        self.console.transport = None
        self.kind.disabled = self.devices.disabled = self.baud.disabled = False

    def disconnect(self, *_):
        if self.busy:
            return
        if self.bridge is None:
            self.reset_connection()
            self.set_status("Rozłączono")
            return
        def done(_):
            self.reset_connection()
            self.set_status("Rozłączono")
        self.work(self.bridge.close, done, self.reset_connection)

    def execute(self, *_):
        if self.busy:
            return
        if self.console.transport is None:
            self.set_status("Brak połączenia z adapterem")
            return
        command = self.entry.text
        # Reject unsupported input on UI thread without dropping healthy transport.
        from tools.elm_console import normalize, COMMANDS
        try:
            if normalize(command) not in COMMANDS:
                raise ValueError("Polecenie spoza katalogu odczytu")
        except ValueError as exc:
            self.set_status(str(exc))
            return
        def done(row):
            self.output.text = self.console.export()
            self.output.cursor = (0, len(self.output.text.splitlines()) - 1)
            self.set_status(row[0] + " • odpowiedź adaptera")
        self.work(lambda: self.console.execute(command), done, self.reset_connection)

    def refresh(self, *_):
        self.choices.clear_widgets()
        for code, label, _unit in self.console.suggestions(self.entry.text):
            mark = "* " if code in self.console.favorites else ""
            button = Button(text=mark + code + "  " + label, size_hint_y=None, height=dp(40))
            button.bind(on_release=lambda _button, c=code: setattr(self.entry, "text", c))
            self.choices.add_widget(button)
        for name, digest in self.library.search(self.entry.text):
            self.choices.add_widget(Label(text="DDT • " + name + " [" + digest[:8] + "]",
                                          size_hint_y=None, height=dp(42),
                                          shorten=True, shorten_from="right"))

    def favorite(self, *_):
        if self.busy:
            return
        try:
            self.console.toggle_favorite(self.entry.text)
            self.refresh()
        except ValueError as exc:
            self.set_status(str(exc))

    def copy_log(self, *_):
        if not self.busy:
            Clipboard.copy(self.console.export())
            self.set_status("Skopiowano log")

    def clear(self, *_):
        if not self.busy:
            self.console.history.clear()
            self.output.text = "Brak odpowiedzi adaptera"

    def pick_definition(self, *_):
        if self.busy or self.file_callback is not None or platform != "android":
            return
        from android import activity
        from jnius import autoclass
        from android.runnable import run_on_ui_thread
        code = 4027
        def result(request, status, data):
            if request != code:
                return
            activity.unbind(on_activity_result=result)
            self.file_callback = None
            if status != -1 or data is None or data.getData() is None:
                return
            uri = str(data.getData().toString())
            def import_file(_dt):
                self.work(lambda: self.library.add(base64.b64decode(
                    str(self.init_bridge().readDocument(uri)), validate=True)), loaded)
            Clock.schedule_once(import_file, 0)
        def loaded(added):
            self.refresh()
            prefix = "DDT: dodano profil" if added else "DDT: profil już w katalogu"
            self.set_status(prefix + " • " + str(len(self.library.catalogs)) + " profili • "
                            + str(self.library.count) + " nazw; niezweryfikowane dla ECU")
        @run_on_ui_thread
        def launch():
            try:
                Intent = autoclass("android.content.Intent")
                intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
                intent.addCategory(Intent.CATEGORY_OPENABLE)
                intent.setType("*/*")
                autoclass("org.kivy.android.PythonActivity").mActivity.startActivityForResult(intent, code)
            except Exception:
                Clock.schedule_once(lambda dt: cancel_picker(), 0)
        def cancel_picker():
            activity.unbind(on_activity_result=result)
            self.file_callback = None
            self.set_status("Nie można otworzyć wyboru pliku")
        self.file_callback = result
        activity.bind(on_activity_result=result)
        launch()

    def close(self, *_):
        if self.busy or self.file_callback is not None:
            self.set_status("Zakończ bieżącą operację")
            return
        if self.bridge is not None:
            def done(_):
                self.reset_connection()
                self.closed = True
                self.popup.dismiss()
            self.work(self.bridge.close, done, self.reset_connection)
        else:
            self.closed = True
            self.popup.dismiss()
