import pytest

from dellruggedcc import actions, battery, bios, lights, privileged, radios, stealth, sysfs, thermal


def test_parse_choices():
    assert sysfs.parse_choices("Trickle Fast [Standard] Custom") == (
        ["Trickle", "Fast", "Standard", "Custom"], "Standard")
    assert sysfs.parse_choices(None) == ([], None)


def test_both_batteries_are_read():
    bats = {b.name: b for b in battery.batteries()}
    assert set(bats) == {"BAT0", "BAT1"}
    b0 = bats["BAT0"]
    assert b0.capacity == 78 and b0.status == "Discharging"
    assert b0.health == 99
    assert b0.minutes_left == round(60 * 27.9 / 9.4)
    assert bats["BAT1"].minutes_left is None
    assert battery.ac_online() is False
    assert len(battery.usb_c_sources()) == 2


def test_removed_battery_is_reported_absent(fake_hw):
    (fake_hw / "sys/class/power_supply/BAT1/present").write_text("0\n")
    assert battery.read_battery("BAT1").present is False


def test_charge_mode_and_limits(fake_hw):
    modes, current = battery.charge_modes("BAT0")
    assert "Custom" in modes and current == "Standard"
    assert battery.charge_modes("BAT1") == ([], None)  # degrades, no crash
    assert battery.thresholds("BAT1") is None
    assert battery.clamp_thresholds(90, 60) == (55, 60)
    assert battery.clamp_thresholds(10, 300) == (50, 100)
    assert battery.set_thresholds("BAT0", 60, 80) == (60, 80)
    assert battery.thresholds("BAT0") == (60, 80)


def test_lights(fake_hw):
    disp, kbd = lights.display(), lights.keyboard()
    assert disp.name == "intel_backlight" and disp.percent() == 50
    disp.set_percent(25)
    assert disp.brightness() == 24000
    kbd.set(99)  # clamped to max
    assert kbd.brightness() == 2
    assert lights.kbd_timeout() == "10s"


def test_thermal_and_sensors():
    choices, current = thermal.profiles()
    assert current == "balanced" and "cool" in choices
    thermal.set_profile("quiet")
    assert thermal.profiles()[1] == "quiet"
    readings = thermal.sensors()
    assert any(r.kind == "fan" and r.value == 2890 for r in readings)
    assert any(r.label == "CPU" and r.value == 51.0 for r in readings)
    assert thermal.system_info()["Model"].startswith("Latitude 7230")


def test_radios():
    groups = radios.by_type()
    assert len(groups["wlan"]) == 2 and "gps" not in groups
    radios.set_type_blocked("wlan", True)
    assert all(r.soft for r in radios.by_type()["wlan"])
    radios.set_all_blocked(True)
    assert radios.all_blocked()


def test_stealth_round_trip():
    disp, kbd = lights.display(), lights.keyboard()
    before = (disp.brightness(), kbd.brightness(), [r.soft for r in radios.radios()])
    assert stealth.enable({"display": True, "display_percent": 3, "keyboard": True, "radios": True}) == []
    assert stealth.is_active()
    assert kbd.brightness() == 0 and disp.percent() == 3 and radios.all_blocked()
    assert stealth.disable() == []
    assert not stealth.is_active()
    assert (disp.brightness(), kbd.brightness(), [r.soft for r in radios.radios()]) == before


def test_actions():
    kbd = lights.keyboard()
    for expected in (2, 0, 1):
        actions.run("kbd-cycle")
        assert kbd.brightness() == expected
    actions.run("profile-cycle")
    assert thermal.profiles()[1] == "performance"


def test_bios_load_and_set():
    state = bios.load()
    attr = state.attributes["ThermalManagement"]
    assert attr.possible == ["Optimized", "Cool", "Quiet", "UltraPerformance"]
    assert [a.name for a in state.matching("touch|glove")] == ["TouchscreenMode"]
    bios.set_attribute("ThermalManagement", "Quiet")
    assert bios.load().attributes["ThermalManagement"].current == "Quiet"
    for name, bad in (("ThermalManagement", "Turbo"), ("CustomChargeStart", "20"), ("NoSuchThing", "x")):
        with pytest.raises(privileged.WriteError):
            bios.set_attribute(name, bad)
