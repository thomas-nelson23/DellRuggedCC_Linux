"""The root helper must refuse everything that is not explicitly allowed."""

import pytest

from dellruggedcc import helper


def write(root, path, value):
    helper.sysfs_write(path, value, root=str(root))


def test_allowed_writes(fake_hw):
    write(fake_hw, "/sys/class/power_supply/BAT0/charge_types", "Custom")
    write(fake_hw, "/sys/class/power_supply/BAT0/charge_control_end_threshold", "80")
    write(fake_hw, "/sys/class/leds/dell::kbd_backlight/brightness", "2")
    write(fake_hw, "/sys/class/backlight/intel_backlight/brightness", "1000")
    write(fake_hw, "/sys/firmware/acpi/platform_profile", "cool")
    write(fake_hw, "/sys/class/rfkill/rfkill0/soft", "1")
    assert (fake_hw / "sys/firmware/acpi/platform_profile").read_text() == "cool"


@pytest.mark.parametrize("path,value", [
    ("/etc/shadow", "x"),
    ("/sys/class/power_supply/BAT0/../../../../etc/passwd", "x"),
    ("/sys/class/power_supply/BAT0/status", "Full"),
    ("/sys/class/power_supply/BAT0/charge_types", "Bogus"),
    ("/sys/class/power_supply/BAT0/charge_control_end_threshold", "101"),
    ("/sys/class/power_supply/BAT0/charge_control_end_threshold", "80\n0"),
    ("/sys/class/leds/dell::kbd_backlight/brightness", "3"),
    ("/sys/class/leds/input3::capslock/brightness", "1"),
    ("/sys/class/backlight/intel_backlight/brightness", "999999"),
    ("/sys/firmware/acpi/platform_profile", "ludicrous"),
    ("/sys/class/rfkill/rfkill0/soft", "2"),
    ("/sys/class/rfkill/rfkill99/soft", "1"),
])
def test_refused_writes(fake_hw, path, value):
    with pytest.raises(helper.Refused):
        write(fake_hw, path, value)


def test_symlink_escape_is_refused(fake_hw, tmp_path):
    target = tmp_path / "outside"
    target.write_text("safe")
    led = fake_hw / "sys/class/backlight/evil"
    led.mkdir()
    (led / "max_brightness").write_text("10")
    (led / "brightness").symlink_to(target)
    with pytest.raises(helper.Refused):
        write(fake_hw, "/sys/class/backlight/evil/brightness", "5")
    assert target.read_text() == "safe"


def test_modes_are_separate(fake_hw, capsys):
    # The everyday helper must not be able to write BIOS settings, and vice versa.
    assert helper.main(["drcc-helper", "bios-set", "StealthMode", "Enabled"]) == 2
    assert helper.main(["drcc-bios-helper", "write", "/sys/class/rfkill/rfkill0/soft", "1"]) == 2
    assert helper.main(["drcc-bios-helper", "bios-dump"]) == 2
    capsys.readouterr()


def test_bios_password_is_cleared(fake_hw):
    pw = fake_hw / "sys/class/firmware-attributes/dell-wmi-sysman/authentication/Admin/current_password"
    helper.bios_set("StealthMode", "Enabled", password="hunter2", root=str(fake_hw))
    assert pw.read_text() == ""
    assert helper.bios_dump(str(fake_hw))["attributes"]["StealthMode"]["current_value"] == "Enabled"
