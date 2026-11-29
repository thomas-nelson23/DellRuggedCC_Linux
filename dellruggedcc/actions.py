"""Quick actions that can be bound to hardware buttons or run from a shell.

    dellruggedcc --action stealth-toggle
"""

from __future__ import annotations

import subprocess
import sys

from . import lights, radios, stealth, thermal


def _kbd_cycle() -> None:
    kbd = lights.keyboard()
    if kbd and kbd.max():
        kbd.set((kbd.brightness() + 1) % (kbd.max() + 1))


def _brightness_step(delta: int) -> None:
    disp = lights.display()
    if disp:
        disp.set_percent(max(1, min(100, disp.percent() + delta)))


def _profile_cycle() -> None:
    choices, current = thermal.profiles()
    if choices:
        i = choices.index(current) if current in choices else -1
        thermal.set_profile(choices[(i + 1) % len(choices)])


def _open_app() -> None:
    subprocess.Popen([sys.executable, "-m", "dellruggedcc"], start_new_session=True)


ACTIONS = {
    "stealth-toggle": ("Toggle stealth mode", stealth.toggle),
    "kbd-cycle": ("Cycle keyboard backlight", _kbd_cycle),
    "brightness-up": ("Screen brightness up", lambda: _brightness_step(+10)),
    "brightness-down": ("Screen brightness down", lambda: _brightness_step(-10)),
    "profile-cycle": ("Next thermal profile", _profile_cycle),
    "airplane-toggle": ("Toggle all radios", lambda: radios.set_all_blocked(not radios.all_blocked())),
    "open": ("Open DellRuggedCC", _open_app),
}


def run(name: str) -> None:
    ACTIONS[name][1]()
