"""Display backlight and keyboard backlight."""

from __future__ import annotations

import os
import shutil
import subprocess

from . import privileged, sysfs

KBD = "dell::kbd_backlight"


class Light:
    def __init__(self, subsystem: str, name: str):
        self.subsystem = subsystem  # "backlight" or "leds"
        self.name = name
        self.base = f"/sys/class/{subsystem}/{name}"

    def max(self) -> int:
        return sysfs.read_int(f"{self.base}/max_brightness", 0) or 0

    def brightness(self) -> int:
        return sysfs.read_int(f"{self.base}/brightness", 0) or 0

    def percent(self) -> int:
        top = self.max()
        return round(100 * self.brightness() / top) if top else 0

    def set(self, value: int) -> None:
        value = max(0, min(self.max(), int(value)))
        target = f"{self.base}/brightness"
        if sysfs.MOCK or os.access(sysfs.path(target), os.W_OK):
            privileged.write(target, value)
            return
        # systemd-logind lets the active local session set brightness with no
        # password, which is much nicer than a polkit prompt for a slider.
        if shutil.which("busctl"):
            res = subprocess.run(
                ["busctl", "call", "org.freedesktop.login1", "/org/freedesktop/login1/session/auto",
                 "org.freedesktop.login1.Session", "SetBrightness", "ssu",
                 self.subsystem, self.name, str(value)],
                capture_output=True, text=True,
            )
            if res.returncode == 0:
                return
        privileged.write(target, value)

    def set_percent(self, pct: int) -> None:
        self.set(round(self.max() * pct / 100))


def display() -> Light | None:
    names = sysfs.ls("/sys/class/backlight")
    if not names:
        return None
    names.sort(key=lambda n: (not n.startswith("intel"), n))
    return Light("backlight", names[0])


def keyboard() -> Light | None:
    return Light("leds", KBD) if sysfs.exists(f"/sys/class/leds/{KBD}/brightness") else None


def kbd_timeout() -> str | None:
    """Idle time before the keyboard backlight turns off, e.g. ``"10s"``."""
    return sysfs.read(f"/sys/class/leds/{KBD}/stop_timeout")


def set_kbd_timeout(value: str) -> None:
    privileged.write(f"/sys/class/leds/{KBD}/stop_timeout", value)


def kbd_level_names(top: int) -> list[str]:
    """Human names for keyboard backlight levels 0..top."""
    named = {1: ["Off", "On"], 2: ["Off", "Low", "High"], 3: ["Off", "Low", "Medium", "High"]}
    return named.get(top) or ["Off"] + [str(i) for i in range(1, top + 1)]
