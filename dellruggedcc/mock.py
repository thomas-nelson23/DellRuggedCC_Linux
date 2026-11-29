"""Builds a fake /sys tree shaped like a Latitude 7230 Rugged Extreme.

Used by ``dellruggedcc --demo`` and the test suite, so the app can be tried
and tested on any machine without touching real hardware.
"""

from __future__ import annotations

from pathlib import Path


def build(root: Path) -> Path:
    def w(rel: str, content) -> None:
        p = root / rel.lstrip("/")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"{content}\n")

    ps = "/sys/class/power_supply"
    for name, cap, status, now, full in (("BAT0", 78, "Discharging", 27_900_000, 35_300_000),
                                         ("BAT1", 100, "Full", 34_100_000, 34_100_000)):
        b = f"{ps}/{name}"
        for k, v in {
            "type": "Battery", "present": 1, "status": status, "capacity": cap,
            "energy_now": now, "energy_full": full, "energy_full_design": 35_600_000,
            "power_now": 9_400_000 if status == "Discharging" else 0, "voltage_now": 7_912_000,
            "cycle_count": 41, "manufacturer": "BYD", "model_name": "DELL 4N1K16B",
            "serial_number": "1234", "technology": "Li-poly",
        }.items():
            w(f"{b}/{k}", v)
    w(f"{ps}/BAT0/charge_types", "Trickle Fast [Standard] Adaptive Custom")
    w(f"{ps}/BAT0/charge_control_start_threshold", 50)
    w(f"{ps}/BAT0/charge_control_end_threshold", 90)
    w(f"{ps}/AC/type", "Mains")
    w(f"{ps}/AC/online", 0)
    for i in (1, 2):
        w(f"{ps}/ucsi-source-psy-USBC000:00{i}/type", "USB")
        w(f"{ps}/ucsi-source-psy-USBC000:00{i}/online", 0)

    w("/sys/class/leds/dell::kbd_backlight/brightness", 1)
    w("/sys/class/leds/dell::kbd_backlight/max_brightness", 2)
    w("/sys/class/leds/dell::kbd_backlight/stop_timeout", "10s")
    w("/sys/class/backlight/intel_backlight/brightness", 48000)
    w("/sys/class/backlight/intel_backlight/max_brightness", 96000)

    w("/sys/firmware/acpi/platform_profile", "balanced")
    w("/sys/firmware/acpi/platform_profile_choices", "cool quiet balanced performance")

    for i, (name, rtype, soft) in enumerate((("dell-wifi", "wlan", 0), ("hci0", "bluetooth", 0),
                                             ("dell-wwan", "wwan", 1), ("phy0", "wlan", 0))):
        w(f"/sys/class/rfkill/rfkill{i}/name", name)
        w(f"/sys/class/rfkill/rfkill{i}/type", rtype)
        w(f"/sys/class/rfkill/rfkill{i}/soft", soft)
        w(f"/sys/class/rfkill/rfkill{i}/hard", 0)

    hw = "/sys/class/hwmon"
    w(f"{hw}/hwmon0/name", "dell_smm")
    w(f"{hw}/hwmon0/fan1_input", 2890)
    w(f"{hw}/hwmon0/fan1_label", "Processor Fan")
    for i, (label, t) in enumerate((("CPU", 51000), ("Ambient", 38000), ("SODIMM", 41000)), 1):
        w(f"{hw}/hwmon0/temp{i}_input", t)
        w(f"{hw}/hwmon0/temp{i}_label", label)
    w(f"{hw}/hwmon1/name", "coretemp")
    w(f"{hw}/hwmon1/temp1_input", 53000)
    w(f"{hw}/hwmon1/temp1_label", "Package id 0")
    w(f"{hw}/hwmon2/name", "nvme")
    w(f"{hw}/hwmon2/temp1_input", 36850)
    w(f"{hw}/hwmon2/temp1_label", "Composite")

    fw = "/sys/class/firmware-attributes/dell-wmi-sysman"
    w(f"{fw}/attributes/pending_reboot", 0)
    w(f"{fw}/authentication/Admin/is_enabled", 0)
    w(f"{fw}/authentication/Admin/current_password", "")
    enums = {
        "PrimaryBattChargeCfg": ("Primary Battery Charge Configuration", "Standard",
                                 "Standard;Express;PrimAcUse;Adaptive;Custom"),
        "ThermalManagement": ("Thermal Management", "Optimized", "Optimized;Cool;Quiet;UltraPerformance"),
        "StealthMode": ("Stealth Mode Control", "Disabled", "Disabled;Enabled"),
        "TouchscreenMode": ("Touchscreen Mode", "Finger", "Finger;Glove;Stylus"),
        "RuggedProgrammableButton1": ("Programmable Button P1", "Enabled", "Disabled;Enabled"),
        "KbdBacklightTimeoutAc": ("Keyboard Backlight Timeout on AC", "10s", "5s;10s;15s;30s;1m;5m;Never"),
        "WirelessLan": ("WLAN", "Enabled", "Disabled;Enabled"),
        "Gps": ("GPS Radio", "Enabled", "Disabled;Enabled"),
        "WakeOnLan": ("Wake on LAN", "Disabled", "Disabled;LanOnly;LanWithPxeBoot"),
    }
    for name, (label, cur, possible) in enums.items():
        w(f"{fw}/attributes/{name}/type", "enumeration")
        w(f"{fw}/attributes/{name}/display_name", label)
        w(f"{fw}/attributes/{name}/current_value", cur)
        w(f"{fw}/attributes/{name}/default_value", cur)
        w(f"{fw}/attributes/{name}/possible_values", possible + ";")
    for name, label, cur, lo, hi in (("CustomChargeStart", "Custom Charge Start", 50, 50, 95),
                                     ("CustomChargeStop", "Custom Charge Stop", 90, 55, 100)):
        w(f"{fw}/attributes/{name}/type", "integer")
        w(f"{fw}/attributes/{name}/display_name", label)
        w(f"{fw}/attributes/{name}/current_value", cur)
        w(f"{fw}/attributes/{name}/min_value", lo)
        w(f"{fw}/attributes/{name}/max_value", hi)
    w(f"{fw}/attributes/Asset/type", "string")
    w(f"{fw}/attributes/Asset/display_name", "Asset Tag")
    w(f"{fw}/attributes/Asset/current_value", "")
    w(f"{fw}/attributes/Asset/min_length", 0)
    w(f"{fw}/attributes/Asset/max_length", 64)

    dmi = "/sys/class/dmi/id"
    w(f"{dmi}/product_name", "Latitude 7230 Rugged Extreme Tablet")
    w(f"{dmi}/sys_vendor", "Dell Inc.")
    w(f"{dmi}/bios_version", "1.30.0")
    w(f"{dmi}/bios_date", "08/14/2026")
    w("/proc/sys/kernel/osrelease", "7.3.5-2-cachyos")
    w("/proc/loadavg", "0.42 0.37 0.31 1/912 4242")
    w("/proc/meminfo", "MemTotal:       16212345 kB\nMemAvailable:   11034567 kB")
    w("/proc/uptime", "93784.12 700000.00")
    w("/proc/bus/input/devices", "")
    return root
