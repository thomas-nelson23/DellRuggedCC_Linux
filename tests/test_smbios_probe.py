"""Parsing checks for tools/dell_smbios_probe.py using a fake BIOS."""

import importlib.util
import struct
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "dell_smbios_probe", Path(__file__).parent.parent / "tools" / "dell_smbios_probe.py"
)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class FakeSmbios(probe.Smbios):
    def __init__(self, reply):
        self.size = 8 + 512
        self.reply = reply
        self.sent = []

    def call(self, cls, select, args=(0, 0, 0, 0), argattrib=0, blength=0, ext_offset=None):
        self.sent.append((cls, select, args, argattrib, blength))
        b = bytearray(512)
        struct.pack_into("<HH4I", b, 0, cls, select, *args)
        self.reply(b)
        return b


def test_battery_property_custom_and_advanced():
    def reply(b):
        b[20:24] = b"\0\0\0\0"
        b[24:27] = bytes([5, 50, 80])
        struct.pack_into("<I", b, 28, 0x7F)
        b[32:36] = bytes([50, 100, 5, 1])
        b[44 + 8] = (8 << 2) | 2  # Sunday begin 08:30
        b[44 + 9] = 9 << 2  # Sunday work 09:00

    s = FakeSmbios(reply)
    d = probe.battery_property(s, 2)
    assert s.sent[0][:2] == (8, 18)
    assert s.sent[0][2][0] == 3 | (2 << 8)
    assert d["mode"] == "Custom" and (d["custom_start"], d["custom_stop"]) == (50, 80)
    assert "Advanced" in d["supported"] and d["location"] == "slice"
    assert d["advanced"]["Sun"] == {"begin": "08:30", "work": "09:00"}


def test_thermal_and_health():
    s = FakeSmbios(lambda b: (b.__setitem__(24, 0x0F), b.__setitem__(28, 8)))
    t = probe.thermal(s)
    assert t["current"] == "Ultra performance" and len(t["supported"]) == 4

    def reply(b):
        b[24:28] = bytes([3, 1, 1, 0])
        b[28:32] = bytes([77, 8, 3, 94])
        struct.pack_into("<I", b, 32, 0x8000 | 45)

    h = probe.battery_health(FakeSmbios(reply), 1)
    assert h["health"] == "normal" and h["health_pct"] == 94
    assert h["time_left"] == (45, "min") and h["charge_pct"] == 77
