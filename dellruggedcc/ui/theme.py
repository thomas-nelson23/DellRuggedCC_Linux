"""The "Field Dark" look: graphite surfaces, amber accent, large type.

Everything visual lives here so pages only describe structure.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from string import Template

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

GROUND = "#14161A"
RAIL = "#191C20"
SURFACE = "#1E2126"
RAISED = "#272B31"
BORDER = "#2F343B"
LINE = "#2A2F36"
CONTROL = "#3A4048"
TEXT = "#F2F3F5"
SOFT = "#C9CED6"
DIM = "#A8AEB8"
ACCENT = "#FFB703"
ON_ACCENT = "#14161A"

BODY_FONT = "Inter"
HEAD_FONT = "Space Grotesk"
FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"

_QSS = Template("""
QMainWindow, QDialog { background: $GROUND; }
QWidget { color: $TEXT; font-family: "$BODY"; font-size: 15px; }
QLabel { background: transparent; }
QToolTip { background: $RAISED; color: $TEXT; border: 1px solid $CONTROL; padding: 6px; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }

QFrame#rail { background: $RAIL; border: none; border-right: 1px solid $LINE; }
QFrame#card { background: $SURFACE; border: 1px solid $BORDER; border-radius: 16px; }
QFrame#well { background: $RAISED; border: none; border-radius: 12px; }
QFrame#sep { background: $LINE; border: none; min-height: 1px; max-height: 1px; }
QLabel#brandmark { background: $ACCENT; border-radius: 8px; }
QLabel#iconwell { background: $RAISED; border-radius: 10px; }

QLabel[role="h1"] { font-family: "$HEAD"; font-size: 30px; font-weight: 700; }
QLabel[role="h2"] { font-size: 16px; font-weight: 600; }
QLabel[role="brand"] { font-family: "$HEAD"; font-size: 16px; font-weight: 700; }
QLabel[role="caps"] { font-size: 13px; font-weight: 600; color: $DIM; }
QLabel[role="dim"] { color: $DIM; font-size: 14px; }
QLabel[role="soft"] { color: $SOFT; }
QLabel[role="strong"] { font-weight: 600; }
QLabel[role="hero"] { font-family: "$HEAD"; font-size: 64px; font-weight: 500; }
QLabel[role="big"] { font-family: "$HEAD"; font-size: 40px; font-weight: 500; }
QLabel[role="value"] { font-family: "$HEAD"; font-size: 22px; font-weight: 500; }
QLabel[role="pill"] { border: 1px solid #4A515B; border-radius: 13px; padding: 0 12px;
                      min-height: 24px; max-height: 24px; font-size: 13px; font-weight: 600; }
