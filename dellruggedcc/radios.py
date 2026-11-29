"""Radio kill switches (Wi-Fi, Bluetooth, WWAN, GPS) through rfkill."""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass

from . import privileged, sysfs

RFKILL = "/sys/class/rfkill"
TYPE_LABELS = {"wlan": "Wi-Fi", "bluetooth": "Bluetooth", "wwan": "Mobile broadband (WWAN)",
               "gps": "GPS", "nfc": "NFC", "uwb": "UWB", "wimax": "WiMAX", "fm": "FM"}
MAIN_TYPES = ["wlan", "bluetooth", "wwan", "gps"]
_OP_CHANGE = 2


@dataclass
class Radio:
    index: int
    name: str
    type: str
    soft: bool  # blocked in software (what we can toggle)
    hard: bool  # blocked by a hardware switch or firmware


def radios() -> list[Radio]:
    out = []
    for d in sysfs.ls(RFKILL):
        if not d.startswith("rfkill"):
            continue
        base = f"{RFKILL}/{d}"
        out.append(Radio(
            index=int(d[6:]),
            name=sysfs.read(f"{base}/name", d),
            type=sysfs.read(f"{base}/type", "unknown"),
            soft=sysfs.read(f"{base}/soft") == "1",
            hard=sysfs.read(f"{base}/hard") == "1",
        ))
    return sorted(out, key=lambda r: r.index)


def by_type() -> dict[str, list[Radio]]:
    groups: dict[str, list[Radio]] = {}
    for r in radios():
        groups.setdefault(r.type, []).append(r)
    return groups


def set_blocked(index: int, blocked: bool) -> None:
    if not sysfs.MOCK:
        # /dev/rfkill is normally writable by the logged-in user, so no password.
        try:
            fd = os.open("/dev/rfkill", os.O_WRONLY)
            try:
                os.write(fd, struct.pack("IBBBB", index, 0, _OP_CHANGE, int(blocked), 0))
            finally:
                os.close(fd)
            return
        except OSError:
            pass
    privileged.write(f"{RFKILL}/rfkill{index}/soft", int(blocked))


def set_type_blocked(rtype: str, blocked: bool) -> None:
    for r in by_type().get(rtype, []):
        set_blocked(r.index, blocked)


def set_all_blocked(blocked: bool) -> None:
    for r in radios():
        set_blocked(r.index, blocked)


def all_blocked() -> bool:
    rs = radios()
    return bool(rs) and all(r.soft or r.hard for r in rs)
