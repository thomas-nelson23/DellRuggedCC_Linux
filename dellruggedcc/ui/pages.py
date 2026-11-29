"""All pages of the control center."""

from __future__ import annotations

import shutil
import subprocess

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QMessageBox, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .. import actions, battery, bios, buttons, lights, radios, stealth, thermal
from . import icons, theme
from .common import Page, run_bg
from .widgets import (BatteryCard, Card, Segmented, Slider, Stat, Toggle, button, fmt_minutes, label,
                      note, row, sep)

ROW_HEIGHT = 44
RADIO_ICONS = {"wlan": "wifi", "bluetooth": "bluetooth", "wwan": "signal", "gps": "pin"}
RADIO_NAMES = {"wlan": "Wi-Fi", "bluetooth": "Bluetooth", "wwan": "Mobile broadband", "gps": "GPS"}


def _fmt(value, unit: str, digits: int = 1) -> str:
    return "–" if value is None else f"{value:.{digits}f} {unit}"


def _table(headers: list[str]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().hide()
    t.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
    t.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setShowGrid(False)
    t.setFocusPolicy(Qt.StrongFocus)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    t.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    t.horizontalHeader().setHighlightSections(False)
    return t


def _fill(table: QTableWidget, rows: list[list[str]], min_rows: int = 1) -> None:
    table.setRowCount(len(rows))
    # Tables grow to show every row; the page scrolls, not the table inside it.
    height = table.horizontalHeader().sizeHint().height() + ROW_HEIGHT * max(len(rows), min_rows) + 6
    if table.height() != height:
        table.setFixedHeight(height)
    for r, cells in enumerate(rows):
        for c, text in enumerate(cells):
            item = table.item(r, c)
            if item is None:
                table.setItem(r, c, QTableWidgetItem(text))
            elif item.text() != text:
                item.setText(text)


def _power_source() -> str:
    ac = battery.ac_online()
    if ac:
        return "On AC power"
    if any(on for _, on in battery.usb_c_sources()):
        return "On USB-C power"
    return "Running on battery" if ac is not None else "Power source unknown"


class RadioRows:
    """Rows of radio switches, shared by the Overview and Radios pages."""

    def __init__(self, win, types: list[str], detail: bool):
        self.win, self.detail = win, detail
        self.rows: dict[str, tuple[Toggle, object]] = {}
        self.widgets = []
        for rtype in types:
            name = RADIO_NAMES.get(rtype, radios.TYPE_LABELS.get(rtype, rtype))
            toggle = Toggle(name)
            toggle.clicked.connect(lambda checked, t=rtype, n=name: self.win.do(
                lambda: radios.set_type_blocked(t, not checked), n))
            state = label("", "dim")
            line = row(name, None, sub="" if detail else None, icon_name=RADIO_ICONS.get(rtype, "radio"))
            line.layout().addWidget(state)
            line.layout().addWidget(toggle)
            self.rows[rtype] = (toggle, line)
            line.state = state
            line.icon_name = RADIO_ICONS.get(rtype, "radio")
            line.shown_color = None
            self.widgets.append(line)

    def refresh(self) -> None:
        groups = radios.by_type()
        for rtype, (toggle, line) in self.rows.items():
            group = groups.get(rtype, [])
            hard = any(r.hard for r in group)
            on = bool(group) and not hard and not all(r.soft for r in group)
            toggle.setVisible(bool(group))
            toggle.setEnabled(not hard)
            if not toggle.isDown():
                toggle.setChecked(on)
            line.state.setText("No switch found" if not group else "Blocked by hardware" if hard else "")
            line.state.setVisible(not group or hard)
            line.title.setProperty("role", "" if group else "dim")
            color = theme.ACCENT if on else theme.DIM
            if color != line.shown_color:
                line.icon.setPixmap(icons.pixmap(line.icon_name, color))
                line.shown_color = color
            if self.detail:
                line.sub.setText(", ".join(r.name for r in group) if group
                                 else "The kernel does not expose a kill switch for this radio")


# --- Overview ----------------------------------------------------------------


class OverviewPage(Page):
    title, icon = "Overview", "home"
    fill_stretch = False

    def build(self):
        self.info = thermal.system_info()
        self.stealth_btn = button("  Enter stealth mode", "stealth")
        self.stealth_btn.setCheckable(True)
        self.stealth_btn.setIcon(icons.icon("moon", theme.ACCENT, theme.ON_ACCENT, 22))
        self.stealth_btn.setIconSize(QSize(22, 22))
        self.stealth_btn.clicked.connect(lambda: self.win.do(stealth.toggle, "Stealth mode"))
        self.header.addWidget(self.stealth_btn, 0, Qt.AlignVCenter)

        self.battery_row = QHBoxLayout()
        self.battery_row.setSpacing(18)
        self.lay.addLayout(self.battery_row)
        self.battery_cards: dict[str, BatteryCard] = {}

        left, mid, right = self.columns(23, 23, 20)

        # Thermal
        card = Card("Thermal profile")
        choices, _ = thermal.profiles()
        self.profile = None
        if choices:
            self.profile = Segmented([(thermal.PROFILE_LABELS.get(c, c), c) for c in choices], columns=2)
            self.profile.picked.connect(
                lambda name: self.win.do(lambda: thermal.set_profile(name), "Thermal profile"))
            card.add(self.profile)
        else:
            card.add(note("This machine does not expose thermal profiles."))
        card.lay.addStretch(1)
        stats = QHBoxLayout()
        stats.setSpacing(12)
        self.fan, self.cpu = Stat("Fan"), Stat("CPU")
        stats.addWidget(self.fan)
        stats.addWidget(self.cpu)
        card.add(stats)
        left.addWidget(card)

        # Display and keyboard
        card = Card("Display & keyboard")
        self.disp, self.kbd = lights.display(), lights.keyboard()
        head = QHBoxLayout()
        head.addWidget(label("Screen brightness", "soft"))
        head.addStretch(1)
        self.bright_value = label("–", "value")
        head.addWidget(self.bright_value)
        card.add(head)
        self.bright = Slider(1, 100)
        self.bright.setEnabled(self.disp is not None)
        self.bright.valueChanged.connect(lambda v: self.bright_value.setText(f"{v}%"))
        self.bright.settled.connect(
            lambda v: self.win.do(lambda: self.disp.set_percent(v), "Screen brightness"))
        card.add(self.bright)
        card.lay.addStretch(1)
        card.add(label("Keyboard backlight", "soft"))
        self.kbd_levels = None
        if self.kbd:
            names = lights.kbd_level_names(self.kbd.max())
            self.kbd_levels = Segmented([(n, i) for i, n in enumerate(names)])
            self.kbd_levels.picked.connect(
                lambda level: self.win.do(lambda: self.kbd.set(level), "Keyboard backlight"))
            card.add(self.kbd_levels)
        else:
            card.add(note("No backlit keyboard is attached."))
        mid.addWidget(card)

        # Radios
        card = Card("Radios", spacing=2)
        self.radio_rows = RadioRows(self.win, radios.MAIN_TYPES, detail=False)
        for w in self.radio_rows.widgets:
            card.add(w)
        card.lay.addStretch(1)
        right.addWidget(card)

        # Charging strip
        strip = Card()
        strip.lay.setContentsMargins(24, 14, 24, 14)
        line = QHBoxLayout()
        line.setSpacing(16)
        well = QLabel()
        well.setObjectName("iconwell")
        well.setFixedSize(40, 40)
        well.setAlignment(Qt.AlignCenter)
        well.setPixmap(icons.pixmap("bolt", theme.ACCENT))
        line.addWidget(well)
        text = QVBoxLayout()
        text.setSpacing(2)
        self.charge_title = label("", "strong")
        self.charge_sub = label("", "dim")
        text.addWidget(self.charge_title)
        text.addWidget(self.charge_sub)
        line.addLayout(text, 1)
        go = button("Charging settings")
        go.clicked.connect(lambda: self.win.show_page(BatteryPage))
        line.addWidget(go)
        strip.add(line)
        self.lay.addWidget(strip)

    def _sync_battery_cards(self, names: list[str]) -> None:
        if list(self.battery_cards) == names:
            return
        for card in self.battery_cards.values():
            card.setParent(None)
            card.deleteLater()
        self.battery_cards = {}
        for i, name in enumerate(names, 1):
            card = self.battery_cards[name] = BatteryCard(name, i)
            self.battery_row.addWidget(card, 1)

    def refresh(self):
        model = self.info.get("Model", "Dell Rugged")
        bios_ver = self.info.get("BIOS version")
        self.subtitle_label.setText(" · ".join(
            x for x in (model, f"BIOS {bios_ver}" if bios_ver else "", _power_source()) if x))

        names = battery.battery_names()
        self._sync_battery_cards(names)
        for name in names:
            self.battery_cards[name].show_battery(battery.read_battery(name))

        active = stealth.is_active()
        self.stealth_btn.setChecked(active)
        self.stealth_btn.setText("  Stealth is on · tap to restore" if active else "  Enter stealth mode")

        if self.profile and not self.profile.pressed():
            self.profile.set_current(thermal.profiles()[1])
        fan, cpu = thermal.headline()
        self.fan.set("–" if fan is None else f"{fan:,.0f}", "RPM")
        self.cpu.set("–" if cpu is None else f"{cpu:.0f}", "°C")

        if self.disp:
            pct = max(1, self.disp.percent())
            self.bright.show_value(pct)
            if not self.bright.busy():
                self.bright_value.setText(f"{pct}%")
        if self.kbd_levels and not self.kbd_levels.pressed():
            self.kbd_levels.set_current(self.kbd.brightness())
        self.radio_rows.refresh()

        title, sub = "Charge mode: not available", "The kernel does not expose charge control here"
        for name in names:
            modes, current = battery.charge_modes(name)
            limits = battery.thresholds(name)
            if current:
                title = f"Charge mode: {battery.CHARGE_MODE_LABELS.get(current, current)}"
                sub = (f"Custom limits are set to start at {limits[0]}% and stop at {limits[1]}%"
                       if limits else "Charging is managed by the firmware")
                break
        self.charge_title.setText(title)
        self.charge_sub.setText(sub)


# --- Batteries ---------------------------------------------------------------


class BatteryPage(Page):
    title, icon = "Batteries", "battery"
    subtitle = "Both hot-swap batteries, and how they charge."
    DETAILS = ["Voltage", "Cycles", "Temperature", "Design capacity", "Model", "Chemistry"]

    def build(self):
        self.names: list[str] = []
        self.holder = QVBoxLayout()
        self.holder.setSpacing(18)
        self.lay.addLayout(self.holder)
        self._rebuild()

    def _rebuild(self):
        while self.holder.count():
            item = self.holder.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                while item.layout().count():
                    w = item.layout().takeAt(0).widget()
                    if w:
                        w.deleteLater()
        self.names = battery.battery_names()
        self.cards: dict[str, tuple[BatteryCard, dict[str, QLabel]]] = {}
        self.charge: dict[str, dict] = {}
        if not self.names:
            card = Card("Batteries")
            card.add(note("No batteries were found."))
            self.holder.addWidget(card)
            return

        line = QHBoxLayout()
        line.setSpacing(18)
        for i, name in enumerate(self.names, 1):
            card = BatteryCard(name, i)
            card.add(sep())
            grid = QGridLayout()
            grid.setHorizontalSpacing(24)
            grid.setVerticalSpacing(8)
            details = {}
            for n, field in enumerate(self.DETAILS):
                grid.addWidget(label(field, "dim"), n // 2 * 2, n % 2)
                details[field] = label("–", "strong")
                grid.addWidget(details[field], n // 2 * 2 + 1, n % 2)
            card.add(grid)
            self.cards[name] = (card, details)
            line.addWidget(card, 1)
        self.holder.addLayout(line)

        for name in self.names:
            modes, _ = battery.charge_modes(name)
            limits = battery.thresholds(name)
            if not modes and limits is None:
                continue
            card = Card(f"Charging · {name}")
            ui: dict = {}
            if modes:
                ui["mode"] = Segmented([(battery.CHARGE_MODE_LABELS.get(m, m), m) for m in modes])
                ui["mode"].picked.connect(lambda mode, n=name: self._set_mode(n, mode))
                card.add(ui["mode"])
            if limits is not None:
                card.add(sep())
                for key, text, lo, hi, value in (
                        ("start", "Start charging below", battery.START_MIN, battery.START_MAX, limits[0]),
                        ("end", "Stop charging at", battery.END_MIN, battery.END_MAX, limits[1])):
                    slider = Slider(lo, hi)
                    slider.setValue(value)
                    shown = label(f"{value}%", "value")
                    shown.setMinimumWidth(64)
                    shown.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    slider.valueChanged.connect(lambda v, w=shown: w.setText(f"{v}%"))
                    slider.valueChanged.connect(lambda _v, n=name: self._limits_edited(n))
                    title = label(text, "soft")
                    title.setMinimumWidth(190)
                    line = QHBoxLayout()
                    line.setSpacing(16)
                    line.addWidget(title)
                    line.addWidget(slider, 1)
                    line.addWidget(shown)
                    card.add(line)
                    ui[key] = slider
                foot = QHBoxLayout()
                foot.addWidget(note("Limits apply in Custom mode. The firmware keeps the start limit "
                                    "at least 5 points below the stop limit."), 1)
                ui["apply"] = button("Apply limits", "primary")
                ui["apply"].setEnabled(False)
                ui["apply"].clicked.connect(lambda _c=False, n=name: self._set_limits(n))
                foot.addWidget(ui["apply"])
                card.add(foot)
            self.charge[name] = ui
            self.holder.addWidget(card)
        if not self.charge:
            card = Card("Charging")
            card.add(note("The kernel does not expose charge modes for these batteries. "
                          "They may still be configurable as BIOS settings."))
            card.add(self.bios_button("batt|charge"), 0)
            self.holder.addWidget(card)

    def _limits_edited(self, name):
        ui = self.charge[name]
        ui["apply"].setEnabled((ui["start"].value(), ui["end"].value()) != battery.thresholds(name))

    def _set_mode(self, name, mode):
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

        self.win.do(apply, f"Charge limits for {name}", lambda _r: ui["apply"].setEnabled(False))

    def refresh(self):
        if battery.battery_names() != self.names:
            self._rebuild()
        for name in self.names:
            bat = battery.read_battery(name)
            card, details = self.cards[name]
            card.show_battery(bat)
            values = {
                "Voltage": _fmt(bat.voltage, "V", 2),
                "Cycles": "–" if bat.cycles is None else str(bat.cycles),
                "Temperature": _fmt(bat.temp, "°C"),
                "Design capacity": _fmt(bat.energy_design, "Wh"),
                "Model": " ".join(x for x in (bat.manufacturer, bat.model) if x) or "–",
                "Chemistry": bat.technology or "–",
            }
            for field, value in values.items():
                details[field].setText(value if bat.present else "–")
            mode = self.charge.get(name, {}).get("mode")
            if mode and not mode.pressed():
                mode.set_current(battery.charge_modes(name)[1])


# --- Keyboard and stealth ----------------------------------------------------


class KeyboardPage(Page):
    title, icon = "Keyboard & Stealth", "keyboard"
    subtitle = "Keyboard backlight, and one switch to go dark and quiet."
    TIMEOUTS = ["5s", "10s", "30s", "1m", "5m", "15m"]

    def build(self):
        left, right = self.columns(1, 1)
        self.kbd = lights.keyboard()
        card = Card("Keyboard backlight")
        self.levels = self.timeout = None
        if self.kbd:
            names = lights.kbd_level_names(self.kbd.max())
            self.levels = Segmented([(n, i) for i, n in enumerate(names)])
            self.levels.picked.connect(
                lambda level: self.win.do(lambda: self.kbd.set(level), "Keyboard backlight"))
            card.add(self.levels)
            if lights.kbd_timeout() is not None:
                card.add(label("Turn off when idle for", "soft"))
                self.timeout = Segmented([(t, t) for t in self.TIMEOUTS], columns=3)
                self.timeout.picked.connect(
                    lambda t: self.win.do(lambda: lights.set_kbd_timeout(t), "Keyboard backlight timeout"))
                card.add(self.timeout)
        else:
            card.add(note("No keyboard backlight was found. It appears when a backlit keyboard is attached."))
        card.lay.addStretch(1)
        card.add(self.bios_button("stealth|backlight|keyboard|illumin"))
        left.addWidget(card)

        opts = stealth.load_options()
        card = Card("Stealth mode", spacing=6)
        card.add(note("Goes dark and silent with one tap, and puts everything back afterwards."))
        self.toggle = button("  Enter stealth mode", "stealth")
        self.toggle.setCheckable(True)
        self.toggle.setIcon(icons.icon("moon", theme.ACCENT, theme.ON_ACCENT, 22))
        self.toggle.setIconSize(QSize(22, 22))
        self.toggle.clicked.connect(self._toggle)
        card.add(self.toggle)
        self.opt: dict[str, Toggle] = {}
        for key, text in (("display", "Dim the screen"), ("keyboard", "Turn off the keyboard backlight"),
                          ("audio", "Mute sound"), ("radios", "Turn off all radios")):
            sw = Toggle(text)
            sw.setChecked(bool(opts.get(key)))
            sw.toggled.connect(self._save_options)
            self.opt[key] = sw
            card.add(row(text, sw))
        self.dim_to = Slider(1, 50)
        self.dim_to.setValue(int(opts.get("display_percent", 3)))
        self.dim_label = label(f"{self.dim_to.value()}%", "strong")
        self.dim_label.setMinimumWidth(44)
        self.dim_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.dim_to.valueChanged.connect(lambda v: self.dim_label.setText(f"{v}%"))
        self.dim_to.settled.connect(self._save_options)
        line = QHBoxLayout()
        line.setSpacing(16)
        line.addWidget(label("Dim screen to"))
        line.addWidget(self.dim_to, 1)
        line.addWidget(self.dim_label)
        card.add(line)
        right.addWidget(card)

    def _save_options(self, *_):
        opts = {k: sw.isChecked() for k, sw in self.opt.items()}
        opts["display_percent"] = self.dim_to.value()
        stealth.save_options(opts)

    def _toggle(self):
        def flip():
            problems = stealth.disable() if stealth.is_active() else stealth.enable()
            if problems:
                raise RuntimeError("Some parts could not be changed:\n" + "\n".join(problems))

        self.win.do(flip, "Stealth mode")

    def refresh(self):
        if self.levels and not self.levels.pressed():
            self.levels.set_current(self.kbd.brightness())
        if self.timeout and not self.timeout.pressed():
            self.timeout.set_current(lights.kbd_timeout())
        active = stealth.is_active()
        self.toggle.setChecked(active)
        self.toggle.setText("  Stealth is on · tap to restore" if active else "  Enter stealth mode")
        for sw in (*self.opt.values(), self.dim_to):
            sw.setEnabled(not active)


# --- Display -----------------------------------------------------------------


class DisplayPage(Page):
    title, icon = "Display & Touch", "sun"
    subtitle = "Screen brightness and touch sensitivity."

    def build(self):
        self.disp = lights.display()
        card = self.card()
        head = QHBoxLayout()
        head.addWidget(label("Screen brightness", "h2"))
        head.addStretch(1)
        self.value = label("–", "big")
        head.addWidget(self.value)
        card.add(head)
        if self.disp:
            self.slider = Slider(1, 100)
            self.slider.valueChanged.connect(lambda v: self.value.setText(f"{v}%"))
            self.slider.settled.connect(
                lambda v: self.win.do(lambda: self.disp.set_percent(v), "Screen brightness"))
            card.add(self.slider)
        else:
            card.add(note("No controllable backlight was found."))

        card = self.card("Touch mode: finger, glove, stylus")
        card.add(note(
            "Linux has no driver interface for switching the touchscreen between finger, glove "
            "and stylus sensitivity, so it cannot be changed live the way it can on Windows. "
            "If your BIOS offers a touch setting, it will show up here."))
        line = QHBoxLayout()
        line.addWidget(self.bios_button("touch|glove|stylus|digitizer", "Look for a touch setting in the BIOS"))
        line.addStretch(1)
        card.add(line)

    def refresh(self):
        if self.disp:
            pct = max(1, self.disp.percent())
            self.slider.show_value(pct)
            if not self.slider.busy():
                self.value.setText(f"{pct}%")


# --- Thermal -----------------------------------------------------------------


class ThermalPage(Page):
    title, icon = "Thermal & Fans", "thermo"
    subtitle = "Trade heat, fan noise and speed."

    def build(self):
        choices, _ = thermal.profiles()
        card = self.card("Thermal profile")
        self.combo = None
        if choices:
            self.combo = Segmented([(thermal.PROFILE_LABELS.get(c, c), c) for c in choices])
            self.combo.picked.connect(
                lambda name: self.win.do(lambda: thermal.set_profile(name), "Thermal profile"))
            card.add(self.combo)
            card.add(note("Cool keeps the case cooler. Quiet keeps the fan slower. Performance allows "
                          "more heat and fan noise. Your desktop's power profile switcher can also change this."))
        else:
            card.add(note("The kernel does not expose thermal profiles on this machine."))

        stats = QHBoxLayout()
        stats.setSpacing(18)
        self.fan, self.cpu = Stat("Fan speed"), Stat("CPU temperature")
        stats.addWidget(self.fan)
        stats.addWidget(self.cpu)
        self.lay.addLayout(stats)

        card = self.card("Fans and temperatures")
        self.table = _table(["Sensor", "Chip", "Reading"])
        card.add(self.table)
        line = QHBoxLayout()
        line.addWidget(self.bios_button("thermal|fan"))
        line.addStretch(1)
        card.add(line)

    def refresh(self):
        if self.combo and not self.combo.pressed():
            self.combo.set_current(thermal.profiles()[1])
        readings = sorted(thermal.sensors(), key=lambda r: (r.kind != "fan", r.chip, r.label))
        fan, cpu = thermal.headline(readings)
        self.fan.set("–" if fan is None else f"{fan:,.0f}", "RPM")
        self.cpu.set("–" if cpu is None else f"{cpu:.0f}", "°C")
        _fill(self.table, [[r.label, r.chip, r.text] for r in readings])


# --- Radios ------------------------------------------------------------------


class RadiosPage(Page):
    title, icon = "Radios", "wifi"
    subtitle = "Switch each radio on or off, or all at once."

    def build(self):
        types = radios.MAIN_TYPES + [t for t in radios.by_type() if t not in radios.MAIN_TYPES]
        card = self.card()
        card.lay.setSpacing(4)
        self.radio_rows = RadioRows(self.win, types, detail=True)
        self.rows = self.radio_rows.rows
        for i, w in enumerate(self.radio_rows.widgets):
            if i:
                card.add(sep())
            w.setMinimumHeight(64)
            card.add(w)

        card = self.card()
        line = QHBoxLayout()
        line.setSpacing(16)
        text = QVBoxLayout()
        text.addWidget(label("All radios", "strong"))
        text.addWidget(note("GPS on this tablet is often part of the mobile broadband module and "
                            "follows its switch, or can be turned off in the BIOS."))
        line.addLayout(text, 1)
        line.addWidget(self.bios_button("wireless|wlan|wwan|gps|gnss|bluetooth|radio", "BIOS radio settings"))
        self.airplane = button("", "primary")
        self.airplane.clicked.connect(lambda: self.win.do(
            lambda: radios.set_all_blocked(not radios.all_blocked()), "All radios"))
        line.addWidget(self.airplane)
        card.add(line)

    def refresh(self):
        self.radio_rows.refresh()
        self.airplane.setText("Turn all back on" if radios.all_blocked() else "Turn all off")
        self.airplane.setEnabled(bool(radios.radios()))


# --- Programmable buttons ----------------------------------------------------


class BindingDialog(QDialog):
    def __init__(self, parent, code: int, device: str):
        super().__init__(parent)
        self.setWindowTitle("Assign button")
        self.setMinimumWidth(480)
        form = QFormLayout(self)
        form.setSpacing(12)
        form.addRow("Button", label(f"{buttons.key_name(code)} on {device}", "strong"))
        self.label = QLineEdit(buttons.key_name(code))
        form.addRow("Name", self.label)
        self.action = QComboBox()
        for name, (text, _) in actions.ACTIONS.items():
            self.action.addItem(text, name)
        self.action.addItem("Run a command…", None)
        form.addRow("When pressed", self.action)
        self.command = QLineEdit()
        self.command.setPlaceholderText("for example: konsole")
        form.addRow("Command", self.command)
        self.action.currentIndexChanged.connect(
            lambda: self.command.setEnabled(self.action.currentData() is None))
        self.command.setEnabled(False)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Ok).setProperty("kind", "primary")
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
    title, icon = "Buttons", "sliders"
    subtitle = "Make P1, P2 and the other hardware buttons do what you want."
    SERVICE = "dellruggedcc-buttons.service"
    ADD_TEXT = "Add a button"

    def build(self):
        card = self.card("Programmable buttons")
        card.add(note("Tap Add, then press the hardware button within ten seconds. "
                      "Choose what it should do, and the background service takes care of the rest."))
        self.table = _table(["Button", "Key", "Does"])
        card.add(self.table)
        line = QHBoxLayout()
        line.setSpacing(12)
        self.add = button(self.ADD_TEXT, "primary")
        self.add.clicked.connect(self._detect)
        remove = button("Remove selected")
        remove.clicked.connect(self._remove)
        line.addWidget(self.add)
        line.addWidget(remove)
        line.addStretch(1)
        card.add(line)

        card = self.card("Background service")
        self.svc_btn = button("")
        self.svc_btn.clicked.connect(self._toggle_service)
        self.svc_row = row("Stopped", self.svc_btn, sub="")
        card.add(self.svc_row)
        line = QHBoxLayout()
        line.addWidget(self.bios_button("button|rugged", "BIOS button settings"))
        line.addStretch(1)
        card.add(line)
        self._reload()

    def _reload(self):
        self.cfg = buttons.load_config()
        rows = []
        for b in self.cfg["bindings"]:
            known = b["type"] == "action" and b["value"] in actions.ACTIONS
            rows.append([b.get("label", ""), buttons.key_name(b["code"]),
                         actions.ACTIONS[b["value"]][0] if known else b["value"]])
        _fill(self.table, rows, min_rows=3)

    def _detect(self):
        self.add.setEnabled(False)
        self.add.setText("Press a hardware button now…")

        def restore():
            self.add.setEnabled(True)
            self.add.setText(self.ADD_TEXT)

        def done(result):
            restore()
            code, device = result
            dialog = BindingDialog(self, code, device)
            if dialog.exec() and (binding := dialog.binding()):
                self.cfg["bindings"] = [b for b in self.cfg["bindings"] if b["code"] != code] + [binding]
                buttons.save_config(self.cfg)
                self._reload()

        def failed(message):
            restore()
            QMessageBox.information(self, "Add a button", message)

        run_bg(lambda: buttons.detect(10.0, self.cfg.get("devices")), done, failed)

    def _remove(self):
        index = self.table.currentRow()
        if 0 <= index < len(self.cfg["bindings"]):
            del self.cfg["bindings"][index]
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
        self.svc_row.title.setText("systemd is not available" if active is None
                                   else "Running" if active else "Stopped")
        self.svc_btn.setEnabled(active is not None)
        self.svc_btn.setText("Stop and disable" if active else "Start and enable at login")
        found = buttons.button_devices(self.cfg.get("devices"))
        self.svc_row.sub.setText("Listening on: " + ", ".join(n for n, _ in found) if found
                                 else "No Intel HID or Dell WMI button devices were found")


# --- Sensors -----------------------------------------------------------------


class SensorsPage(Page):
    title, icon = "Sensors & Health", "activity"
    subtitle = "Everything the hardware reports about itself."

    def build(self):
        self.grid = QGridLayout()
        self.grid.setSpacing(18)
        self.lay.addLayout(self.grid)
        self.stats: dict[str, Stat] = {}
        card = self.card("All sensors")
        self.table = _table(["Chip", "Sensor", "Reading"])
        card.add(self.table)

    def refresh(self):
        items = dict(thermal.health())
        for bat in battery.batteries():
            if bat.present and bat.health is not None:
                items[f"{bat.name} health"] = f"{bat.health}% · {bat.cycles or 0} cycles"
        for key, value in items.items():
            if key not in self.stats:
                n = len(self.stats)
                self.stats[key] = Stat(key)
                self.grid.addWidget(self.stats[key], n // 3, n % 3)
            self.stats[key].set(value)
        _fill(self.table, [[r.chip, r.label, r.text] for r in thermal.sensors()])


# --- BIOS --------------------------------------------------------------------


class BiosEditDialog(QDialog):
    def __init__(self, parent, attr: bios.Attribute):
        super().__init__(parent)
        self.attr = attr
        self.setWindowTitle("Change BIOS setting")
        self.setMinimumWidth(520)
        form = QFormLayout(self)
        form.setSpacing(12)
        form.addRow("Setting", label(f"{attr.display_name or attr.name}  ({attr.name})", "strong"))
        form.addRow("Current value", label(attr.current or "(empty)"))
        if attr.default is not None:
            form.addRow("Factory default", label(attr.default or "(empty)", "dim"))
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
        form.addRow("New value", self.editor)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Ok).setText("Review change")
        box.button(QDialogButtonBox.Ok).setProperty("kind", "primary")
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
    title, icon = "BIOS Settings", "chip"
    subtitle = ("Firmware settings. Nothing is written until you pick a new value and confirm it, "
                "and every write asks for your password.")

    def build(self):
        self.state: bios.BiosState | None = None
        self.shown: list[bios.Attribute] = []
        card = self.card()
        if not bios.available():
            card.add(note("The kernel's firmware-attributes interface (dell-wmi-sysman) is not "
                          "available, so BIOS settings cannot be shown."))
            self.table = None
            return
        line = QHBoxLayout()
        line.setSpacing(12)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter, for example: thermal or touch|glove")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._show)
        self.load_btn = button("Load BIOS settings", "primary")
        self.load_btn.clicked.connect(self.load)
        edit = button("Change selected")
        edit.clicked.connect(self._edit)
        line.addWidget(self.filter, 1)
        line.addWidget(edit)
        line.addWidget(self.load_btn)
        card.add(line)
        self.status = note("")
        card.add(self.status)
        self.table = _table(["Setting", "Name", "Value", "Allowed"])
        self.table.doubleClicked.connect(self._edit)
        card.add(self.table)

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
        self.shown = [a for a in self.state.matching(self.filter.text() or ".") if a.type != "password"]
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
        # The safety gate: an explicit, default-Cancel confirmation before any BIOS write.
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
