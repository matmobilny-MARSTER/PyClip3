"""Kivy live console. Android transports are loaded only on Android."""
from threading import Thread, Lock
from tools.x65_catalogue import ALL, SYSTEMS, PAGE, Catalogue, bilingual, fold, import_index, breakdown
from time import monotonic
from pathlib import Path
import sqlite3
import json
import base64
import traceback
from math import isfinite
from kivy.logger import Logger

from kivy.clock import Clock
from kivy.graphics import Color, Line
from kivy.uix.widget import Widget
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

from tools.clio_storage import write_atomic
from tools.uch_comfort import COMFORT, state as comfort_state, apply_comfort
from uuid import uuid4
from tools.clio_live_identity import audit_log, imported_identity_text, recorded_identity_text, recorded_modules_text
from tools.diagnostic_sessions import LiveMeasurements, diagnostic_report, export_report, save_report
from tools.elm_console import COMMANDS, LiveConsole, PARAMETERS, normalize
from tools.definition_catalog import DefinitionLibrary
from tools.definition_index import DefinitionIndex
from tools.diagnostic_cards import card, card_list
from tools.renault_diagnostics import RenaultDiagnostics, summary as renault_summary, uch_feature_rows
from tools.clio_live_identity import MODULE_LABELS, recorded_profile

