"""Shared GUI plumbing: background tasks and the base class for pages."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from .widgets import Card, button, label, note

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
    """A scrollable page with a large title, a subtitle and a column of cards."""

    title = ""
    icon = ""
    subtitle = ""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(32, 26, 32, 28)
        self.lay.setSpacing(18)
        self.setWidget(body)

        self.header = QHBoxLayout()
        self.header.setSpacing(24)
        titles = QVBoxLayout()
        titles.setSpacing(4)
        titles.addWidget(label(self.title, "h1"))
        self.subtitle_label = label(self.subtitle, "dim", wrap=True)
        titles.addWidget(self.subtitle_label)
        self.header.addLayout(titles, 1)
        self.lay.addLayout(self.header)

        self.build()
        if self.fill_stretch:
            self.lay.addStretch(1)

    fill_stretch = True

    def build(self) -> None: ...

    def refresh(self) -> None: ...

    def card(self, title: str | None = None) -> Card:
        c = Card(title)
        self.lay.addWidget(c)
        return c

    def columns(self, *stretches: int) -> list[QVBoxLayout]:
        """Lay the next cards out side by side. Returns one column per stretch."""
        line = QHBoxLayout()
        line.setSpacing(18)
        cols = []
        for s in stretches:
            col = QVBoxLayout()
            col.setSpacing(18)
            line.addLayout(col, s)
            cols.append(col)
        self.lay.addLayout(line)
        return cols

    note = staticmethod(note)

    def bios_button(self, pattern: str, text: str = "Show related BIOS settings"):
        btn = button(text)
        btn.clicked.connect(lambda: self.win.show_bios(pattern))
        return btn
