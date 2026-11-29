"""Shared GUI plumbing: background tasks and the base class for pages."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtWidgets import (QFormLayout, QGroupBox, QLabel, QPushButton, QScrollArea, QSlider,
                               QVBoxLayout, QWidget)

_live: set = set()


class _Task(QObject, QRunnable):
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, done, fail):
        QObject.__init__(self)
        QRunnable.__init__(self)
        self.setAutoDelete(False)
        self._fn, self._done, self._fail = fn, done, fail
        # Deliver results to slots on this object, which lives in the GUI thread.
        self.finished.connect(self._on_finished, Qt.QueuedConnection)
        self.failed.connect(self._on_failed, Qt.QueuedConnection)

    def run(self):
        try:
            self.finished.emit(self._fn())
        except Exception as e:  # reported to the user by the caller
            self.failed.emit(str(e) or type(e).__name__)

    @Slot(object)
    def _on_finished(self, result):
        _live.discard(self)
        if self._done:
            self._done(result)

    @Slot(str)
    def _on_failed(self, message):
        _live.discard(self)
        if self._fail:
            self._fail(message)


def run_bg(fn, done=None, fail=None) -> None:
    """Run ``fn`` off the GUI thread; call ``done(result)``/``fail(msg)`` back on it.

    Anything that might show a polkit password prompt must go through here,
    otherwise the window freezes while the prompt is open.
    """
    task = _Task(fn, done, fail)
    _live.add(task)
    QThreadPool.globalInstance().start(task)


class Page(QScrollArea):
    title = ""
    icon = ""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        self.lay = QVBoxLayout(body)
        self.lay.setSpacing(14)
        self.setWidget(body)
        self.build()
        self.lay.addStretch(1)

    def build(self) -> None: ...

    def refresh(self) -> None: ...

    def card(self, title: str, form: bool = True):
        box = QGroupBox(title)
        layout = QFormLayout(box) if form else QVBoxLayout(box)
        self.lay.addWidget(box)
        return layout

    @staticmethod
    def note(text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setEnabled(False)  # theme-aware dimmed text
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        return label

    def bios_button(self, pattern: str, text: str = "Show related BIOS settings…") -> QPushButton:
        btn = QPushButton(text)
        btn.clicked.connect(lambda: self.win.show_bios(pattern))
        return btn


class DebouncedSlider(QSlider):
    """A slider that reports a value once the user pauses, not on every pixel."""

    settled = Signal(int)

    def __init__(self, lo: int, hi: int):
        super().__init__(Qt.Horizontal)
        self.setRange(lo, hi)
        self.setMinimumHeight(36)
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
