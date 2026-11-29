"""Main window: a sidebar of pages, refreshed on a timer."""

from __future__ import annotations

import sys

from PySide6.QtCore import QSize, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QListWidget, QListWidgetItem, QMainWindow,
                               QMessageBox, QStackedWidget, QWidget)

from .. import APP_ID, __version__
from . import pages
from .common import run_bg


class MainWindow(QMainWindow):
    def __init__(self, demo: bool = False):
        super().__init__()
        self.setWindowTitle("Dell Rugged Control Center" + (" (demo hardware)" if demo else ""))
        self.setWindowIcon(QIcon.fromTheme("dellruggedcc", QIcon.fromTheme("computer-laptop")))
        self.resize(980, 680)

        self.sidebar = QListWidget()
        self.sidebar.setIconSize(QSize(28, 28))
        self.sidebar.setFixedWidth(210)
        self.sidebar.setSpacing(2)
        self.stack = QStackedWidget()
        central = QWidget()
        row = QHBoxLayout(central)
        row.addWidget(self.sidebar)
        row.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.pages = [cls(self) for cls in pages.ALL]
        for page in self.pages:
            self.sidebar.addItem(QListWidgetItem(QIcon.fromTheme(page.icon), page.title))
            self.stack.addWidget(page)
        self.sidebar.currentRowChanged.connect(self._switch)
        self.sidebar.setCurrentRow(0)

        self.timer = QTimer(self, interval=2000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.statusBar().showMessage(f"DellRuggedCC {__version__}")

    def _switch(self, row: int) -> None:
        self.stack.setCurrentIndex(row)
        self.refresh()

    def refresh(self) -> None:
        self.stack.currentWidget().refresh()

    def page(self, cls):
        return next(p for p in self.pages if isinstance(p, cls))

    def show_bios(self, pattern: str) -> None:
        bios_page = self.page(pages.BiosPage)
        self.sidebar.setCurrentRow(self.pages.index(bios_page))
        bios_page.show_filter(pattern)

    def do(self, fn, what: str, done=None) -> None:
        """Run a hardware change in the background and report the outcome."""
        self.statusBar().showMessage(f"{what}…")

        def ok(result):
            self.statusBar().showMessage(f"{what}: done", 4000)
            if done:
                done(result)
            self.refresh()

        def failed(message):
            self.statusBar().showMessage(f"{what}: failed", 6000)
            QMessageBox.warning(self, what, message)
            self.refresh()

        run_bg(fn, ok, failed)


def run_gui(argv: list[str], demo: bool = False) -> int:
    app = QApplication(argv)
    app.setApplicationName("dellruggedcc")
    app.setApplicationDisplayName("Dell Rugged Control Center")
    app.setDesktopFileName(APP_ID)
    # Slightly larger hit targets: this runs on a tablet, often with gloves on.
    app.setStyleSheet(
        "QPushButton, QComboBox, QSpinBox, QLineEdit { min-height: 34px; padding: 0 10px; }"
        "QCheckBox, QRadioButton { min-height: 32px; }"
        "QListWidget::item { min-height: 44px; }"
        "QGroupBox { font-weight: bold; }"
    )
    win = MainWindow(demo=demo)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(run_gui(sys.argv))