QLabel[role="pill"][tone="accent"] { color: $ACCENT; border-color: #8A6A12; }

QPushButton { background: transparent; border: 1px solid $CONTROL; border-radius: 10px;
              min-height: 44px; padding: 0 18px; font-weight: 500; }
QPushButton:hover { background: $RAISED; }
QPushButton:pressed { background: $CONTROL; }
QPushButton:disabled { color: #7B828D; border-color: $BORDER; }
QPushButton[kind="primary"] { background: $ACCENT; color: $ON_ACCENT; border-color: $ACCENT; font-weight: 700; }
QPushButton[kind="primary"]:hover { background: #FFC533; }
QPushButton[kind="primary"]:disabled { background: $CONTROL; border-color: $CONTROL; color: #7B828D; }
QPushButton[kind="stealth"] { border: 2px solid $ACCENT; border-radius: 14px; color: $ACCENT;
                              min-height: 52px; padding: 0 20px; font-size: 16px; font-weight: 600; }
QPushButton[kind="stealth"]:hover { background: #2A2613; }
QPushButton[kind="stealth"]:checked { background: $ACCENT; color: $ON_ACCENT; }
QPushButton[kind="seg"] { border-radius: 12px; min-height: 48px; padding: 0 10px; }
QPushButton[kind="seg"]:checked { background: $ACCENT; color: $ON_ACCENT; border-color: $ACCENT; font-weight: 700; }
QPushButton[kind="nav"] { border: none; border-radius: 10px; min-height: 48px; padding: 0 12px;
                          text-align: left; color: $SOFT; }
QPushButton[kind="nav"]:hover { background: #20242A; }
QPushButton[kind="nav"]:checked { background: #33290F; color: $ACCENT; font-weight: 600; }

QProgressBar { background: $BORDER; border: none; border-radius: 7px; min-height: 14px; max-height: 14px; }
QProgressBar::chunk { background: $ACCENT; border-radius: 7px; }
QProgressBar[tone="neutral"]::chunk { background: $TEXT; }

QSlider { min-height: 36px; }
QSlider::groove:horizontal { height: 10px; background: $BORDER; border-radius: 5px; }
QSlider::sub-page:horizontal { background: $ACCENT; border-radius: 5px; }
QSlider::handle:horizontal { width: 24px; height: 24px; margin: -11px 0; border-radius: 16px;
                             background: $TEXT; border: 4px solid $ACCENT; }
QSlider::sub-page:horizontal:disabled { background: $CONTROL; }
QSlider::handle:horizontal:disabled { border-color: $CONTROL; background: $DIM; }

QLineEdit, QComboBox, QSpinBox { background: $RAISED; border: 1px solid $CONTROL; border-radius: 10px;
                                 min-height: 44px; padding: 0 12px; selection-background-color: $ACCENT;
                                 selection-color: $ON_ACCENT; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border-color: $ACCENT; }
QComboBox::drop-down { border: none; width: 36px; }
QComboBox::down-arrow { image: url($ARROWS/down.svg); width: 18px; height: 18px; }
QComboBox QAbstractItemView { background: $RAISED; border: 1px solid $CONTROL; outline: none;
                              selection-background-color: #4A3B10; selection-color: $TEXT; }
QComboBox QAbstractItemView::item { min-height: 40px; padding: 0 10px; }
QSpinBox::up-button, QSpinBox::down-button { border: none; width: 32px; background: transparent; }
QSpinBox::up-arrow { image: url($ARROWS/up.svg); width: 16px; height: 16px; }
QSpinBox::down-arrow { image: url($ARROWS/down.svg); width: 16px; height: 16px; }

QTableWidget { background: transparent; alternate-background-color: #22262B; border: none;
               gridline-color: transparent; outline: none; }
QTableWidget::item { padding: 6px 8px; border: none; border-bottom: 1px solid $LINE; }
QTableWidget::item:selected { background: #4A3B10; color: $TEXT; }
QHeaderView { background: transparent; }
QHeaderView::section { background: transparent; color: $DIM; border: none; border-bottom: 1px solid $CONTROL;
                       padding: 10px 8px; font-size: 13px; font-weight: 600; }
QTableCornerButton::section { background: transparent; border: none; }

QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical { background: $CONTROL; border-radius: 4px; min-height: 40px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 2px; }
QScrollBar::handle:horizontal { background: $CONTROL; border-radius: 4px; min-width: 40px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QMessageBox QLabel { font-size: 15px; }
QDialogButtonBox QPushButton, QMessageBox QPushButton { min-width: 96px; }
""")

_ARROW = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="%s" '
          'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="%s"/></svg>')


def _arrow_dir() -> str:
    """QSS can only take arrow images from files, so write two tiny SVGs."""
    d = Path(tempfile.mkdtemp(prefix="dellruggedcc-theme-"))
    (d / "down.svg").write_text(_ARROW % (SOFT, "M6 9l6 6 6-6"))
    (d / "up.svg").write_text(_ARROW % (SOFT, "M6 15l6-6 6 6"))
    return d.as_posix()


def apply(app: QApplication) -> None:
    for ttf in sorted(FONT_DIR.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(ttf))
    app.setStyle("Fusion")  # a neutral base, so the look is the same under any desktop theme
    font = QFont(BODY_FONT)
    font.setPixelSize(15)
    app.setFont(font)

    pal = QPalette()
    for role, color in (
        (QPalette.Window, GROUND), (QPalette.Base, RAISED), (QPalette.AlternateBase, SURFACE),
        (QPalette.Button, SURFACE), (QPalette.WindowText, TEXT), (QPalette.Text, TEXT),
        (QPalette.ButtonText, TEXT), (QPalette.ToolTipBase, RAISED), (QPalette.ToolTipText, TEXT),
        (QPalette.Highlight, ACCENT), (QPalette.HighlightedText, ON_ACCENT),
        (QPalette.PlaceholderText, "#8A919C"), (QPalette.Link, ACCENT),
    ):
        pal.setColor(role, QColor(color))
    app.setPalette(pal)

    app.setStyleSheet(_QSS.substitute(
        GROUND=GROUND, RAIL=RAIL, SURFACE=SURFACE, RAISED=RAISED, BORDER=BORDER, LINE=LINE,
        CONTROL=CONTROL, TEXT=TEXT, SOFT=SOFT, DIM=DIM, ACCENT=ACCENT, ON_ACCENT=ON_ACCENT,
        BODY=BODY_FONT, HEAD=HEAD_FONT, ARROWS=_arrow_dir()))