class ConsoleView:
    TITLES = {"connect": "Połącz z samochodem", "full": "Pełna diagnostyka",
              "faults": "Odczytaj błędy", "live": "Parametry na żywo",
              "identity": "Informacje o pojeździe", "modules": "Sterowniki ECU",
              "console": "Konsola ELM327", "definitions": "Baza DDT/CLIP",
              "uch": "Konfiguracja wyposażenia • UCH"}

    def __init__(self, directory):
        self.directory = Path(directory)
        self.console = LiveConsole(self.directory / "live-communication.txt")
        self.bridge = None
        self.catalogue_lock = Lock()
        self.library = None
        self.index = DefinitionIndex(self.directory / "definitions" / "x65.sqlite")
        self.renault = RenaultDiagnostics(self.console, self.index)
        self.index_error = None
        self.detected_modules = {}
        self.busy = False
        self.visible = False
        self.reconnecting = False
        self.reconnect_event = None
        self.reconnect_attempt = 0
        self.file_callback = None
        self.last_error = ""
        self.last_report = None
        self.live_event = None
        self.measurements = None
        self.available_live = ()
        self.live_pinned = []
        self.live_last = {}
        self.live_cursor = 0
        self.live_period = 0.7
        self.live_next = 0
        self.live_target = None
        self.live_labels = {}
        self.pending_action = None
        self.offline_report = None
        self.offline_synthetic = False
        self.kind = None
        self.mode = None
        self.preferences = self.load_preferences()
        favorites = self.preferences.get("favorites")
        if isinstance(favorites, list):
            self.console.favorites.update(code for code in favorites
                                          if isinstance(code, str) and code in COMMANDS)

    def initialize_definitions(self):
        try:
            self.index.initialize(Path(__file__).resolve().parents[1] / "private_assets" / "x65.sqlite.gz")
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.index_error = str(exc)
            Logger.warning("MAT OBD2 index: " + self.index_error)

    def load_preferences(self):
        try:
            path = self.directory / "adapter.json"
            if path.stat().st_size <= 4096:
                record = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(record, dict):
                    return record
        except (OSError, ValueError):
            pass
        return {}

    def set_auto_reconnect(self, enabled):
        self.preferences["reconnect"] = bool(enabled)
        self.save_preferences()

    def save_preferences(self):
        try:
            write_atomic(self.directory / "adapter.json", json.dumps(self.preferences))
        except OSError as exc:
            Logger.warning("ELM327 preferences: " + str(exc))

    def open(self, mode="console", live_target=None):
        if self.busy:
            return
        self.mode = mode
        if mode == "live" and self.live_target != live_target:
            self.live_target = live_target
            self.measurements = None
            self.available_live = ()
            self.live_labels = {}
            self.live_pinned.clear()
            self.live_last.clear()
        self.visible = True
        self.pending_action = mode
        connected = self.console.transport is not None
        panel = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(6),
                          size_hint_y=None)
        viewport = ScrollView(do_scroll_x=False)
        viewport.add_widget(panel)

        def fit_panel(*_):
            panel.height = max(viewport.height, panel.minimum_height)
        panel.bind(minimum_height=fit_panel)
        viewport.bind(height=fit_panel)
        status = "Adapter połączony" if connected else "Wybierz adapter ELM327"
        if mode == "definitions":
            status = "Katalog X65 • definicje offline, bez odczytu auta"
        self.status = Label(text=status, size_hint_y=None, height=dp(50))
        self.status.bind(size=lambda w, s: setattr(w, "text_size", (s[0], s[1])))
        panel.add_widget(self.status)
        if self.library is None:
            self.library = DefinitionLibrary(self.directory)
        self.kind = Spinner(text=self.preferences.get("kind", "Bluetooth"),
                            values=("Bluetooth", "USB"), size_hint_y=None, height=dp(42))
        self.kind.bind(text=self.reset_devices)
        self.devices = Spinner(text="Wybierz adapter", values=(),
                               size_hint_y=None, height=dp(44))
        self.baud = Spinner(text=str(self.preferences.get("baud", 38400)),
                            values=("38400", "115200", "9600", "57600"),
                            size_hint_y=None, height=dp(40))
        self.connection_panel = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4))
        self.connection_panel.bind(minimum_height=self.connection_panel.setter("height"))
        for widget in (self.kind, self.devices, self.baud):
            self.connection_panel.add_widget(widget)
        self.connection_buttons = self.row(self.connection_panel, (("Lista urządzeń", self.list_devices),
                                                                   ("Połącz", self.connect),
                                                                   ("Rozłącz", self.disconnect)))
        if mode != "definitions":
            panel.add_widget(self.connection_panel)
        self.entry = TextInput(hint_text="Polecenie / parametr / nazwa z DDT",
                               multiline=False, size_hint_y=None, height=dp(42))
        self.entry.bind(text=self.refresh, on_text_validate=self.execute)
        self.choices = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(2))
        self.choices.bind(minimum_height=self.choices.setter("height"))
        if mode == "console":
            targets = tuple(MODULE_LABELS[module] for module in self.detected_modules)
            self.console_target = Spinner(text="Standard OBD2", values=("Standard OBD2", *targets),
                                          size_hint_y=None, height=dp(42))
            self.console_target.bind(text=self.refresh)
            panel.add_widget(self.console_target)
            panel.add_widget(self.entry)
            scroll = ScrollView(size_hint_y=0.46, size_hint_min_y=dp(85))
            scroll.add_widget(self.choices)
            panel.add_widget(scroll)
        self.output = TextInput(text="Brak danych z samochodu", readonly=True, multiline=True,
                                size_hint_min_y=dp(110))
        if mode not in ("definitions", "modules", "live", "uch"):
            panel.add_widget(self.output)
        if mode in ("modules", "uch"):
            self.module_cards = card_list()
            panel.add_widget(self.module_cards)
            if mode == "modules":
                self.show_module_cards()
            else:
                self.show_equipment_cards()
        self.live_select = Spinner(text="Wybierz parametr", values=(),
                                   size_hint_y=None, height=dp(43))
        self.live_select.bind(text=self.switch_live_parameter)
        self.graph = Widget(size_hint_y=None, height=dp(122))
        self.graph.bind(pos=self.draw_graph, size=self.draw_graph)
        if mode == "live":
            panel.add_widget(self.live_select)
            self.pin_button = self.row(panel, (("Dodaj parametr do wykresu", self.pin_live),))[0]
            self.measurement_card = card_list()
            self.measurement_card.add_widget(card("Parametry na żywo", "Oczekuje na próbkę"))
            panel.add_widget(self.measurement_card)
            panel.add_widget(self.graph)
            self.row(panel, (("Pauza / wznów", self.toggle_live), ("Nowa sesja", self.new_measurements)))
        self.read_button = None
        if mode == "console":
            self.read_button = self.row(panel, (("Odczytaj", self.execute), ("Ulubione", self.favorite),
                                                 ("Kopiuj log", self.copy_log)))[0]
            self.row(panel, (("Eksportuj log komunikacji", self.export_log),))
            self.refresh()
        elif mode == "definitions":
            self.open_catalogue(panel)
        elif mode != "connect":
            self.read_button = self.row(panel, (("Wykonaj odczyt", self.run_current),))[0]
        if mode in ("full", "faults", "identity", "modules", "live", "uch"):
            self.row(panel, (("Zapisz sesję", self.save_current), ("Eksportuj raport", self.choose_export)))
        self.row(panel, (("Wróć", self.close),))
        self.popup = Popup(title=self.TITLES[mode], content=viewport,
                           size_hint=(0.98, 0.96), auto_dismiss=False)
        self.popup.open()
        self.set_connection_controls(connected)
        if mode == "definitions":
            return
        if connected:
            self.run_current()
        else:
            self.reset_devices()

    def set_connection_controls(self, connected):
        compact = connected and self.mode != "connect"
        self.connection_panel.spacing = 0 if compact else dp(4)
        for control, height, show in ((self.kind, 42, not compact),
                                      (self.devices, 44, not compact),
                                      (self.baud, 40, not compact and self.kind.text == "USB")):
            control.height = dp(height) if show else 0
            control.opacity = int(show)
            control.disabled = connected or not show
        buttons = self.connection_buttons
        bar = buttons[0].parent
        bar.height = 0 if compact else dp(42)
        bar.opacity = int(not compact)
        buttons[0].disabled = buttons[1].disabled = connected
        buttons[2].disabled = not connected or compact
        if self.read_button is not None:
            self.read_button.disabled = not connected

    @staticmethod
    def row(parent, items):
        bar = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(3))
        buttons = []
        for label, fn in items:
            button = Button(text=label, halign="center", valign="middle")
            button.bind(size=lambda w, s: setattr(w, "text_size", (s[0] - dp(6), s[1])))
            button.bind(on_release=fn)
            bar.add_widget(button)
            buttons.append(button)
        parent.add_widget(bar)
        return buttons

    def set_status(self, text):
        if self.visible:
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
        self.output.text = str(exc)
        self.set_status("Nie można przygotować transportu ELM327")

    def prepare_bridge(self):
        # Resolve application classes on Kivy's original Python thread, not a JNI worker.
        try:
            self.init_bridge()
            return True
        except Exception as exc:
            self.report_error(exc)
            return False

    def work(self, fn, done, failed=None, quiet=False):
        if self.busy or not self.visible:
            return
        self.busy = True
        if not quiet:
            self.set_status("Trwa operacja…")

        def worker():
            try:
                value = fn()
            except Exception as exc:
                diagnostic = traceback.format_exc()
                details = str(exc).splitlines()
                message = details[0] if details else type(exc).__name__
                Clock.schedule_once(lambda dt: complete(None, (message, diagnostic)), 0)
            else:
                Clock.schedule_once(lambda dt: complete(value, None), 0)
        def complete(value, error):
            self.busy = False
            if not self.visible:
                return
            if error is not None:
                message, self.last_error = error
                Logger.error("ELM327: " + self.last_error)
                self.set_status(message)
                self.output.text = message
                if failed is not None:
                    failed()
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
                    if not self.visible:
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
        self.set_connection_controls(False)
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
                      lambda values: self.show_devices(kind, values), self.schedule_reconnect)
        if kind == "Bluetooth":
            self.bluetooth_permission(start)
        else:
            start()

    def show_devices(self, kind, values):
        if not self.visible or self.kind.text != kind:
            return
        values = tuple(str(v) for v in values)
        self.devices.values = values
        remember = []
        if self.preferences.get("kind") == kind:
            remember = [value for value in values if self.device_key(kind, value) == self.preferences.get("key")]
        automatic = len(remember) == 1 and self.preferences.get("reconnect", True)
        if len(remember) == 1:
            self.devices.text = remember[0]
        elif len(values) == 1:
            self.devices.text = values[0]
        else:
            self.devices.text = "Wybierz adapter"
        hint = "Sprawdź parowanie Bluetooth" if kind == "Bluetooth" else "Podłącz adapter USB OTG"
        self.set_status("Wybierz urządzenie lub naciśnij Połącz" if values else hint)
        if automatic and (self.pending_action is not None or self.reconnecting):
            self.connect()
        elif self.reconnecting:
            self.schedule_reconnect()

    @staticmethod
    def device_key(kind, value):
        fields = value.split(" | ")
        return fields[0] if kind == "Bluetooth" else fields[1] if len(fields) == 3 else None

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
            try:
                if kind == "Bluetooth":
                    self.bridge.connectBluetooth(identifier)
                else:
                    self.bridge.connectUsb(int(identifier), baud)
                return self.console.attach(self.bridge, value if kind == "Bluetooth" else "", kind)
            except Exception:
                self.bridge.close()
                raise

        def ready(identity):
            self.preferences.update(kind=kind, key=self.device_key(kind, value), baud=baud)
            self.save_preferences()
            self.set_connection_controls(True)
            self.last_error = ""
            self.reconnecting = False
            self.reconnect_attempt = 0
            self.set_status("ECU odpowiada • " + self.console.protocol_label() if self.console.ecu_responds
                            else "ELM327 połączony • ECU nie odpowiedziało")
            self.output.text = "Adapter: " + identity + "\n" + self.console.adapter_description()
            self.run_current()

        def failed():
            self.reset_connection()
            if self.reconnecting:
                self.schedule_reconnect()
            else:
                self.pending_action = None

        def start():
            if self.prepare_bridge():
                self.work(operation, ready, failed)

        if kind == "Bluetooth":
            self.bluetooth_permission(start)
        else:
            start()

    def reset_connection(self):
        self.detected_modules.clear()
        self.pause_live()
        self.console.detach()
        self.set_connection_controls(False)

    def connection_lost(self):
        self.reset_connection()
        if self.preferences.get("reconnect", True) and self.preferences.get("key"):
            self.pending_action = self.mode
            self.reconnecting = True
            self.reconnect_attempt = 0
            self.schedule_reconnect()

    def schedule_reconnect(self):
        if not self.reconnecting or not self.visible:
            return
        if self.reconnect_attempt >= 3:
            self.pending_action = None
            self.reconnecting = False
            self.set_status("Nie udało się przywrócić połączenia po 3 próbach")
            return
        delay = 2 ** (self.reconnect_attempt + 1)
        self.reconnect_attempt += 1
        self.reconnect_event = Clock.schedule_once(self.list_devices, delay)
        self.set_status(f"Ponowne połączenie za {delay} s • próba {self.reconnect_attempt}/3")

    def disconnect(self, *_):
        if self.busy:
            return
        self.pending_action = None
        self.reconnecting = False
        if self.reconnect_event is not None:
            self.reconnect_event.cancel()
        self.pause_live()
        if self.bridge is None or self.console.transport is None:
            self.reset_connection()
            self.set_status("Rozłączono")
            return

        def done(_):
            self.reset_connection()
            self.set_status("Rozłączono")
        self.work(self.bridge.close, done, self.reset_connection)

    def run_current(self, *_):
        self.pending_action = None
        if self.busy or self.console.transport is None:
            return
        if self.mode == "live":
            self.start_live()
            return
        mode = self.mode
        if mode not in ("identity", "faults", "full", "modules", "uch"):
            return

        def done(result):
            summary, rows = result
            for row in rows:
                self.detected_modules.pop(row["module"], None)
                if row.get("plans"):
                    self.detected_modules[row["module"]] = row
            self.output.text = summary
            if mode == "modules":
                self.show_module_cards(rows)
            elif mode == "uch":
                self.show_equipment_cards(rows[0] if rows else None)
            self.last_report = diagnostic_report(self.TITLES[mode], summary, self.console.protocol)
            self.last_report["renault_ecu"] = rows
            self.last_report["renault_frames"] = self.renault.frames.copy()
            self.set_status("Diagnostyka zakończona • " + self.console.protocol_label())
        self.work(lambda: self.scan_current(mode), done, self.connection_lost)

    def scan_current(self, mode):
        sections = []
        if mode == "full":
            sections.append(self.console.scan_all())
        elif mode == "faults":
            sections.append(self.console.scan_faults())
        elif mode == "identity":
            sections.append(self.console.scan_identity())

        def progress(message):
            Clock.schedule_once(lambda _: self.set_status(message), 0)

        target = "engine" if mode == "identity" else None
        rows = self.renault.scan(mode, progress, target)
        sections.append("Bieżący odczyt Renault\n\n" + renault_summary(rows))
        if mode == "uch":
            sections.extend(item["name"] + " • " + item["state"]
                            for item in uch_feature_rows(rows[0]["values"], rows[0].get("uch_error")))
        elif mode in ("identity", "full", "modules"):
            sections.extend((recorded_identity_text(), recorded_modules_text()))
        return "\n\n".join(sections), rows

    def show_module_cards(self, current=()):
        self.module_cards.clear_widgets()
        self.module_cards.add_widget(card("Bieżący odczyt Renault",
                                          "Wybierz sterownik, aby odczytać parametr z dopasowanej definicji."
                                          if current else "Oczekuje na skan KWP2000"))
        for row in current:
            detail = renault_summary([row]).split("\n", 1)[1]
            self.module_cards.add_widget(card(MODULE_LABELS[row["module"]], detail))
            if row.get("plans"):
                self.row(self.module_cards, (("Odczytaj parametr • " + MODULE_LABELS[row["module"]],
                                              lambda _, module=row: self.open_module_reads(module)),))
        self.module_cards.add_widget(card("Zapis historyczny PyRen", recorded_modules_text()))

    def confirm_comfort(self, row, key, enable):
        if self.busy or self.console.transport is None:
            return
        title = COMFORT[key][0]
        action = "Włącz" if enable else "Wyłącz"
        panel = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        message = Label(text=f"{title}\n{action} w samochodzie?\n\nTylko na postoju. Zostanie zapisana kopia "
                             "ustawień. Nie odłączaj adaptera podczas zmiany.", halign="center")
        message.bind(width=lambda w, v: setattr(w, "text_size", (v, None)))
        panel.add_widget(message)
        dialog = Popup(title="Zmiana konfiguracji UCH", content=panel, size_hint=(.94, .64),
                       auto_dismiss=False)

        def save_backup(data):
            write_atomic(self.directory / "uch-backups" / (uuid4().hex + ".json"),
                         json.dumps(data, ensure_ascii=False))

        def confirm(*_):
            dialog.dismiss()
            self.show_equipment_cards()
            self.last_report = None
            self.work(lambda: apply_comfort(self.renault, row, key, enable, save_backup),
                      lambda _: self.run_current())
        self.row(panel, (("Anuluj", dialog.dismiss), (action, confirm)))
        dialog.open()

    def show_equipment_cards(self, current=None):
        self.module_cards.clear_widgets()
        current = current or {}
        self.module_cards.add_widget(card("Bieżący odczyt UCH", current.get("status", "Oczekuje na połączenie")))
        for error in current.get("errors", ()):
            self.module_cards.add_widget(card("Błąd odczytu", error))
        if current.get("config_hex"):
            for key, (title, _, _) in COMFORT.items():
                enabled = comfort_state(bytes.fromhex(current["config_hex"]), key)
                self.module_cards.add_widget(card(title, "Włączone" if enabled else "Wyłączone"))
                self.row(self.module_cards, (("Wyłącz" if enabled else "Włącz",
                         lambda _, k=key, v=not enabled: self.confirm_comfort(current, k, v)),))
        elif current:
            self.module_cards.add_widget(card("Zmiana ustawień zablokowana",
                "Potrzebna pełna zgodność UCH i poprawny odczyt 21D0. "
                "Dostępne dla zgodnej wersji • czasowe oświetlenie i dodatkowe przetarcie po spryskaniu."))
        for feature in uch_feature_rows(current.get("values", ()), current.get("uch_error")):
            self.module_cards.add_widget(card(feature["name"], ("Orientacyjnie • " if current.get("candidate") else "") + feature["state"]))
        for value in current.get("values", ()):
            options = value.get("options")
            choices = "\n".join(f"{key} • {label}" for key, label in options.items()) if options else ""
            self.module_cards.add_widget(card(bilingual(value["name"]),
                f"{value['value'] if value['value'] is not None else 'Wartość nieopisana'} {value['unit'] or ''}"
                + ("\nDostępne wartości:\n" + choices if choices else "")))

    def open_module_reads(self, row):
        panel = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        choices = {command + " • " + bilingual(name): command for command, name in row["plans"].items()}
        select = Spinner(text=next(iter(choices)), values=tuple(choices),
                         size_hint_y=None, height=dp(48))
        panel.add_widget(select)
        results = TextInput(readonly=True, multiline=True)
        panel.add_widget(results)
        popup = Popup(title=MODULE_LABELS[row["module"]] + " • odczyt parametrów",
                      content=panel, size_hint=(.96, .92))

        def run(*_):
            command = choices[select.text]
            def done(rows):
                results.text = renault_summary(rows)
                self.last_report = diagnostic_report(self.TITLES["modules"], results.text, self.console.protocol)
                self.last_report["renault_ecu"] = rows
                self.last_report["renault_frames"] = self.renault.frames.copy()
                self.set_status("Odczyt parametru zakończony")
            self.work(lambda: self.renault.scan("parameter", target=row["module"], command=command,
                                                expected_profile=row["profile"]),
                      done, self.connection_lost)
        def watch(*_):
            if self.busy or self.console.transport is None:
                return
            target = (row["module"], row["profile"], choices[select.text])
            popup.dismiss()
            self.popup.dismiss()
            self.open("live", live_target=target)

        self.row(panel, (("Odczytaj", run), ("Rejestruj", watch), ("Zamknij", popup.dismiss)))
        popup.open()

    def open_catalogue(self, panel):
        self.row(panel, (("Indeks X65 • ZIP/GZ", self.pick_index),
                         ("Stan baz", self.show_catalogue_status)))
        self.row(panel, (("DDT ZIP", self.pick_ddt_zip), ("XML / JSON", self.pick_definition),
                         ("Log PyRen", self.pick_pyren_log)))
        self.catalogue_search = TextInput(hint_text="Szukaj po polsku, DDT lub HEX", multiline=False,
                                          size_hint_y=None, height=dp(44))
        self.catalogue_type = Spinner(text="Parametry", values=("Parametry", "DTC", "Żądania", "Warianty"),
                                      size_hint_y=None, height=dp(42))
        self.catalogue_system = Spinner(text=ALL, values=(ALL, *SYSTEMS.values()),
                                        size_hint_y=None, height=dp(44))
        self.cached_table = None
        self.cached_data = None
        self.catalogue_trigger = Clock.create_trigger(self.query_catalogue, .22)
        for widget in (self.catalogue_system, self.catalogue_type, self.catalogue_search):
            widget.bind(text=self.refresh_catalogue)
            panel.add_widget(widget)
        self.row(panel, (("Dekoduj zapisaną ramkę", self.open_decoder),))
        self.page_label = Label(size_hint_y=None, height=dp(32))
        panel.add_widget(self.page_label)
        self.nav = self.row(panel, (("Wstecz", lambda _: self.show_page(-1)),
                                    ("Idź do…", self.jump_page),
                                    ("Dalej", lambda _: self.show_page(1))))
        self.catalogue_cards = card_list()
        panel.add_widget(self.catalogue_cards)
        self.refresh_catalogue()

    def refresh_catalogue(self, *_):
        self.catalogue_ticket = object()
        self.page_label.text = "Wyszukiwanie…"
        self.catalogue_cards.clear_widgets()
        for button in self.nav:
            button.disabled = True
        self.catalogue_trigger()

    def query_catalogue(self, *_):
        if not self.visible or self.mode != "definitions":
            return
        ticket = self.catalogue_ticket
        query = self.catalogue_search.text
        address = next((k for k, v in SYSTEMS.items() if v == self.catalogue_system.text), None)
        table = {"Parametry": "parameters", "DTC": "faults", "Żądania": "requests",
                 "Warianty": "profiles"}[self.catalogue_type.text]

        def deliver(rows, error):
            if ticket is not self.catalogue_ticket or not self.visible or self.mode != "definitions":
                return
            self.catalogue_rows = rows
            self.page_number = 0
            self.show_page(0)
            if error:
                self.page_label.text = "Błąd indeksu X65"
                self.set_status(error)

        def search():
            rows = []
            error = None
            try:
                with self.catalogue_lock:
                    if ticket is not self.catalogue_ticket:
                        return
                    if self.index.path.exists():
                        info = self.index.path.stat()
                        key = (table, info.st_ino, info.st_mtime_ns)
                        data = self.cached_data if self.cached_table == key else None
                        if data is None:
                            data = Catalogue(self.index, table)
                            if self.mode != "definitions" or not self.visible:
                                return
                            self.cached_data = data
                            self.cached_table = key
                        rows = data.search(address, query)
                if table == "faults" and self.library.clip and address in (None, "01"):
                    for code, label in self.library.clip["labels"].items():
                        if fold(query) in fold(code + " " + label):
                            rows.append((f"CLIP {code} • {label}", "ABS 239 • pakiet lokalny"))
                if table == "parameters" and address is None:
                    for name, digest, meta in self.library.search_parameters(query, limit=100):
                        rows.append((bilingual(name), f"XML • {digest[:8]} " + meta.get("Unit", "")))
            except (OSError, sqlite3.Error, ValueError, TypeError, AttributeError) as exc:
                error = str(exc)
            Clock.schedule_once(lambda dt: deliver(rows, error), 0)
        Thread(target=search, daemon=True).start()

    def jump_page(self, *_):
        total = (len(self.catalogue_rows) + PAGE - 1) // PAGE
        panel = BoxLayout(orientation="vertical", spacing=dp(8))
        field = TextInput(multiline=False, input_filter="int", hint_text=f"Numer strony 1–{total}")
        panel.add_widget(field)
        popup = Popup(title="Przejdź do strony", content=panel, size_hint=(.9, None), height=dp(200))

        def jump(*_):
            if 0 < len(field.text) <= 6 and field.text.isdecimal() and 1 <= int(field.text) <= total:
                self.show_page(int(field.text) - 1 - self.page_number)
                popup.dismiss()
            else:
                field.text = ""
        field.bind(on_text_validate=jump)
        self.row(panel, (("Anuluj", popup.dismiss), ("Przejdź", jump)))
        popup.open()

    def show_page(self, delta):
        rows = self.catalogue_rows
        end = max(0, (len(rows) - 1) // PAGE)
        self.page_number = max(0, min(end, self.page_number + delta))
        start = self.page_number * PAGE
        self.nav[0].disabled = self.page_number == 0
        self.nav[1].disabled = not end
        self.nav[2].disabled = self.page_number == end
        self.catalogue_cards.clear_widgets()
        self.page_label.text = f"Wyniki {len(rows)}   •   Strona {self.page_number + 1}/{end + 1}"
        for title, detail in rows[start:start + PAGE]:
            self.catalogue_cards.add_widget(card(title, detail))
        if not rows:
            self.catalogue_cards.add_widget(card("Brak wyników", "Zmień układ lub wpisz inną nazwę."
                if self.index.path.exists() else "Wybierz Indeks X65 • ZIP/GZ."))

    def show_catalogue_status(self, *_):
        description = self.library.describe(self.offline_report, self.offline_synthetic)
        scroll = ScrollView(do_scroll_x=False)
        contents = card_list()
        if self.index.path.exists():
            try:
                counts = self.index.counts()
                layouts, variants, plans = self.index.coverage()
                contents.add_widget(card("Indeks w telefonie • dane offline",
                    f"{counts['profiles']} wariantów • {counts['parameters']} parametrów • "
                    f"{counts['faults']} rekordów usterek • {counts['requests']} zapytań\n"
                    f"{layouts} parametrów z układem bitów • {variants} wariantów z układami • "
                    f"{plans} zdefiniowanych planów dekodowania"))
                for addr, (profiles, fields, faults) in breakdown(self.index).items():
                    contents.add_widget(card(SYSTEMS.get(addr, addr) + " • " + addr,
                        f"Warianty {profiles}   •   Pola {fields}   •   DTC {faults}"))
            except sqlite3.Error:
                contents.add_widget(card("Indeks X65", "Indeks niedostępny"))
        else:
            contents.add_widget(card("Indeks X65", self.index_error or "Wybierz import indeksu albo ZIP DDT"))
        def history(*_):
            pane = ScrollView(do_scroll_x=False)
            pane.add_widget(card("Dane z audytu i osobnych importów", description))
            Popup(title="Historia baz • offline", content=pane, size_hint=(.96, .93)).open()
        self.row(contents, (("Pokaż audyt historyczny i osobne importy", history),))
        if self.index.path.exists() and self.offline_report and not self.offline_synthetic:
            try:
                labels = dict(self.index.profiles())
                for module in self.offline_report["modules"]:
                    for record in module["records"]:
                        identity = (record.get("identity") or {}).get("ddt")
                        if record["scan_state"] not in ("complete", "partial") or not identity:
                            continue
                        matches = self.index.candidates(identity)
                        if len(matches) == 1:
                            detail = labels[matches[0]] + " • kandydat zgodny z czterema polami DDT"
                        else:
                            detail = f"{len(matches)} kandydatów • brak jednoznacznego dopasowania"
                        module_id = module["module_id"]
                        contents.add_widget(card(MODULE_LABELS.get(module_id, module_id), detail))
            except sqlite3.Error:
                contents.add_widget(card("Indeks X65", "Indeks niedostępny"))
        scroll.add_widget(contents)
        Popup(title="Stan baz", content=scroll, size_hint=(.96, .93)).open()

    def pick_index(self, *_):
        def read(uri):
            if not self.prepare_bridge():
                return

            def install():
                contents = base64.b64decode(str(self.bridge.readDocument(uri)), validate=True)
                return import_index(self.index, contents)

            def done(counts):
                self.set_status(f"Indeks lokalny • {counts['profiles']} warianty")
                self.refresh_catalogue()
            self.work(install, done)
        self.choose_document(read)

    def pick_ddt_zip(self, *_):
        def read(uri):
            if not self.prepare_bridge():
                return

            def install():
                from tempfile import TemporaryDirectory
                with TemporaryDirectory(dir=self.directory) as work:
                    archive = str(Path(work) / "ddt.zip")
                    self.bridge.copyDatabase(uri, archive)
                    return self.index.install_ddt_zip(archive)

            def done(counts):
                self.set_status(f"Indeks lokalny • {counts['profiles']} wariantów • "
                                f"{counts['parameters']} parametrów")
                self.refresh_catalogue()
            self.work(install, done)
        self.choose_document(read)

    def open_decoder(self, *_):
        if not self.index.path.exists():
            self.set_status("Zaimportuj indeks X65")
            return
        try:
            profiles = {f"{label} [{digest[:8]}]": digest for digest, label in self.index.profiles()}
        except sqlite3.Error:
            self.set_status("Nie można odczytać indeksu X65")
            return
        panel = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(6))
        profile = Spinner(text="Wybierz wariant z katalogu", values=tuple(profiles),
                          size_hint_y=None, height=dp(44))
        command = TextInput(hint_text="Zapisane żądanie HEX", multiline=False,
                            size_hint_y=None, height=dp(42))
        payload = TextInput(hint_text="Zapisana odpowiedź HEX bez nagłówka", multiline=True,
                            size_hint_y=None, height=dp(72))
        for widget in (profile, command, payload):
            panel.add_widget(widget)
        results = card_list()
        scroll = ScrollView(do_scroll_x=False)
        scroll.add_widget(results)
        panel.add_widget(scroll)
        popup = Popup(title="Zapisana odpowiedź • offline", content=panel, size_hint=(.96, .93))

        def decode(*_):
            results.clear_widgets()
            try:
                rows = self.index.decode(profiles[profile.text], command.text, payload.text)
            except KeyError:
                results.add_widget(card("Wybierz wariant", "Wybór dotyczy definicji katalogowej."))
            except (ValueError, sqlite3.Error) as exc:
                results.add_widget(card("Wynik nieustalony", str(exc)))
            else:
                for row in rows:
                    value = "Stan nieopisany" if row["value"] is None else str(row["value"])
                    detail = value + (" " + row["unit"] if row["unit"] else "")
                    results.add_widget(card(bilingual(row["name"]), detail + " • zapis offline, wariant niepotwierdzony"))
            scroll.scroll_y = 1

        self.row(panel, (("Dekoduj", decode), ("Zamknij", popup.dismiss)))
        popup.open()

    def start_live(self):
        if self.live_event is not None:
            return

        target = self.live_target
        def discover():
            if target:
                values = self.renault_live_values(target)
                command = target[2]
                return {name: (command, bilingual(name), unit) for name, (_, unit) in values.items()}
            commands = ("ATRV", *(cmd for cmd in self.console.available_parameters() if cmd in PARAMETERS))
            return {cmd: COMMANDS[cmd] for cmd in commands}

        def ready(labels):
            if not labels:
                self.set_status("Brak wartości liczbowych w potwierdzonej definicji Renault")
                return
            self.live_labels = labels
            commands = tuple(labels)
            self.available_live = commands
            self.live_pinned[:] = [cmd for cmd in self.live_pinned if cmd in commands]
            self.live_select.values = tuple(labels[cmd][1] for cmd in commands)
            if self.live_select.text not in self.live_select.values:
                default = "010C" if "010C" in commands else commands[0]
                self.live_select.text = labels[default][1]
            if self.measurements is None:
                self.measurements = LiveMeasurements(labels if target else None)
            self.live_cursor = 0
            self.live_period = self.console.profile.minimum_poll_seconds
            self.live_next = monotonic()
            self.live_event = Clock.schedule_interval(self.poll_live, 0.1)
            source = MODULE_LABELS[target[0]] if target else self.console.profile.name
            self.set_status("Pomiary z adaptera • " + source)
        self.work(discover, ready, self.connection_lost)

    def renault_live_values(self, target):
        module, profile, command = target
        row, = self.renault.scan("parameter", target=module, command=command, expected_profile=profile)
        values = {}
        seen = set()
        for field in row["values"]:
            name, value = field["name"], field["value"]
            if isinstance(value, str) and "raw" in field and not field.get("enumerated"):
                try:
                    value = float(value)
                except ValueError:
                    continue
            if name in seen:
                values.pop(name, None)
            elif type(value) in (int, float) and isfinite(value):
                values[name] = (value, field["unit"] or "")
            seen.add(name)
        return values

    def poll_live(self, *_):
        now = monotonic()
        if self.busy or now < self.live_next:
            return
        commands = self.live_commands()
        if not commands:
            return
        command = commands[self.live_cursor % len(commands)]
        self.live_cursor += 1

        target = self.live_target
        def sample():
            if target:
                results = self.renault_live_values(target)
                return {name: results[name][0] for name in commands if name in results
                        and results[name][1] == self.live_labels[name][2]}
            return {command: self.console.sample(command)}

        def done(values):
            if self.live_event is None:
                return
            finished = monotonic()
            self.live_period = self.measurements.poll_delay(
                self.console.profile.minimum_poll_seconds, self.live_period, finished - now,
                any(value is not None for value in values.values()))
            self.live_next = finished + max(self.live_period, 4.0 if target else 0)
            for name in commands if target else (command,):
                value = values.get(name)
                self.live_last[name] = value
                if value is not None:
                    self.measurements.add(name, value, finished)
            self.show_measurements()
        self.work(sample, done, self.connection_lost, quiet=True)

    def selected_parameter(self):
        return next((cmd for cmd in self.available_live
                     if self.live_labels[cmd][1] == self.live_select.text), None)

    def live_commands(self):
        return tuple(dict.fromkeys(cmd for cmd in
                                   (self.selected_parameter(), *self.live_pinned) if cmd))

    def pin_live(self, *_):
        command = self.selected_parameter()
        if command is None:
            return
        if command in self.live_pinned:
            self.live_pinned.remove(command)
        elif len(self.live_pinned) < 3:
            self.live_pinned.append(command)
        else:
            self.set_status("Możesz przypiąć maksymalnie trzy parametry")
            return
        self.switch_live_parameter()

    def switch_live_parameter(self, *_):
        button = getattr(self, "pin_button", None)
        if button is not None:
            pinned = self.selected_parameter() in self.live_pinned
            button.text = "Odepnij parametr" if pinned else "Przypnij parametr"
        if self.measurements:
            self.show_measurements()

    def show_measurements(self):
        lines = []
        self.measurement_card.clear_widgets()
        for command in self.live_commands():
            _, label, unit = self.live_labels[command]
            stats = self.measurements.statistics.get(command)
            value = self.live_last.get(command)
            display = f"{value:g} {unit}" if value is not None else "brak bieżącej wartości"
            if stats:
                low, high, total, count = stats
                display += f"\nMin {low:g} • Maks {high:g} • Średnia {total/count:g} {unit}"
            lines.append(f"{label}\n{display}")
            self.measurement_card.add_widget(card(label, display))
        self.output.text = "\n\n".join(lines)
        self.draw_graph()

    def draw_graph(self, *_):
        if not hasattr(self, "graph"):
            return
        graph = self.graph
        graph.canvas.clear()
        if not self.measurements or self.mode != "live" or not self.measurements.samples:
            return
        commands = self.live_commands()
        if not commands:
            return
        x, y = graph.pos
        width, height = graph.size
        end = self.measurements.samples[-1][0]
        start = max(0, end - 120)
        band = height / len(commands)
        colors = ((.28, .82, .72), (.99, .70, .29), (.44, .68, 1), (.90, .61, .85))
        timelines = self.measurements.timelines(commands, start)
        with graph.canvas:
            for index, (command, color) in enumerate(zip(commands, colors)):
                bottom = y + height - (index + 1) * band
                Color(.25, .34, .44, 1)
                Line(points=(x, bottom, x + width, bottom), width=1)
                samples = timelines[command]
                if not samples:
                    continue
                low = min(value for _, value in samples)
                high = max(value for _, value in samples)
                points = [coordinate for elapsed, value in samples
                          for coordinate in (
                              x + (elapsed - start) / max(end - start, .001) * width,
                              bottom + band * (.12 + .76 * ((value - low) / (high - low)
                                                            if high > low else .5)))]
                Color(*color, 1)
                if len(points) > 2:
                    Line(points=points, width=1.5)
                Line(circle=(*points[-2:], 2.5), width=1.2)

    def pause_live(self):
        if self.live_event is not None:
            self.live_event.cancel()
            self.live_event = None

    def toggle_live(self, *_):
        if self.live_event is not None:
            self.pause_live()
            self.set_status("Pomiary wstrzymane")
        elif not self.busy and self.console.transport is not None:
            self.start_live()

    def new_measurements(self, *_):
        if not self.busy:
            self.measurements = LiveMeasurements(self.live_labels if self.live_target else None)
            self.live_last.clear()
            self.output.text = "Nowa sesja pomiarowa"
            self.measurement_card.clear_widgets()
            self.measurement_card.add_widget(card("Parametry na żywo", "Oczekuje na próbkę"))
            self.draw_graph()

    def current_report(self):
        if self.mode == "live":
            if self.measurements and self.measurements.samples:
                return diagnostic_report(self.TITLES["live"], self.output.text,
                                         self.console.protocol, self.measurements)
            return None
        if self.last_report is not None and self.last_report["title"] == self.TITLES[self.mode]:
            return self.last_report
        return None

    def save_current(self, *_):
        report = self.current_report()
        if self.busy or report is None:
            self.set_status("Brak zakończonego odczytu do zapisania")
            return
        try:
            save_report(self.directory, report)
        except OSError:
            self.set_status("Nie udało się zapisać sesji")
        else:
            self.set_status("Sesja zapisana w historii diagnostyki")

    def choose_export(self, *_):
        report = self.current_report()
        if self.busy or report is None:
            self.set_status("Brak ukończonego odczytu do eksportu")
            return
        if platform != "android":
            self.set_status("Eksport do wybranego pliku jest dostępny na Androidzie")
            return
        self.pause_live()
        box = BoxLayout(orientation="vertical", padding=dp(10))
        picker = Popup(title="Format raportu", content=box, size_hint=(0.8, 0.35))
        def export(format):
            picker.dismiss()
            encoded = base64.b64encode(export_report(report, format).encode("utf-8")).decode("ascii")

            def write(uri):
                if self.prepare_bridge():
                    self.work(lambda: self.bridge.writeDocument(uri, encoded),
                              lambda _: self.set_status("Raport wyeksportowany"))

            self.choose_document(write, "MAT-OBD2-raport." + format,
                                 {"csv": "text/csv", "json": "application/json", "txt": "text/plain"}[format])
        self.row(box, tuple((ext.upper(), lambda _, fmt=ext: export(fmt)) for ext in ("csv", "json", "txt")))
        picker.open()

    def execute(self, *_):
        if self.busy:
            return
        if self.mode != "console" or self.console.transport is None:
            self.set_status("Brak połączenia z adapterem")
            return
        try:
            command = normalize(self.entry.text)
            target = self.selected_renault_module()
            if target:
                if command not in target["plans"]:
                    raise ValueError("Polecenie spoza planów odczytu tego sterownika")

                def decoded(rows):
                    self.output.text = renault_summary(rows) + "\n\n" + "\n".join(
                        "> " + frame["request"] + "\n" + frame["response"].strip()
                        for frame in self.renault.frames)
                    self.set_status(command + " • bieżąca sesja Renault")
                self.work(lambda: self.renault.scan("parameter", target=target["module"], command=command,
                                                    expected_profile=target["profile"]),
                          decoded, self.connection_lost)
                return
            if command not in COMMANDS:
                raise ValueError("Polecenie spoza katalogu OBD2. Wybierz wcześniej zeskanowany sterownik Renault.")
        except ValueError as exc:
            self.set_status(str(exc))
            return

        def done(row):
            self.output.text = self.console.export()
            self.output.cursor = (0, len(self.output.text.splitlines()) - 1)
            self.set_status(row[0] + (" • ECU odpowiada" if self.console.ecu_responds else " • odpowiedź adaptera"))
        self.work(lambda: self.console.execute(command), done, self.connection_lost)

    def selected_renault_module(self):
        return next((row for module, row in self.detected_modules.items()
                     if MODULE_LABELS[module] == self.console_target.text), None)

    def refresh(self, *_):
        self.choices.clear_widgets()
        target = self.selected_renault_module()
        if target:
            try:
                plans = self.index.read_plans(target["profile"], self.entry.text)
            except sqlite3.Error:
                self.set_status("Nie można odczytać indeksu X65")
                return
            for code, name in (plan for plan in plans if plan[0] in target["plans"]):
                button = Button(text=code + "  " + name, size_hint_y=None, height=dp(40))
                button.bind(on_release=lambda _button, c=code: setattr(self.entry, "text", c))
                self.choices.add_widget(button)
            return
        for code, label, _unit in self.console.suggestions(self.entry.text):
            mark = "* " if code in self.console.favorites else ""
            button = Button(text=mark + code + "  " + label, size_hint_y=None, height=dp(40))
            button.bind(on_release=lambda _button, c=code: setattr(self.entry, "text", c))
            self.choices.add_widget(button)
        if self.index.path.exists():
            try:
                for name, profile, command in self.index.search("requests", self.entry.text, limit=15):
                    if command.startswith(("21", "22")):
                        self.choices.add_widget(card(command + " • " + name, profile + " • definicja offline"))
            except sqlite3.Error:
                self.set_status("Nie można odczytać indeksu X65")
        for name, digest in self.library.search(self.entry.text, limit=15):
            self.choices.add_widget(Label(text="DDT • " + name + " [" + digest[:8] + "]",
                                          size_hint_y=None, height=dp(42),
                                          shorten=True, shorten_from="right"))

        for name, digest, metadata in self.library.search_parameters(self.entry.text, limit=30):
            details = ", ".join(f"{key}={value}" for key, value in metadata.items())
            self.choices.add_widget(Label(
                text="DDT offline • " + name + " [" + digest[:8] + "]" +
                     (" • " + details if details else ""),
                size_hint_y=None, height=dp(42), shorten=True, shorten_from="right"))

    def favorite(self, *_):
        if self.busy:
            return
        try:
            self.console.toggle_favorite(self.entry.text)
            self.preferences["favorites"] = sorted(self.console.favorites)
            self.save_preferences()
            self.refresh()
        except ValueError as exc:
            self.set_status(str(exc))

    def copy_log(self, *_):
        if not self.busy:
            text = self.output.text if self.selected_renault_module() else self.console.export()
            Clipboard.copy((self.last_error + '\n' if self.last_error else '') + text)
            self.set_status("Skopiowano log")

    def export_log(self, *_):
        if self.busy:
            return
        if not self.console.trace_started:
            self.set_status("Brak zapisanej komunikacji w tej sesji")
            return
        if not self.prepare_bridge():
            return

        def write(uri):
            def done(_):
                notice = " • zapis sesji zawiera luki" if self.console.trace_error else ""
                self.set_status("Log komunikacji wyeksportowany" + notice)
            self.work(lambda: self.bridge.exportCommunicationLog(uri, str(self.console.trace_path)), done)

        self.choose_document(write, "MAT-OBD2-komunikacja.txt", "text/plain")

    def pick_definition(self, *_):
        def read(uri):
            if not self.prepare_bridge():
                return

            def loaded(_):
                self.set_status("Definicja zapisana lokalnie")
                self.refresh_catalogue()

            self.work(lambda: self.library.import_file(base64.b64decode(
                str(self.bridge.readDocument(uri)), validate=True)), loaded)

        self.choose_document(read)

    def pick_pyren_log(self, *_):
        def read(uri):
            if not self.prepare_bridge():
                return

            def parse():
                payload = base64.b64decode(str(self.bridge.readDocument(uri)), validate=True)
                return imported_identity_text(audit_log(payload.decode("utf-8-sig")))

            def done(text):
                self.catalogue_cards.clear_widgets()
                self.catalogue_cards.add_widget(card("Zapisana identyfikacja PyRen", text))
                self.set_status("Analiza logu offline")

            self.work(parse, done)

        self.choose_document(read)

    def choose_document(self, action, filename=None, mime="*/*"):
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
            if status == -1 and data is not None and data.getData() is not None:
                uri = str(data.getData().toString())
                Clock.schedule_once(lambda _: action(uri), 0)

        def cancel_picker():
            activity.unbind(on_activity_result=result)
            self.file_callback = None
            self.set_status("Nie można otworzyć wyboru pliku")

        @run_on_ui_thread
        def launch():
            try:
                Intent = autoclass("android.content.Intent")
                intent = Intent(Intent.ACTION_CREATE_DOCUMENT if filename else Intent.ACTION_OPEN_DOCUMENT)
                intent.addCategory(Intent.CATEGORY_OPENABLE)
                intent.setType(mime)
                if filename:
                    intent.putExtra(Intent.EXTRA_TITLE, filename)
                autoclass("org.kivy.android.PythonActivity").mActivity.startActivityForResult(intent, code)
            except Exception:
                Clock.schedule_once(lambda _: cancel_picker(), 0)

        self.file_callback = result
        activity.bind(on_activity_result=result)
        launch()

    def close(self, *_):
        if self.busy or self.file_callback is not None:
            self.set_status("Poczekaj na zakończenie operacji")
            return
        if self.mode == "definitions":
            self.catalogue_ticket = object()
            self.cached_data = None
            self.cached_table = None
            self.catalogue_rows = []
        self.pause_live()
        self.pending_action = None
        self.reconnecting = False
        if self.reconnect_event is not None:
            self.reconnect_event.cancel()
        self.visible = False
        self.popup.dismiss()

    def stop(self):
        self.pause_live()
        if self.bridge is not None:
            Thread(target=self.bridge.close, daemon=True).start()
