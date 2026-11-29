"""Reusable building blocks for the Field Dark pages."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QProgressBar, QPushButton, QSlider, QVBoxLayout, QWidget)

from . import icons, theme


def set_prop(widget: QWidget, name: str, value) -> None:
    """Set a style property and make the stylesheet notice."""
    if widget.property(name) != value:
        widget.setProperty(name, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def label(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    w = QLabel(text)
    if role:
        w.setProperty("role", role)
    if role == "caps":
        font = w.font()
        font.setLetterSpacing(font.SpacingType.AbsoluteSpacing, 1.0)
        w.setFont(font)
    w.setWordWrap(wrap)
    return w


def note(text: str) -> QLabel:
    w = label(text, "dim", wrap=True)
    w.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return w


def sep() -> QFrame:
    line = QFrame()
    line.setObjectName("sep")
    return line


def button(text: str, kind: str | None = None) -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    b.setCursor(Qt.PointingHandCursor)
    return b


class Card(QFrame):
    def __init__(self, title: str | None = None, spacing: int = 14):
        super().__init__()
        self.setObjectName("card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(24, 20, 24, 20)
        self.lay.setSpacing(spacing)
        if title:
            self.lay.addWidget(label(title, "h2"))

    def add(self, item, stretch: int = 0):
        if isinstance(item, QWidget):
            self.lay.addWidget(item, stretch)
        else:
            self.lay.addLayout(item, stretch)
        return item


def row(title: str, right: QWidget | None = None, sub: str | None = None, icon_name: str | None = None,
        icon_color: str = theme.DIM) -> QWidget:
    """A labelled line: optional icon, title (and subtitle), control on the right."""
    w = QWidget()
    w.setMinimumHeight(52)
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(12)
    if icon_name:
        ic = QLabel()
        ic.setPixmap(icons.pixmap(icon_name, icon_color))
        ic.setFixedWidth(22)
        lay.addWidget(ic)
        w.icon = ic
    text = QVBoxLayout()
    text.setSpacing(2)
    text.addStretch(1)
    w.title = label(title)
    text.addWidget(w.title)
    if sub is not None:
        w.sub = label(sub, "dim", wrap=True)
        text.addWidget(w.sub)
    text.addStretch(1)
    lay.addLayout(text, 1)
    if right is not None:
        lay.addWidget(right, 0, Qt.AlignVCenter)
    return w


class Toggle(QAbstractButton):
    """An on/off switch sized for fingers."""

    def __init__(self, accessible_name: str = ""):
        super().__init__()
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(54, 32)
        self.setAccessibleName(accessible_name)

    def sizeHint(self) -> QSize:
        return QSize(54, 32)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        on, enabled = self.isChecked(), self.isEnabled()
        track = theme.ACCENT if on else theme.CONTROL
        knob = theme.ON_ACCENT if on else theme.SOFT
        if not enabled:
            track, knob = theme.BORDER, "#5A616B"
        p.setBrush(QColor(track))
        p.drawRoundedRect(QRectF(0, 0, 54, 32), 16, 16)
        p.setBrush(QColor(knob))
        p.drawEllipse(QRectF(26 if on else 4, 4, 24, 24))
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            pen = p.pen()
            pen.setStyle(Qt.SolidLine)
            pen.setColor(QColor(theme.TEXT))
            pen.setWidth(2)
            p.setPen(pen)
            p.drawRoundedRect(QRectF(1, 1, 52, 30), 15, 15)


class Segmented(QWidget):
    """A set of large either/or buttons. Emits ``picked(data)`` on a tap."""

    picked = Signal(object)

    def __init__(self, options: list[tuple[str, object]], columns: int | None = None):
        super().__init__()
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(10)
        columns = columns or len(options) or 1
        self.buttons: dict[object, QPushButton] = {}
        for i, (text, data) in enumerate(options):
            b = button(text, "seg")
            b.setCheckable(True)
            b.clicked.connect(lambda _c=False, d=data: self.picked.emit(d))
            self.group.addButton(b)
            self.buttons[data] = b
            grid.addWidget(b, i // columns, i % columns)

    def set_current(self, data) -> None:
        b = self.buttons.get(data)
        if b is not None:
            b.setChecked(True)
        elif self.group.checkedButton():
            self.group.setExclusive(False)
            self.group.checkedButton().setChecked(False)
            self.group.setExclusive(True)

    def current(self):
        for data, b in self.buttons.items():
            if b.isChecked():
                return data
        return None

    def pressed(self) -> bool:
        return any(b.isDown() for b in self.buttons.values())


class Stat(QFrame):
    """A small read-out: caption on top, big value, small unit."""

    def __init__(self, caption: str):
        super().__init__()
        self.setObjectName("well")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(2)
        lay.addWidget(label(caption, "dim"))
        self.value = label("–", "value")
        lay.addWidget(self.value)

    def set(self, value: str, unit: str = "") -> None:
        text = value if not unit else (
            f'{value} <span style="font-family:{theme.BODY_FONT}; font-size:13px; font-weight:400; '
            f'color:{theme.DIM}">{unit}</span>')
        if self.value.text() != text:
            self.value.setText(text)


class Slider(QSlider):
    """A slider that reports a value once the user pauses, not on every pixel."""

    settled = Signal(int)

    def __init__(self, lo: int, hi: int):
        super().__init__(Qt.Horizontal)
        self.setRange(lo, hi)
        self.setCursor(Qt.PointingHandCursor)
        self._timer = QTimer(self, singleShot=True, interval=180)
        self._timer.timeout.connect(lambda: self.settled.emit(self.value()))
        self.valueChanged.connect(lambda _v: self._timer.start())

    def busy(self) -> bool:
        return self.isSliderDown() or self._timer.isActive()

    def show_value(self, value: int) -> None:
        """Update from hardware without triggering a write."""
        if not self.busy() and value != self.value():
            self.blockSignals(True)
            self.setValue(value)
            self.blockSignals(False)


def fmt_minutes(minutes: int | None) -> str:
    return "–" if minutes is None else f"{minutes // 60} h {minutes % 60:02d} min"


class BatteryCard(Card):
    """One battery: big percentage, bar, and the three numbers that matter."""

    def __init__(self, name: str, index: int):
        super().__init__()
        head = QHBoxLayout()
        head.addWidget(label(f"BATTERY {index} · {name}", "caps"))
        head.addStretch(1)
        self.status = label("", "pill")
        head.addWidget(self.status)
        self.add(head)

        big = QHBoxLayout()
        big.setSpacing(14)
        self.percent = label("", "hero")
        self.remaining = label("", "soft")
        self.remaining.setStyleSheet("font-size: 17px;")
        big.addWidget(self.percent, 0, Qt.AlignBottom)
        big.addWidget(self.remaining, 1, Qt.AlignBottom)
        self.add(big)

        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 100)
        self.add(self.bar)

        self.stats = label("", "dim")
        self.stats.setTextFormat(Qt.RichText)
        self.add(self.stats)

    def show_battery(self, bat) -> None:
        strong = f'<span style="color:{theme.TEXT}; font-weight:600">%s</span>'
        if not bat.present:
            self.status.setText("Not inserted")
            set_prop(self.status, "tone", "")
            self.percent.setText(f'<span style="color:{theme.DIM}">–</span>')
            self.remaining.setText("Bay is empty")
            self.bar.setValue(0)
            self.stats.setText("Insert a battery to see its details")
            return
        discharging = bat.status == "Discharging"
        self.status.setText(bat.status)
        set_prop(self.status, "tone", "accent" if bat.status in ("Discharging", "Charging") else "")
        set_prop(self.bar, "tone", "neutral" if bat.status in ("Full", "Not charging") else "")
        self.percent.setText(f'{bat.capacity if bat.capacity is not None else "–"}'
                             f'<span style="font-size:30px; color:{theme.DIM}">%</span>')
        left = bat.minutes_left
        if left is not None:
            self.remaining.setText(f"{fmt_minutes(left)} {'left' if discharging else 'to full'}")
        else:
            self.remaining.setText({"Full": "Ready to swap in", "Charging": "Charging",
                                    "Not charging": "Holding charge"}.get(bat.status, ""))
        self.bar.setValue(bat.capacity or 0)
        parts = []
        if bat.power is not None:
            parts.append(strong % f"{bat.power:.1f} W" + " draw")
        if bat.energy_now is not None and bat.energy_full:
            parts.append(strong % f"{bat.energy_now:.1f}" + f" of {bat.energy_full:.1f} Wh")
        if bat.health is not None:
            parts.append(strong % f"{bat.health}%" + " health")
        self.stats.setText("&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;".join(parts))
