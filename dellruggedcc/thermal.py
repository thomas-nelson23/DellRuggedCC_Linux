"""Thermal profiles, sensors and general system health."""

from __future__ import annotations

import shutil
from dataclasses import dataclass

from . import privileged, sysfs

PROFILE = "/sys/firmware/acpi/platform_profile"

PROFILE_LABELS = {
    "cool": "Cool",
    "quiet": "Quiet",
    "balanced": "Balanced",
    "balanced-performance": "Balanced+",
    "performance": "Performance",
    "low-power": "Low power",
    "custom": "Custom",
}


def profiles() -> tuple[list[str], str | None]:
    choices = (sysfs.read(PROFILE + "_choices") or "").split()
    return choices, sysfs.read(PROFILE)


def set_profile(name: str) -> None:
    privileged.write(PROFILE, name)


@dataclass
class Reading:
    chip: str
    label: str
    kind: str  # "temp" or "fan"
    value: float

    @property
    def text(self) -> str:
        return f"{self.value:.0f} RPM" if self.kind == "fan" else f"{self.value:.1f} °C"


def sensors() -> list[Reading]:
    out: list[Reading] = []
    for hw in sysfs.ls("/sys/class/hwmon"):
        base = f"/sys/class/hwmon/{hw}"
        chip = sysfs.read(f"{base}/name", hw)
        for f in sysfs.ls(base):
            if not f.endswith("_input"):
                continue
            stem = f[: -len("_input")]
            kind = "temp" if stem.startswith("temp") else "fan" if stem.startswith("fan") else None
            raw = sysfs.read_int(f"{base}/{f}")
            if kind is None or raw is None:
                continue
            label = sysfs.read(f"{base}/{stem}_label") or stem
            out.append(Reading(chip, label, kind, raw / 1000 if kind == "temp" else raw))
    return out


def headline(readings: list[Reading] | None = None) -> tuple[float | None, float | None]:
    """The two numbers worth showing at a glance: fan speed (RPM) and CPU temperature."""
    readings = sensors() if readings is None else readings
    fans = [r for r in readings if r.kind == "fan"]
    temps = [r for r in readings if r.kind == "temp"]
    cpu = (next((r for r in temps if r.label.upper() == "CPU"), None)
           or next((r for r in temps if r.chip == "coretemp"), None)
           or (temps[0] if temps else None))
    return (fans[0].value if fans else None), (cpu.value if cpu else None)


def system_info() -> dict[str, str]:
    dmi = "/sys/class/dmi/id"
    info = {
        "Model": sysfs.read(f"{dmi}/product_name", "Unknown"),
        "Vendor": sysfs.read(f"{dmi}/sys_vendor", ""),
        "BIOS version": sysfs.read(f"{dmi}/bios_version", ""),
        "BIOS date": sysfs.read(f"{dmi}/bios_date", ""),
        "Kernel": (sysfs.read("/proc/sys/kernel/osrelease") or ""),
    }
    return {k: v for k, v in info.items() if v}


def health() -> dict[str, str]:
    out: dict[str, str] = {}
    load = (sysfs.read("/proc/loadavg") or "").split()
    if len(load) >= 3:
        out["Load average"] = " / ".join(load[:3])
    mem = {}
    for line in (sysfs.read("/proc/meminfo") or "").splitlines():
        key, _, rest = line.partition(":")
        if rest.split():
            mem[key] = int(rest.split()[0])
    if "MemTotal" in mem and "MemAvailable" in mem:
        used = (mem["MemTotal"] - mem["MemAvailable"]) / 1048576
        out["Memory"] = f"{used:.1f} of {mem['MemTotal'] / 1048576:.1f} GiB used"
    try:
        du = shutil.disk_usage("/")
        out["Root filesystem"] = f"{du.used / 2**30:.0f} of {du.total / 2**30:.0f} GiB used"
    except OSError:
        pass
    up = (sysfs.read("/proc/uptime") or "").split()
    if up:
        secs = int(float(up[0]))
        out["Uptime"] = f"{secs // 86400}d {secs % 86400 // 3600}h {secs % 3600 // 60}m"
    return out
