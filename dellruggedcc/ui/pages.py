"""All pages of the control center."""

from __future__ import annotations

import shutil
import subprocess

from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QMessageBox, QProgressBar, QPushButton, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import __version__, actions, battery, bios, buttons, lights, radios, stealth, thermal, updater
from .common import DebouncedSlider, Page, run_bg


def _fmt_minutes(minutes: int | None) -> str:
    return "–" if minutes is None else f"{minutes // 60} h {minutes % 60:02d} min"


def _fmt(value, unit: str, digits: int = 1) -> str:
    return "–" if value is None else f"{value:.{digits}f} {unit}"


def _table(headers: list[str]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().hide()
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    t.setAlternatingRowColors(True)
    return t


def _fill(table: QTableWidget, rows: list[list[str]]) -> None:
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            item = table.item(r, c)
            if item is None:
                table.setItem(r, c, QTableWidgetItem(text))
            elif item.text() != text:
                item.setText(text)


# --- Overview ----------------------------------------------------------------


class OverviewPage(Page):
    title, icon = "Overview", "go-home"

    def build(self):
        form = self.card("This device")
        for key, value in thermal.system_info().items():
            form.addRow(key + ":", QLabel(value))

        self.power = self.card("Power")
        self.source = QLabel()
        self.power.addRow("Power source:", self.source)
        self.bars: dict[str, QProgressBar] = {}

        quick = self.card("Quick controls")
        self.stealth_btn = QPushButton()
        self.stealth_btn.setCheckable(True)
        self.stealth_btn.clicked.connect(self._toggle_stealth)
        quick.addRow("Stealth mode:", self.stealth_btn)
        self.profile = QLabel()
        quick.addRow("Thermal profile:", self.profile)
        self.radio_summary = QLabel()
        quick.addRow("Radios:", self.radio_summary)

        upd = self.card("Updates")
        commit = updater.installed_commit()
        upd.addRow("Installed:", QLabel(f"{__version__} ({commit[:7]})" if commit else __version__))
        self.update_status = QLabel("Not checked yet.")
        self.update_status.setWordWrap(True)
        upd.addRow("Status:", self.update_status)
        self.update_btn = QPushButton("Check for updates")
        self.update_btn.clicked.connect(self._update_clicked)
        upd.addRow(self.update_btn)
        self.pending: updater.Status | None = None

    def _update_clicked(self):
        self.update_btn.setEnabled(False)
        if self.pending is None:
            self.update_status.setText("Checking GitHub…")
            run_bg(updater.check, self._checked, self._update_failed)
            return
        answer = QMessageBox.question(
            self, "Install update",
            f"{self.pending.summary}\n\nDownload it from {updater.REPO_URL} and install it now? "
            "You will be asked for your password.")
        if answer != QMessageBox.Yes:
            self.update_btn.setEnabled(True)
            return
        self.update_status.setText("Downloading and installing. This can take a minute…")
        run_bg(lambda: updater.update(self.pending), self._updated, self._update_failed)

    def _checked(self, status: updater.Status):
        self.update_btn.setEnabled(True)
        self.update_status.setText(status.summary)
        if status.from_checkout and status.update_available:
            self.update_status.setText(status.summary + " This copy runs from a git checkout, so update it with git pull.")
        elif status.update_available:
            self.pending = status
            self.update_btn.setText("Update now")

    def _updated(self, commit: str):
        self.pending = None
        self.update_status.setText(f"Updated to {commit[:7]}. Restart the app to use the new version.")
        self.update_btn.setText("Check for updates")
        self.update_btn.setEnabled(True)
        if QMessageBox.question(self, "Update installed", "The update is installed. Restart the app now?") == QMessageBox.Yes:
            cmd = updater.restart_command()
            QProcess.startDetached(cmd[0], cmd[1:])
            self.win.close()

    def _update_failed(self, message: str):
        self.update_btn.setEnabled(True)
        self.update_status.setText(message)

    def _toggle_stealth(self):
        self.win.do(stealth.toggle, "Stealth mode")

    def refresh(self):
        ac = battery.ac_online()
        usb = any(on for _, on in battery.usb_c_sources())
        self.source.setText("AC adapter" if ac else "USB-C power" if usb else "Battery" if ac is not None else "Unknown")
        for bat in battery.batteries():
            bar = self.bars.get(bat.name)
            if bar is None:
                bar = self.bars[bat.name] = QProgressBar()
                self.power.addRow(bat.name + ":", bar)
            bar.setValue(bat.capacity or 0)
            bar.setFormat(f"%p%  {bat.status}" if bat.present else "Not inserted")
        active = stealth.is_active()
        self.stealth_btn.setChecked(active)
        self.stealth_btn.setText("On (tap to restore)" if active else "Off (tap to go dark)")
        _, current = thermal.profiles()
        self.profile.setText(thermal.PROFILE_LABELS.get(current, current or "Not available"))
        parts = []
        for rtype, group in radios.by_type().items():
            state = "blocked by hardware" if any(r.hard for r in group) else "off" if all(r.soft for r in group) else "on"
            parts.append(f"{radios.TYPE_LABELS.get(rtype, rtype)} {state}")
        self.radio_summary.setText(", ".join(parts) or "No radios found")


# --- Battery -----------------------------------------------------------------


class BatteryPage(Page):
    title, icon = "Batteries", "battery"
    FIELDS = ["Status", "Charge", "Health", "Power draw", "Time left", "Voltage", "Cycles",
              "Temperature", "Model"]

    def build(self):
        self.names: list[str] = []
        self.holder = QVBoxLayout()
        self.lay.addLayout(self.holder)
        self._rebuild()

    def _rebuild(self):
        while self.holder.count():
            w = self.holder.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.names = battery.battery_names()
        self.cards: dict[str, dict] = {}
        self.charge: dict[str, dict] = {}
        outer = self.lay
        self.lay = self.holder  # make card() add into the rebuildable area
        if not self.names:
            self.card("Batteries", form=False).addWidget(self.note("No batteries were found."))
        for name in self.names:
            form = self.card(f"Battery {name}")
            bar = QProgressBar()
            form.addRow(bar)
            labels = {f: QLabel() for f in self.FIELDS}
            for f, label in labels.items():
                form.addRow(f + ":", label)
            self.cards[name] = {"bar": bar, **labels}
        for name in self.names:
            modes, _ = battery.charge_modes(name)
            limits = battery.thresholds(name)
            if not modes and limits is None:
                continue
            form = self.card(f"Charging: {name}")
            ui: dict = {}
            if modes:
                ui["mode"] = combo = QComboBox()
                for m in modes:
                    combo.addItem(battery.CHARGE_MODE_LABELS.get(m, m), m)
                combo.activated.connect(lambda _i, n=name: self._set_mode(n))
                form.addRow("Charge mode:", combo)
            if limits is not None:
                ui["start"], ui["end"] = QSpinBox(), QSpinBox()
                ui["start"].setRange(battery.START_MIN, battery.START_MAX)
                ui["end"].setRange(battery.END_MIN, battery.END_MAX)
                for spin in (ui["start"], ui["end"]):
                    spin.setSuffix(" %")
                ui["start"].setValue(limits[0])
                ui["end"].setValue(limits[1])
                ui["apply"] = QPushButton("Apply limits")
                ui["apply"].clicked.connect(lambda _c=False, n=name: self._set_limits(n))
                form.addRow("Start charging below:", ui["start"])
                form.addRow("Stop charging at:", ui["end"])
                form.addRow(ui["apply"])
                form.addRow(self.note(
                    "Limits apply in Custom mode. Dell firmware needs the start limit to be at "
                    "least 5 points below the stop limit."))
            self.charge[name] = ui
        if self.names and not self.charge:
            lay = self.card("Charging", form=False)
            lay.addWidget(self.note(
                "The kernel does not expose charge modes for these batteries. "
                "They may still be configurable as BIOS settings."))
            lay.addWidget(self.bios_button("batt|charge"))
        self.lay = outer

    def _set_mode(self, name):
        mode = self.charge[name]["mode"].currentData()
        self.win.do(lambda: battery.set_charge_mode(name, mode), f"Charge mode for {name}")

    def _set_limits(self, name):
        ui = self.charge[name]
        start, end = battery.clamp_thresholds(ui["start"].value(), ui["end"].value())
        ui["start"].setValue(start)
        ui["end"].setValue(end)

        def apply():
            modes, current = battery.charge_modes(name)
            if "Custom" in modes and current != "Custom":
                battery.set_charge_mode(name, "Custom")
            battery.set_thresholds(name, start, end)

        self.win.do(apply, f"Charge limits for {name}")

    def refresh(self):
        if battery.battery_names() != self.names:
            self._rebuild()
        for name in self.names:
            bat, ui = battery.read_battery(name), self.cards[name]
            ui["bar"].setValue(bat.capacity or 0)
            ui["bar"].setFormat("%p%" if bat.present else "Not inserted")
            energy = "–" if bat.energy_now is None else f"{bat.energy_now:.1f} of {bat.energy_full or 0:.1f} Wh"
            health = "–" if bat.health is None else f"{bat.health} % of design ({bat.energy_design:.1f} Wh)"
            values = [bat.status if bat.present else "Not inserted", energy, health, _fmt(bat.power, "W"),
                      _fmt_minutes(bat.minutes_left), _fmt(bat.voltage, "V", 2),
                      "–" if bat.cycles is None else str(bat.cycles), _fmt(bat.temp, "°C"),
                      " ".join(x for x in (bat.manufacturer, bat.model) if x) or "–"]
            for field, value in zip(self.FIELDS, values):
                ui[field].setText(value)
            charge = self.charge.get(name, {})
            if "mode" in charge and not charge["mode"].view().isVisible():
                _, current = battery.charge_modes(name)
                idx = charge["mode"].findData(current)
                if idx >= 0:
                    charge["mode"].setCurrentIndex(idx)


# --- Keyboard and stealth ----------------------------------------------------


class KeyboardPage(Page):
    title, icon = "Keyboard & Stealth", "input-keyboard"
    TIMEOUTS = ["5s", "10s", "15s", "30s", "1m", "5m", "15m"]

    def build(self):
        self.kbd = lights.keyboard()
        form = self.card("Keyboard backlight")
        if self.kbd:
            self.slider = DebouncedSlider(0, max(1, self.kbd.max()))
            self.slider.setTickPosition(DebouncedSlider.TicksBelow)
            self.slider.setPageStep(1)
            self.slider.settled.connect(lambda v: self.win.do(lambda: self.kbd.set(v), "Keyboard backlight"))
            form.addRow("Brightness:", self.slider)
            self.timeout = None
            if lights.kbd_timeout() is not None:
                self.timeout = QComboBox()
                self.timeout.addItems(self.TIMEOUTS)
                self.timeout.activated.connect(self._set_timeout)
                form.addRow("Turn off when idle for:", self.timeout)
        else:
            form.addRow(self.note(
                "No keyboard backlight was found. It appears when a backlit keyboard is attached."))

        opts = stealth.load_options()
        s = self.card("Stealth mode")
        s.addRow(self.note("Goes dark and silent with one tap, and puts everything back afterwards."))
        self.opt = {
            "display": QCheckBox("Dim the screen"),
            "keyboard": QCheckBox("Turn off the keyboard backlight"),
            "audio": QCheckBox("Mute sound"),
            "radios": QCheckBox("Turn off all radios"),
        }
        for key, box in self.opt.items():
            box.setChecked(bool(opts.get(key)))
            box.toggled.connect(self._save_options)
            s.addRow(box)
        self.dim_to = QSpinBox()
        self.dim_to.setRange(1, 50)
        self.dim_to.setSuffix(" %")
        self.dim_to.setValue(int(opts.get("display_percent", 3)))
        self.dim_to.valueChanged.connect(self._save_options)
        s.addRow("Dim screen to:", self.dim_to)
        self.toggle = QPushButton()
        self.toggle.setCheckable(True)
        self.toggle.setMinimumHeight(52)
        self.toggle.clicked.connect(self._toggle)
        s.addRow(self.toggle)
        s.addRow(self.bios_button("stealth|backlight|keyboard|illumin"))

    def _set_timeout(self):
        value = self.timeout.currentText()
        self.win.do(lambda: lights.set_kbd_timeout(value), "Keyboard backlight timeout")

    def _save_options(self):
        opts = {k: b.isChecked() for k, b in self.opt.items()}
        opts["display_percent"] = self.dim_to.value()
        stealth.save_options(opts)

    def _toggle(self):
        def flip():
            problems = stealth.disable() if stealth.is_active() else stealth.enable()
            if problems:
                raise RuntimeError("Some parts could not be changed:\n" + "\n".join(problems))

        self.win.do(flip, "Stealth mode")

    def refresh(self):
        if self.kbd:
            self.slider.show_value(self.kbd.brightness())
            if self.timeout and not self.timeout.view().isVisible():
                current = lights.kbd_timeout() or ""
                if self.timeout.findText(current) < 0:
                    self.timeout.addItem(current)
                self.timeout.setCurrentText(current)
        active = stealth.is_active()
        self.toggle.setChecked(active)
        self.toggle.setText("Stealth mode is ON. Tap to restore." if active else "Enter stealth mode")
        for box in (*self.opt.values(), self.dim_to):
            box.setEnabled(not active)


# --- Display -----------------------------------------------------------------


class DisplayPage(Page):
    title, icon = "Display & Touch", "video-display"

    def build(self):
        self.disp = lights.display()
        form = self.card("Screen brightness")
        if self.disp:
            self.slider = DebouncedSlider(1, 100)
            self.value = QLabel()
            self.slider.valueChanged.connect(lambda v: self.value.setText(f"{v} %"))
            self.slider.settled.connect(
                lambda v: self.win.do(lambda: self.disp.set_percent(v), "Screen brightness"))
            form.addRow("Brightness:", self.slider)
            form.addRow("", self.value)
        else:
            form.addRow(self.note("No controllable backlight was found."))

        touch = self.card("Touch mode (finger, glove, stylus)", form=False)
        touch.addWidget(self.note(
            "Linux has no driver interface for switching the touchscreen between finger, glove "
            "and stylus sensitivity, so this cannot be changed live the way it can on Windows. "
            "If your BIOS offers a touch setting, it will show up here:"))
        touch.addWidget(self.bios_button("touch|glove|stylus|digitizer"))

    def refresh(self):
        if self.disp:
            pct = max(1, self.disp.percent())
            self.slider.show_value(pct)
            if not self.slider.busy():
                self.value.setText(f"{pct} %")


# --- Thermal -----------------------------------------------------------------


class ThermalPage(Page):
    title, icon = "Thermal & Fans", "temperature-normal"

    def build(self):
        choices, _ = thermal.profiles()
        form = self.card("Thermal profile")
        self.combo = None
        if choices:
            self.combo = QComboBox()
            for c in choices:
                self.combo.addItem(thermal.PROFILE_LABELS.get(c, c), c)
            self.combo.activated.connect(self._set)
            form.addRow("Profile:", self.combo)
            form.addRow(self.note(
                "Cool keeps the case cooler, Quiet keeps the fan slower, Ultra performance allows "
                "more heat and fan noise. Your desktop's power profile switcher can also change this."))
        else:
            form.addRow(self.note("The kernel does not expose thermal profiles on this machine."))
        form.addRow(self.bios_button("thermal|fan"))
        self.table = _table(["Sensor", "Reading"])
        self.card("Fans and temperatures", form=False).addWidget(self.table)
        self.table.setMinimumHeight(300)

    def _set(self):
        name = self.combo.currentData()
        self.win.do(lambda: thermal.set_profile(name), "Thermal profile")

    def refresh(self):
        if self.combo and not self.combo.view().isVisible():
            idx = self.combo.findData(thermal.profiles()[1])
            if idx >= 0:
                self.combo.setCurrentIndex(idx)
        readings = sorted(thermal.sensors(), key=lambda r: (r.kind != "fan", r.chip, r.label))
        _fill(self.table, [[f"{r.label} ({r.chip})", r.text] for r in readings])


# --- Radios ------------------------------------------------------------------


class RadiosPage(Page):
    title, icon = "Radios", "network-wireless"

    def build(self):
        form = self.card("Wireless radios")
        self.rows: dict[str, tuple[QCheckBox, QLabel]] = {}
        types = radios.MAIN_TYPES + [t for t in radios.by_type() if t not in radios.MAIN_TYPES]
        for rtype in types:
            box = QCheckBox("On")
            box.clicked.connect(lambda checked, t=rtype: self.win.do(
                lambda: radios.set_type_blocked(t, not checked), radios.TYPE_LABELS.get(t, t)))
            detail = QLabel()
            detail.setEnabled(False)
            row = QHBoxLayout()
            row.addWidget(box)
            row.addWidget(detail, 1)
            form.addRow(radios.TYPE_LABELS.get(rtype, rtype) + ":", row)
            self.rows[rtype] = (box, detail)
        self.airplane = QPushButton()
        self.airplane.clicked.connect(lambda: self.win.do(
            lambda: radios.set_all_blocked(not radios.all_blocked()), "All radios"))
        form.addRow(self.airplane)
        form.addRow(self.note(
            "A radio shown as not exposed has no kill switch in the kernel. GPS on this tablet is "
            "often part of the mobile broadband module and follows its switch, or can be turned "
            "off in the BIOS."))
        form.addRow(self.bios_button("wireless|wlan|wwan|gps|gnss|bluetooth|radio"))

    def refresh(self):
        groups = radios.by_type()
        for rtype, (box, detail) in self.rows.items():
            group = groups.get(rtype, [])
            hard = any(r.hard for r in group)
            box.setEnabled(bool(group) and not hard)
            box.setChecked(bool(group) and not hard and not all(r.soft for r in group))
            detail.setText("Not exposed by the kernel" if not group
                           else "Blocked by a hardware switch or firmware" if hard
                           else ", ".join(r.name for r in group))
        self.airplane.setText("Turn all radios back on" if radios.all_blocked() else "Turn all radios off")
        self.airplane.setEnabled(bool(groups))


# --- Programmable buttons ----------------------------------------------------


class BindingDialog(QDialog):
    def __init__(self, parent, code: int, device: str):
        super().__init__(parent)
        self.setWindowTitle("Assign button")
        form = QFormLayout(self)
        form.addRow("Button:", QLabel(f"{buttons.key_name(code)} on {device}"))
        self.label = QLineEdit(buttons.key_name(code))
        form.addRow("Name:", self.label)
        self.action = QComboBox()
        for name, (label, _) in actions.ACTIONS.items():
            self.action.addItem(label, name)
        self.action.addItem("Run a command…", None)
        form.addRow("When pressed:", self.action)
        self.command = QLineEdit()
        self.command.setPlaceholderText("for example: konsole")
        form.addRow("Command:", self.command)
        self.action.currentIndexChanged.connect(
            lambda: self.command.setEnabled(self.action.currentData() is None))
        self.command.setEnabled(False)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        form.addRow(box)
        self.code = code

    def binding(self) -> dict | None:
        name = self.action.currentData()
        if name is None and not self.command.text().strip():
            return None
        return {"code": self.code, "label": self.label.text().strip() or buttons.key_name(self.code),
                "type": "action" if name else "command", "value": name or self.command.text().strip()}


class ButtonsPage(Page):
    title, icon = "Buttons", "input-gamepad"
    SERVICE = "dellruggedcc-buttons.service"

    def build(self):
        lay = self.card("Programmable buttons", form=False)
        lay.addWidget(self.note(
            "Tap Add, then press P1, P2 or any other hardware button within ten seconds. "
            "Choose what it should do, and the background service takes care of the rest."))
        self.table = _table(["Button", "Key", "Does"])
        self.table.setMinimumHeight(180)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        self.add = QPushButton("Add (press a button)…")
        self.add.clicked.connect(self._detect)
        remove = QPushButton("Remove selected")
        remove.clicked.connect(self._remove)
        row.addWidget(self.add)
        row.addWidget(remove)
        lay.addLayout(row)

        svc = self.card("Background service")
        self.svc_state = QLabel()
        svc.addRow("Status:", self.svc_state)
        self.svc_btn = QPushButton()
        self.svc_btn.clicked.connect(self._toggle_service)
        svc.addRow(self.svc_btn)
        self.devices = self.note("")
        svc.addRow("Listening on:", self.devices)
        svc.addRow(self.bios_button("button|rugged"))
        self._reload()

    def _reload(self):
        self.cfg = buttons.load_config()
        rows = []
        for b in self.cfg["bindings"]:
            does = actions.ACTIONS[b["value"]][0] if b["type"] == "action" and b["value"] in actions.ACTIONS else b["value"]
            rows.append([b.get("label", ""), buttons.key_name(b["code"]), does])
        _fill(self.table, rows)

    def _detect(self):
        self.add.setEnabled(False)
        self.add.setText("Press a hardware button now…")

        def done(result):
            code, device = result
            dialog = BindingDialog(self, code, device)
            if dialog.exec() and (binding := dialog.binding()):
                self.cfg["bindings"] = [b for b in self.cfg["bindings"] if b["code"] != code] + [binding]
                buttons.save_config(self.cfg)
                self._reload()

        def restore():
            self.add.setEnabled(True)
            self.add.setText("Add (press a button)…")

        run_bg(lambda: buttons.detect(10.0, self.cfg.get("devices")),
               lambda r: (restore(), done(r)),
               lambda msg: (restore(), QMessageBox.information(self, "Add button", msg)))

    def _remove(self):
        row = self.table.currentRow()
        if 0 <= row < len(self.cfg["bindings"]):
            del self.cfg["bindings"][row]
            buttons.save_config(self.cfg)
            self._reload()

    def _service_active(self) -> bool | None:
        if not shutil.which("systemctl"):
            return None
        res = subprocess.run(["systemctl", "--user", "is-active", self.SERVICE], capture_output=True, text=True)
        return res.stdout.strip() == "active"

    def _toggle_service(self):
        verb = "disable" if self._service_active() else "enable"

        def run():
            res = subprocess.run(["systemctl", "--user", verb, "--now", self.SERVICE],
                                 capture_output=True, text=True)
            if res.returncode:
                raise RuntimeError(res.stderr.strip() or "systemctl failed")

        self.win.do(run, "Button service")

    def refresh(self):
        active = self._service_active()
        self.svc_state.setText("systemd is not available" if active is None else "Running" if active else "Stopped")
        self.svc_btn.setEnabled(active is not None)
        self.svc_btn.setText("Stop and disable" if active else "Start and enable at login")
        found = buttons.button_devices(self.cfg.get("devices"))
        self.devices.setText(", ".join(n for n, _ in found) or "No Intel HID or Dell WMI button devices found")


# --- Sensors -----------------------------------------------------------------


class SensorsPage(Page):
    title, icon = "Sensors & Health", "utilities-system-monitor"

    def build(self):
        self.health = self.card("System health")
        self.health_labels: dict[str, QLabel] = {}
        self.table = _table(["Chip", "Sensor", "Reading"])
        self.table.setMinimumHeight(360)
        self.card("All sensors", form=False).addWidget(self.table)

    def refresh(self):
        items = dict(thermal.health())
        for bat in battery.batteries():
            if bat.present and bat.health is not None:
                items[f"{bat.name} health"] = f"{bat.health} % of design capacity, {bat.cycles or 0} cycles"
        for key, value in items.items():
            if key not in self.health_labels:
                self.health_labels[key] = QLabel()
                self.health.addRow(key + ":", self.health_labels[key])
            self.health_labels[key].setText(value)
        _fill(self.table, [[r.chip, r.label, r.text] for r in thermal.sensors()])


# --- BIOS --------------------------------------------------------------------


class BiosEditDialog(QDialog):
    def __init__(self, parent, attr: bios.Attribute):
        super().__init__(parent)
        self.attr = attr
        self.setWindowTitle("Change BIOS setting")
        form = QFormLayout(self)
        form.addRow("Setting:", QLabel(f"{attr.display_name or attr.name}  ({attr.name})"))
        form.addRow("Current value:", QLabel(attr.current or "(empty)"))
        if attr.default is not None:
            form.addRow("Factory default:", QLabel(attr.default or "(empty)"))
        if attr.type == "enumeration":
            self.editor = QComboBox()
            self.editor.addItems(attr.possible)
            self.editor.setCurrentText(attr.current or "")
        elif attr.type == "integer":
            self.editor = QSpinBox()
            self.editor.setRange(attr.min_value if attr.min_value is not None else -2**31,
                                 attr.max_value if attr.max_value is not None else 2**31 - 1)
            self.editor.setValue(int(attr.current or 0))
        else:
            self.editor = QLineEdit(attr.current or "")
            if attr.max_length:
                self.editor.setMaxLength(attr.max_length)
        form.addRow("New value:", self.editor)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Ok).setText("Review change…")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        form.addRow(box)

    def value(self) -> str:
        if isinstance(self.editor, QComboBox):
            return self.editor.currentText()
        if isinstance(self.editor, QSpinBox):
            return str(self.editor.value())
        return self.editor.text()


