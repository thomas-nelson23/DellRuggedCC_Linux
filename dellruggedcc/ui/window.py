"""Main window: a navigation rail on the left, pages on the right."""

from __future__ import annotations

import sys

from PySide6.QtCore import QProcess, QSize, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QStackedWidget, QVBoxLayout, QWidget)

from .. import APP_ID, __version__, updater
from . import icons, pages, theme
from .common import run_bg
from .widgets import button, label, sep


class MainWindow(QMainWindow):
    def __init__(self, demo: bool = False):
        super().__init__()
        self.setWindowTitle("Dell Rugged Control Center" + (" (demo hardware)" if demo else ""))
        self.setWindowIcon(QIcon.fromTheme("dellruggedcc", QIcon.fromTheme("computer-laptop")))
        self.resize(1280, 800)
        self.setMinimumSize(980, 640)

        self.stack = QStackedWidget()
        self.pages = [cls(self) for cls in pages.ALL]
        for page in self.pages:
            self.stack.addWidget(page)

        central = QWidget()
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_rail())
        outer.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.pending: updater.Status | None = None
        self.go(0)
        self.timer = QTimer(self, interval=2000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()

    def _build_rail(self) -> QFrame:
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(236)
        lay = QVBoxLayout(rail)
        lay.setContentsMargins(14, 24, 14, 20)
        lay.setSpacing(4)

        brand = QHBoxLayout()
        brand.setContentsMargins(10, 0, 10, 14)
        brand.setSpacing(10)
        mark = QLabel()
        mark.setObjectName("brandmark")
        mark.setFixedSize(30, 30)
        mark.setAlignment(Qt.AlignCenter)
        mark.setPixmap(icons.pixmap("bolt", theme.ON_ACCENT, 18, 2.4))
        brand.addWidget(mark)
        brand.addWidget(label("Rugged\nControl Center", "brand"), 1)
        lay.addLayout(brand)

        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        for i, page in enumerate(self.pages):
            b = button("  " + page.title.replace("&", "&&"), "nav")
            b.setCheckable(True)
            b.setIcon(icons.icon(page.icon, theme.SOFT, theme.ACCENT))
            b.setIconSize(QSize(20, 20))
            b.clicked.connect(lambda _c=False, n=i: self.go(n))
            self.nav.addButton(b, i)
            lay.addWidget(b)
        lay.addStretch(1)

        self.toast = label("", "dim", wrap=True)
        self.toast.setContentsMargins(10, 0, 10, 6)
        lay.addWidget(self.toast)
        self._toast_timer = QTimer(self, singleShot=True)
        self._toast_timer.timeout.connect(lambda: self.toast.setText(""))

        lay.addWidget(sep())
        foot = QVBoxLayout()
        foot.setContentsMargins(10, 12, 10, 0)
        foot.setSpacing(10)
        line = QHBoxLayout()
        commit = updater.installed_commit()
        line.addWidget(label(f"Version {__version__}" + (f" ({commit[:7]})" if commit else ""), "dim"))
        line.addStretch(1)
        foot.addLayout(line)
        self.update_status = label("Updates not checked yet", "dim", wrap=True)
        foot.addWidget(self.update_status)
        self.update_btn = button("Check for updates")
        self.update_btn.clicked.connect(self._update_clicked)
        foot.addWidget(self.update_btn)
        lay.addLayout(foot)
        return rail

    # --- navigation -----------------------------------------------------------

    def go(self, index: int) -> None:
        self.nav.button(index).setChecked(True)
        self.stack.setCurrentIndex(index)
        self.refresh()

    def page(self, cls):
        return next(p for p in self.pages if isinstance(p, cls))

    def show_page(self, cls) -> None:
        self.go(self.pages.index(self.page(cls)))

    def show_bios(self, pattern: str) -> None:
        self.show_page(pages.BiosPage)
        self.page(pages.BiosPage).show_filter(pattern)

    def refresh(self) -> None:
        self.stack.currentWidget().refresh()

    # --- feedback -------------------------------------------------------------

    def say(self, text: str, ms: int = 0) -> None:
        self.toast.setText(text)
        self._toast_timer.stop()
        if ms:
            self._toast_timer.start(ms)

    def do(self, fn, what: str, done=None) -> None:
        """Run a hardware change in the background and report the outcome."""
        self.say(f"{what}…")

        def ok(result):
            self.say(f"{what}: done", 4000)
            if done:
                done(result)
            self.refresh()

        def failed(message):
            self.say(f"{what}: failed", 8000)
            QMessageBox.warning(self, what, message)
            self.refresh()

        run_bg(fn, ok, failed)

    # --- updates --------------------------------------------------------------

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
            self.update_status.setText(status.summary + " This copy runs from a git checkout, "
                                                        "so update it with git pull.")
        elif status.update_available:
            self.pending = status
            self.update_btn.setText("Update now")
            self.update_btn.setProperty("kind", "primary")
            self.update_btn.style().unpolish(self.update_btn)
            self.update_btn.style().polish(self.update_btn)

    def _updated(self, commit: str):
        self.pending = None
        self.update_status.setText(f"Updated to {commit[:7]}. Restart to use the new version.")
        self.update_btn.setText("Check for updates")
        self.update_btn.setEnabled(True)
        if QMessageBox.question(self, "Update installed",
                                "The update is installed. Restart the app now?") == QMessageBox.Yes:
            cmd = updater.restart_command()
            QProcess.startDetached(cmd[0], cmd[1:])
            self.close()

    def _update_failed(self, message: str):
        self.update_btn.setEnabled(True)
        self.update_status.setText(message)


def run_gui(argv: list[str], demo: bool = False) -> int:
    app = QApplication(argv)
    app.setApplicationName("dellruggedcc")
    app.setApplicationDisplayName("Dell Rugged Control Center")
    app.setDesktopFileName(APP_ID)
    theme.apply(app)
    win = MainWindow(demo=demo)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(run_gui(sys.argv))
