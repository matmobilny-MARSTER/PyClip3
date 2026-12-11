"""Kivy live console. Android transports are loaded only on Android."""
from threading import Thread
import base64
import traceback
from kivy.logger import Logger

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
    def __init__(self, auto_scan=False, initial_action=None):
        self.auto_scan = auto_scan
        self.initial_action = initial_action
        self.console = LiveConsole()
        self.bridge = None
        self.library = DefinitionLibrary()
        self.busy = False
        self.closed = False
        self.file_callback = None
        self.last_error = ""
        self.read_button = None
        self.scan_button = None
        self.extra_buttons = []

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
        self.scan_button = self.row(panel, (("Odczytaj błędy silnika", self.scan_faults),))[0]
        self.scan_button.disabled = True
        self.extra_buttons = self.row(panel, (("Parametry silnika", self.scan_parameters),
                                             ("Identyfikacja ECU", self.scan_identity)))
        for button in self.extra_buttons:
            button.disabled = True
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
        self.read_button = self.row(panel, (("Odczytaj", self.execute), ("Ulubione", self.favorite),
                         ("Kopiuj log", self.copy_log)))[0]
        self.read_button.disabled = True
        self.row(panel, (("Import DDT XML", self.pick_definition),
                         ("Wyczyść", self.clear), ("Zamknij", self.close)))
        self.popup = Popup(title="Konsola ELM327", content=panel,
                           size_hint=(0.99, 0.97), auto_dismiss=False)
        self.refresh()
        self.popup.open()
        self.reset_devices()

    @staticmethod
    def row(parent, items):
        bar = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(3))
        buttons = []
        for label, fn in items:
            button = Button(text=label)
            button.bind(on_release=fn)
            bar.add_widget(button)
            buttons.append(button)
        parent.add_widget(bar)
        return buttons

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

    def report_error(self, exc):
        self.last_error = traceback.format_exc()
        if self.last_error.strip() == 'NoneType: None':
            self.last_error = str(exc)
        Logger.error('ELM327: ' + self.last_error)
        self.output.text = self.last_error
        self.set_status('Błąd połączenia • szczegóły w logu')

    def prepare_bridge(self):
        # Resolve application classes on Kivy's original Python thread, not a JNI worker.
        try:
            self.init_bridge()
            return True
        except Exception as exc:
            self.report_error(exc)
            return False

    def work(self, fn, done, failed=None):
        if self.busy or self.closed:
            return
        self.busy = True
        self.set_status("Trwa operacja…")
        def worker():
            try:
                value = fn()
            except Exception as exc:
                message = traceback.format_exc()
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
                self.last_error = error
                Logger.error("ELM327: " + error)
                self.output.text = error
                self.set_status("Błąd operacji • szczegóły w logu")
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
        is_usb = self.kind.text == "USB"
        self.baud.height = dp(40) if is_usb else 0
        self.baud.opacity = 1 if is_usb else 0
        self.baud.disabled = not is_usb
        if platform == "android":
            Clock.schedule_once(self.list_devices, 0)

    def list_devices(self, *_):
        if self.busy or self.console.transport is not None:
            return
        kind = self.kind.text
        def start():
            if not self.prepare_bridge():
                return
            self.work(lambda: list(self.bridge.pairedBluetooth()
                                  if kind == "Bluetooth" else self.bridge.usbDevices()),
                      lambda values: self.show_devices(kind, values))
        if kind == "Bluetooth":
            self.bluetooth_permission(start)
        else:
            start()

    def show_devices(self, kind, values):
        if self.kind.text != kind:
            return
        self.devices.values = tuple(str(v) for v in values)
        self.devices.text = self.devices.values[0] if len(self.devices.values) == 1 else "Wybierz adapter"
        self.set_status("Wybierz urządzenie lub naciśnij Połącz" if values else "Brak sparowanych adapterów • sprawdź ustawienia Androida")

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
            bridge = self.bridge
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
            self.read_button.disabled = False
            self.scan_button.disabled = False
            for button in self.extra_buttons:
                button.disabled = False
            self.last_error = ""
            self.set_status("Adapter odpowiada • ECU niepotwierdzone")
            self.output.text = "Identyfikacja adaptera:\n" + identity
            if self.initial_action == "parameters":
                self.scan_parameters()
            elif self.initial_action == "identity":
                self.scan_identity()
            elif self.auto_scan:
                self.scan_faults()
        def start():
            if self.prepare_bridge():
                self.work(operation, ready)
        if kind == "Bluetooth":
            self.bluetooth_permission(start)
        else:
            start()

    def reset_connection(self):
        self.console.transport = None
        self.console.protocol = None
        self.console.ecu_responds = False
        self.scan_button.disabled = True
        for button in self.extra_buttons:
            button.disabled = True
        self.kind.disabled = self.devices.disabled = False
        self.baud.disabled = self.kind.text != "USB"
        self.read_button.disabled = True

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

    def scan_parameters(self, *_):
        self.run_scan(self.console.scan_parameters)

    def scan_identity(self, *_):
        self.run_scan(self.console.scan_identity)

    def scan_faults(self, *_):
        self.run_scan(self.console.scan_faults)

    def run_scan(self, operation):
        if self.busy or self.console.transport is None:
            return
        def done(summary):
            self.output.text = summary
            self.set_status("ECU odpowiada • tożsamość nieustalona" if self.console.ecu_responds
                            else "Brak potwierdzenia ECU")
        self.work(operation, done, self.reset_connection)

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
            self.set_status(row[0] + (" • ECU odpowiada" if self.console.ecu_responds else " • odpowiedź adaptera"))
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
            Clipboard.copy((self.last_error + '\n' if self.last_error else '') + self.console.export())
            self.set_status("Skopiowano log")

    def clear(self, *_):
        if not self.busy:
            self.console.history.clear()
            self.last_error = ""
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
                if self.prepare_bridge():
                    self.work(lambda: self.library.add(base64.b64decode(
                        str(self.bridge.readDocument(uri)), validate=True)), loaded)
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