class BiosPage(Page):
    title, icon = "BIOS Settings", "preferences-system"

    def build(self):
        self.state: bios.BiosState | None = None
        lay = self.card("BIOS settings", form=False)
        if not bios.available():
            lay.addWidget(self.note(
                "The kernel's firmware-attributes interface (dell-wmi-sysman) is not available, "
                "so BIOS settings cannot be shown."))
            self.table = None
            return
        lay.addWidget(self.note(
            "These are firmware settings. Nothing is written until you pick a new value and "
            "confirm it, and each write asks for your password. Many changes only take effect "
            "after a reboot."))
        row = QHBoxLayout()
        self.load_btn = QPushButton("Load BIOS settings")
        self.load_btn.clicked.connect(self.load)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter, for example: thermal or touch|glove")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._show)
        row.addWidget(self.load_btn)
        row.addWidget(self.filter, 1)
        lay.addLayout(row)
        self.status = QLabel()
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.table = _table(["Setting", "Name", "Value", "Allowed"])
        self.table.setMinimumHeight(380)
        self.table.doubleClicked.connect(self._edit)
        lay.addWidget(self.table)
        edit = QPushButton("Change selected setting…")
        edit.clicked.connect(self._edit)
        lay.addWidget(edit)

    def show_filter(self, pattern: str):
        if self.table is None:
            return
        self.filter.setText(pattern)
        if self.state is None:
            self.load()

    def load(self):
        def done(state):
            self.state = state
            self.load_btn.setText("Reload")
            self._show()

        self.win.do(bios.load, "Loading BIOS settings", done)

    def _show(self):
        if self.state is None:
            self.status.setText("Settings are not loaded yet. Loading asks for your password because "
                                "the kernel only lets root read BIOS values.")
            return
        self.shown = [a for a in self.state.matching(self.filter.text() or ".")
                      if a.type != "password"]
        self.shown.sort(key=lambda a: a.name.lower())
        _fill(self.table, [[a.display_name or a.name, a.name, a.current if a.current is not None else "",
                            a.constraint] for a in self.shown])
        text = f"{len(self.shown)} of {len(self.state.attributes)} settings shown."
        if self.state.pending_reboot:
            text += "  A reboot is pending to apply earlier changes."
        if not self.shown and self.filter.text():
            text += "  This BIOS has no setting matching that filter."
        self.status.setText(text)

    def _edit(self, *_):
        if self.state is None or not (0 <= self.table.currentRow() < len(self.shown)):
            return
        attr = self.shown[self.table.currentRow()]
        if not attr.editable:
            QMessageBox.information(self, "BIOS setting", "This setting cannot be changed from here.")
            return
        dialog = BiosEditDialog(self, attr)
        if not dialog.exec():
            return
        new = dialog.value()
        if new == (attr.current or ""):
            return
        # The safety gate: an explicit, default-No confirmation before any BIOS write.
        confirm = QMessageBox(self)
        confirm.setIcon(QMessageBox.Warning)
        confirm.setWindowTitle("Confirm BIOS change")
        confirm.setText(f"Write this change to the BIOS?\n\n{attr.display_name or attr.name}\n"
                        f"{attr.current or '(empty)'}  →  {new}")
        confirm.setInformativeText(
            "This changes firmware configuration and stays in effect across reinstalls. "
            "A wrong value can affect how the device boots or behaves. You may need to reboot.")
        write = confirm.addButton("Write to BIOS", QMessageBox.DestructiveRole)
        cancel = confirm.addButton(QMessageBox.Cancel)
        confirm.setDefaultButton(cancel)
        confirm.exec()
        if confirm.clickedButton() is not write:
            return
        password = None
        if self.state.admin_password:
            password, ok = QInputDialog.getText(self, "BIOS admin password",
                                                "This BIOS has an admin password. Enter it to continue:",
                                                QLineEdit.Password)
            if not ok:
                return

        def done(pending):
            attr.current = new
            self.state.pending_reboot = self.state.pending_reboot or bool(pending)
            self._show()

        self.win.do(lambda: bios.set_attribute(attr.name, new, password), f"BIOS: {attr.name}", done)

    def refresh(self):
        if self.table is not None and self.state is None:
            self._show()


ALL = [OverviewPage, BatteryPage, KeyboardPage, DisplayPage, ThermalPage, RadiosPage, ButtonsPage,
       SensorsPage, BiosPage]
