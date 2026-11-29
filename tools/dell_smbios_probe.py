#!/usr/bin/env python3
"""Read-only probe of Dell's SMBIOS calling interface for power features.

Run as root on the tablet:

    sudo python3 tools/dell_smbios_probe.py            # human summary
    sudo python3 tools/dell_smbios_probe.py --raw      # also hex dumps

It only sends the "get" calls described in docs/dell-power-manager.md
(battery health, battery charge properties, peak shift, thermal mode). It
never changes a setting. It talks to /dev/wmi/dell-smbios, which the
dell_smbios + dell_wmi kernel modules create.
"""

from __future__ import annotations

import argparse
import fcntl
import os
import struct
import sys

DEVICE = "/dev/wmi/dell-smbios"

# _IOWR('D', 0, struct dell_wmi_smbios_buffer): the struct is
# u64 length + 36-byte calling_interface_buffer + u32 argattrib + u32 blength.
_IOC_SIZE = 8 + 36 + 8
DELL_WMI_SMBIOS_CMD = (3 << 30) | (_IOC_SIZE << 16) | (ord("D") << 8) | 0

HDR = 8  # the u64 length field before the calling-interface header
STD_SIZE = 44  # class, select, 4 args, 4 results, argattrib, blength
NOT_EXECUTED = 0xFFFFFFFD

CHARGE_MODES = {
    1: "Standard",
    2: "ExpressCharge",
    3: "Primarily AC",
    4: "Adaptive",
    5: "Custom",
    6: "Long Life (permanent)",
    7: "Advanced",
}
CAP_BITS = ["Standard", "Express", "PrimarilyAC", "Adaptive", "Custom", "LongLife", "Advanced"]
LOCATIONS = {0: "primary", 1: "slice", 2: "module bay"}
HEALTH = {0: "replace now", 1: "caution (2)", 2: "caution (1)", 3: "normal"}
STATUS = {0: "high", 1: "low", 2: "critical", 3: "charging"}
AC = {0: "offline", 1: "online", 2: "backup power"}
FAILURE = {
    0: "none",
    1: "fuse blown",
    2: "cell imbalance",
    3: "over-voltage",
    4: "FET inoperative",
    5: "communication error",
    6: "not a Dell battery",
}
THERMAL = {1: "Balanced", 2: "Cool", 4: "Quiet", 8: "Ultra performance"}
DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]


class Smbios:
    def __init__(self, path: str = DEVICE) -> None:
        self.fd = os.open(path, os.O_RDWR)
        self.size = struct.unpack("<Q", os.read(self.fd, 8))[0]
        if self.size < HDR + STD_SIZE:
            raise OSError(f"{path} reports a buffer size of only {self.size} bytes")

    def call(
        self,
        cls: int,
        select: int,
        args: tuple[int, int, int, int] = (0, 0, 0, 0),
        argattrib: int = 0,
        blength: int = 0,
        ext_offset: int | None = None,
    ) -> bytearray:
        """Run one call. Returns the calling-interface part of the buffer
        (offset 0 is the class field, as every offset inside the call uses)."""
        buf = bytearray(self.size)
        struct.pack_into("<Q", buf, 0, self.size)
        struct.pack_into(
            "<HH4I4III", buf, HDR, cls, select, *args, NOT_EXECUTED, 0, 0, 0, argattrib, blength
        )
        if ext_offset is not None and blength > 4:
            # Dell's convention: a u32 holding (blength - 4), then "DSCI" fill.
            o = HDR + ext_offset
            struct.pack_into("<I", buf, o, blength - 4)
            for i in range(o + 4, o + blength - 3, 4):
                buf[i : i + 4] = b"DSCI"
        fcntl.ioctl(self.fd, DELL_WMI_SMBIOS_CMD, buf, True)
        return buf[HDR:]


def _u32(b: bytes, off: int) -> int:
    return struct.unpack_from("<I", b, off)[0]


def result_code(b: bytes) -> int:
    return _u32(b, 20)  # cbRes1


