"""Render every page against demo hardware to PNG files (for docs and checks)."""
import os, sys, tempfile
from pathlib import Path

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
tmp = tempfile.mkdtemp()
os.environ.update(DRCC_SYSFS_ROOT=tmp, XDG_STATE_HOME=tmp + "/h", XDG_CONFIG_HOME=tmp + "/h",
                  QT_QPA_PLATFORM="offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dellruggedcc import mock
mock.build(Path(tmp))
from PySide6.QtWidgets import QApplication
from dellruggedcc.ui.window import MainWindow
from dellruggedcc.ui import theme
app = QApplication([]); theme.apply(app)
win = MainWindow(demo=True); win.resize(1280, 800); win.show()
for i, page in enumerate(win.pages):
    win.go(i)
    if hasattr(page, "state") and page.table is not None:
        from dellruggedcc import bios
        page.state = bios.load(); page._show()
    app.processEvents()
    win.grab().save(str(out / f"{i}-{type(page).__name__}.png"))
print("ok")
from dellruggedcc.ui.pages import BiosEditDialog, BiosPage
bp = win.page(BiosPage)
dlg = BiosEditDialog(win, bp.state.attributes["ThermalManagement"]); dlg.show(); app.processEvents()
dlg.grab().save(str(out / "dialog-bios-edit.png"))
