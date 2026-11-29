"""Smoke test: every page builds, refreshes, and drives the fake hardware."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QThreadPool  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from dellruggedcc import battery, lights, radios, thermal  # noqa: E402
from dellruggedcc.ui import pages  # noqa: E402
from dellruggedcc.ui.window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def app():
    from dellruggedcc.ui import theme

    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


def settle(app):
    QThreadPool.globalInstance().waitForDone(5000)
    for _ in range(5):
        app.processEvents()


def test_pages_drive_hardware(app):
    win = MainWindow(demo=True)
    for i in range(len(win.pages)):
        win.go(i)
        app.processEvents()

    bat = win.page(pages.BatteryPage)
    ui = bat.charge["BAT0"]
    ui["mode"].buttons["Fast"].click()
    settle(app)
    assert battery.charge_modes("BAT0")[1] == "Fast"
    ui["start"].setValue(70)
    ui["end"].setValue(72)  # too close: the page widens the gap before writing
    bat._set_limits("BAT0")
    settle(app)
    assert battery.thresholds("BAT0") == (67, 72)
    assert battery.charge_modes("BAT0")[1] == "Custom"

    th = win.page(pages.ThermalPage)
    th.combo.buttons["cool"].click()
    settle(app)
    assert thermal.profiles()[1] == "cool"

    rp = win.page(pages.RadiosPage)
    assert rp.rows["gps"][0].isHidden()  # no GPS switch on the fake device
    rp.rows["bluetooth"][0].click()
    settle(app)
    assert radios.by_type()["bluetooth"][0].soft

    ov = win.page(pages.OverviewPage)
    win.show_page(pages.OverviewPage)
    assert set(ov.battery_cards) == {"BAT0", "BAT1"}
    ov.kbd_levels.buttons[2].click()
    settle(app)
    assert lights.keyboard().brightness() == 2
    ov.kbd_levels.buttons[1].click()
    settle(app)
    assert ov.profile.current() == "cool"  # reflects the change made on the Thermal page

    kb = win.page(pages.KeyboardPage)
    kb._toggle()
    settle(app)
    assert lights.keyboard().brightness() == 0
    kb._toggle()
    settle(app)
    assert lights.keyboard().brightness() == 1

    bp = win.page(pages.BiosPage)
    win.show_bios("touch|glove")
    settle(app)
    assert [a.name for a in bp.shown] == ["TouchscreenMode"]
    win.close()