def battery_health(s: Smbios, n: int) -> dict:
    b = s.call(8, n)
    r2, r3, r4 = (b[24:28], b[28:32], _u32(b, 32) & 0xFFFF)
    return {
        "error": result_code(b),
        "status": STATUS.get(r2[0], r2[0]),
        "ac": AC.get(r2[1], r2[1]),
        "health_info_valid": bool(r2[2] & 1),
        "failure_info_valid": bool(r2[2] & 2),
        "failure": FAILURE.get(r2[3], r2[3]),
        "charge_pct": r3[0],
        "flags": r3[1],
        "health": HEALTH.get(r3[2], r3[2]),
        "health_pct": r3[3],
        "time_left": None if r4 == 0xFFFF else (r4 & 0x7FFF, "min" if r4 & 0x8000 else "s"),
        "raw": b,
    }


def battery_property(s: Smbios, n: int) -> dict:
    # cbArg1 byte0 = command 3 (get property), byte1 = battery number.
    # cbArg2 = where the BIOS may write the advanced-charge schedule.
    blen = 36
    b = s.call(8, 18, (3 | (n << 8), STD_SIZE, 0, 0), argattrib=0x100, blength=blen, ext_offset=STD_SIZE)
    mode, start, stop = b[24], b[25], b[26]
    caps = _u32(b, 28)
    out = {
        "error": result_code(b),
        "mode": CHARGE_MODES.get(mode, f"unknown ({mode})"),
        "custom_start": start,
        "custom_stop": stop,
        "supported": [name for i, name in enumerate(CAP_BITS) if caps & (1 << i)],
        "custom_limit_min": b[32],
        "custom_limit_max": b[33],
        "custom_min_gap": b[34],
        "location": LOCATIONS.get(b[35], b[35]),
        "raw": b,
    }
    if caps & 0x40:
        out["advanced"] = _schedule(b, _u32(b, 8), ("begin", "work"))
    return out


def peak_shift(s: Smbios) -> dict:
    blen = 36
    b = s.call(8, 18, (4, STD_SIZE, 0, 0), argattrib=0x100, blength=blen, ext_offset=STD_SIZE)
    return {
        "error": result_code(b),
        "enabled": b[24] == 1,
        "threshold": b[25],
        "threshold_range": (b[26], b[27]),
        "days": _schedule(b, _u32(b, 8), ("start", "end", "charge")),
        "raw": b,
    }


def _hhmm(v: int) -> str:
    return f"{(v >> 2) & 0x1F:02d}:{(v & 3) * 15:02d}"


def _schedule(b: bytes, off: int, names: tuple[str, ...]) -> dict:
    if off < STD_SIZE or off + 36 > len(b):
        return {}
    days = {}
    for i, day in enumerate(DAYS):
        base = off + 8 + i * 4
        days[day] = {name: _hhmm(b[base + j]) for j, name in enumerate(names)}
    return days


def thermal(s: Smbios) -> dict:
    b = s.call(17, 19, (0, 0, 0, 0))
    supported, current = b[24], b[28]
    return {
        "error": result_code(b),
        "supported": [v for k, v in THERMAL.items() if supported & k],
        "current": THERMAL.get(current, current),
        "fan_failure": b[31],
        "raw": b,
    }


def _print(title: str, d: dict, raw: bool) -> None:
    print(f"== {title}")
    if d["error"]:
        print(f"   BIOS returned error 0x{d['error']:08x} (not supported or no such battery)")
    for k, v in d.items():
        if k in ("raw", "error"):
            continue
        print(f"   {k}: {v}")
    if raw:
        print("   raw:", d["raw"][:96].hex(" "))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--raw", action="store_true", help="also print the first 96 bytes of each reply")
    ap.add_argument("--batteries", type=int, default=2, help="how many battery numbers to try (default 2)")
    a = ap.parse_args()
    try:
        s = Smbios()
    except OSError as e:
        print(f"Cannot open {DEVICE}: {e}. Run as root with dell_smbios and dell_wmi loaded.", file=sys.stderr)
        return 1
    print(f"buffer size {s.size} bytes")
    for n in range(1, a.batteries + 1):
        _print(f"battery {n} health (class 8, select {n})", battery_health(s, n), a.raw)
        _print(f"battery {n} charge properties (class 8, select 18, cmd 3)", battery_property(s, n), a.raw)
    _print("peak shift (class 8, select 18, arg 4)", peak_shift(s), a.raw)
    _print("thermal mode (class 17, select 19)", thermal(s), a.raw)
    return 0


if __name__ == "__main__":
    sys.exit(main())
