"""Batteries, power sources and Dell charge modes."""

from __future__ import annotations

from dataclasses import dataclass

from . import privileged, sysfs

PS = "/sys/class/power_supply"

# Names used by the kernel's dell-laptop driver -> names Dell uses in its UI.
CHARGE_MODE_LABELS = {
    "Standard": "Standard",
    "Fast": "ExpressCharge (fast)",
    "Trickle": "Primarily AC use",
    "Adaptive": "Adaptive",
    "Custom": "Custom (start/stop limits)",
    "Long_Life": "Long life",
}

# Limits enforced by Dell firmware for custom charging.
START_MIN, START_MAX = 50, 95
END_MIN, END_MAX = 55, 100
MIN_GAP = 5


@dataclass
class Battery:
    name: str
    present: bool
    status: str = "Unknown"
    capacity: int | None = None
    energy_now: float | None = None  # Wh
    energy_full: float | None = None  # Wh
    energy_design: float | None = None  # Wh
    power: float | None = None  # W
    voltage: float | None = None  # V
    cycles: int | None = None
    temp: float | None = None  # degrees C
    manufacturer: str = ""
    model: str = ""
    serial: str = ""
    technology: str = ""

    @property
    def health(self) -> int | None:
        if self.energy_full and self.energy_design:
            return round(100 * self.energy_full / self.energy_design)
        return None

    @property
    def minutes_left(self) -> int | None:
        """Minutes until empty (discharging) or full (charging)."""
        if not self.power or self.power < 0.05 or self.energy_now is None:
            return None
        if self.status == "Discharging":
            return round(60 * self.energy_now / self.power)
        if self.status == "Charging" and self.energy_full:
            return round(60 * max(0.0, self.energy_full - self.energy_now) / self.power)
        return None


def _micro(base: str, name: str) -> float | None:
    v = sysfs.read_int(f"{base}/{name}")
    return None if v is None else v / 1e6


def battery_names() -> list[str]:
    return [n for n in sysfs.ls(PS) if sysfs.read(f"{PS}/{n}/type") == "Battery" and n.startswith("BAT")]


def read_battery(name: str) -> Battery:
    base = f"{PS}/{name}"
    present = sysfs.read(f"{base}/present", "1") == "1"
    bat = Battery(name=name, present=present)
    if not present:
        return bat
    bat.status = sysfs.read(f"{base}/status", "Unknown")
    bat.capacity = sysfs.read_int(f"{base}/capacity")
    bat.voltage = _micro(base, "voltage_now")
    if sysfs.exists(f"{base}/energy_now"):
        bat.energy_now = _micro(base, "energy_now")
        bat.energy_full = _micro(base, "energy_full")
        bat.energy_design = _micro(base, "energy_full_design")
        bat.power = _micro(base, "power_now")
    else:  # some batteries report charge (Ah) instead of energy (Wh)
        volts = _micro(base, "voltage_min_design") or bat.voltage or 0.0

        def wh(attr: str) -> float | None:
            v = _micro(base, attr)
            return None if v is None else v * volts

        bat.energy_now, bat.energy_full = wh("charge_now"), wh("charge_full")
        bat.energy_design = wh("charge_full_design")
        amps = _micro(base, "current_now")
        if amps is not None and bat.voltage:
            bat.power = abs(amps) * bat.voltage
    if bat.power is not None:
        bat.power = abs(bat.power)
    bat.cycles = sysfs.read_int(f"{base}/cycle_count")
    temp = sysfs.read_int(f"{base}/temp")  # tenths of a degree
    if temp is None:
        for hw in sysfs.ls(f"{base}/hwmon") or [h for h in sysfs.ls(base) if h.startswith("hwmon")]:
            for d in (f"{base}/hwmon/{hw}", f"{base}/{hw}"):
                milli = sysfs.read_int(f"{d}/temp1_input")
                if milli is not None:
                    temp = milli // 100
                    break
    bat.temp = None if temp is None else temp / 10
    bat.manufacturer = sysfs.read(f"{base}/manufacturer", "")
    bat.model = sysfs.read(f"{base}/model_name", "")
    bat.serial = sysfs.read(f"{base}/serial_number", "")
    bat.technology = sysfs.read(f"{base}/technology", "")
    return bat


def batteries() -> list[Battery]:
    return [read_battery(n) for n in battery_names()]


def ac_online() -> bool | None:
    for n in sysfs.ls(PS):
        if sysfs.read(f"{PS}/{n}/type") == "Mains":
            return sysfs.read(f"{PS}/{n}/online") == "1"
    return None


def usb_c_sources() -> list[tuple[str, bool]]:
    return [
        (n, sysfs.read(f"{PS}/{n}/online") == "1")
        for n in sysfs.ls(PS)
        if sysfs.read(f"{PS}/{n}/type") == "USB"
    ]


# --- charge modes -----------------------------------------------------------


def _mode_file(name: str) -> str | None:
    for attr in ("charge_types", "charge_type"):
        if sysfs.exists(f"{PS}/{name}/{attr}"):
            return f"{PS}/{name}/{attr}"
    return None


def charge_modes(name: str) -> tuple[list[str], str | None]:
    """Available charge modes and the active one. Empty list if unsupported."""
    f = _mode_file(name)
    if not f:
        return [], None
    choices, current = sysfs.parse_choices(sysfs.read(f))
    if current is None and len(choices) == 1:  # old single-value charge_type
        return [], choices[0]
    return choices, current


def set_charge_mode(name: str, mode: str) -> None:
    f = _mode_file(name)
    if not f:
        raise privileged.WriteError("This battery does not expose charge modes.")
    privileged.write(f, mode)


def thresholds(name: str) -> tuple[int, int] | None:
    start = sysfs.read_int(f"{PS}/{name}/charge_control_start_threshold")
    end = sysfs.read_int(f"{PS}/{name}/charge_control_end_threshold")
    if start is None or end is None:
        return None
    return start, end


def clamp_thresholds(start: int, end: int) -> tuple[int, int]:
    end = max(END_MIN, min(END_MAX, end))
    start = max(START_MIN, min(START_MAX, start, end - MIN_GAP))
    return start, end


def set_thresholds(name: str, start: int, end: int) -> tuple[int, int]:
    start, end = clamp_thresholds(start, end)
    old = thresholds(name)
    writes = [("end", end), ("start", start)]
    if old and end < old[1]:  # shrinking: lower the start first so the gap stays valid
        writes.reverse()
    for which, value in writes:
        privileged.write(f"{PS}/{name}/charge_control_{which}_threshold", value)
    return start, end
