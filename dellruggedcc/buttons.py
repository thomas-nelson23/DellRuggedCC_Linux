"""Programmable hardware buttons (P1, P2, ...).

The rugged buttons arrive as ordinary key events on an input device owned by
the Intel HID or Dell WMI drivers. A tiny user daemon (``dellruggedcc
--button-daemon``) listens for the key codes you have mapped and runs the
action or command you chose. It only *listens*: events still reach the
desktop, and unmapped keys are ignored.

Reading /dev/input needs the user to be in the ``input`` group.
"""

from __future__ import annotations

import json
import os
import re
import selectors
import struct
import subprocess
import time
from pathlib import Path

from . import actions, sysfs

EVENT = struct.Struct("llHHi")  # struct input_event on 64-bit Linux
EV_KEY = 1
DEFAULT_DEVICE_FILTER = r"intel hid|dell|button array|gpio.keys"

KEY_NAMES = {
    113: "KEY_MUTE", 114: "KEY_VOLUMEDOWN", 115: "KEY_VOLUMEUP", 116: "KEY_POWER", 125: "KEY_LEFTMETA",
    148: "KEY_PROG1", 149: "KEY_PROG2", 202: "KEY_PROG3", 203: "KEY_PROG4",
    172: "KEY_HOMEPAGE", 212: "KEY_CAMERA", 240: "KEY_UNKNOWN", 247: "KEY_RFKILL", 248: "KEY_MICMUTE",
    360: "KEY_VENDOR", 561: "KEY_ROTATE_LOCK_TOGGLE",
    **{183 + i: f"KEY_F{13 + i}" for i in range(12)},
    **{0x290 + i: f"KEY_MACRO{1 + i}" for i in range(30)},
}


def key_name(code: int) -> str:
    return KEY_NAMES.get(code, f"KEY_{code}")


def config_file() -> Path:
    d = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "dellruggedcc"
    d.mkdir(parents=True, exist_ok=True)
    return d / "buttons.json"


def load_config() -> dict:
    """``{"devices": regex, "bindings": [{"code", "type", "value", "label"}]}``"""
    cfg = {"devices": DEFAULT_DEVICE_FILTER, "bindings": []}
    try:
        cfg.update(json.loads(config_file().read_text()))
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg: dict) -> None:
    config_file().write_text(json.dumps(cfg, indent=2))


def input_devices() -> list[tuple[str, str]]:
    """All input devices as ``(name, /dev/input/eventN)``."""
    out = []
    name = ""
    for line in (sysfs.read("/proc/bus/input/devices") or "").splitlines():
        if line.startswith("N: Name="):
            name = line.split("=", 1)[1].strip('"')
        elif line.startswith("H: Handlers="):
            m = re.search(r"\bevent\d+\b", line)
            if m:
                out.append((name, f"/dev/input/{m.group(0)}"))
    return out


def button_devices(pattern: str | None = None) -> list[tuple[str, str]]:
    rx = re.compile(pattern or DEFAULT_DEVICE_FILTER, re.I)
    return [(n, p) for n, p in input_devices() if rx.search(n)]


class Listener:
    """Reads key presses from a set of input devices."""

    def __init__(self, devices: list[tuple[str, str]]):
        self.sel = selectors.DefaultSelector()
        self.errors: list[str] = []
        self.opened: list[str] = []
        for name, dev in devices:
            try:
                fd = os.open(sysfs.path(dev), os.O_RDONLY | os.O_NONBLOCK)
            except OSError as e:
                self.errors.append(f"{name}: {e.strerror}")
                continue
            self.sel.register(fd, selectors.EVENT_READ, name)
            self.opened.append(dev)

    def poll(self, timeout: float) -> list[tuple[int, str]]:
        """Key-down events seen within ``timeout`` seconds as ``(code, device)``."""
        presses = []
        for key, _ in self.sel.select(timeout):
            try:
                data = os.read(key.fd, EVENT.size * 64)
            except OSError:
                self.sel.unregister(key.fd)
                os.close(key.fd)
                continue
            for off in range(0, len(data) - EVENT.size + 1, EVENT.size):
                _, _, etype, code, value = EVENT.unpack_from(data, off)
                if etype == EV_KEY and value == 1:
                    presses.append((code, key.data))
        return presses

    def close(self) -> None:
        for key in list(self.sel.get_map().values()):
            os.close(key.fd)
        self.sel.close()


def detect(timeout: float = 10.0, pattern: str | None = None) -> tuple[int, str]:
    """Wait for one button press. Raises RuntimeError with a helpful message."""
    devices = button_devices(pattern)
    if not devices:
        raise RuntimeError("No button input devices were found (looked for Intel HID / Dell WMI).")
    listener = Listener(devices)
    try:
        if not listener.opened:
            raise RuntimeError(
                "Could not open the button devices. Add yourself to the 'input' group "
                "(sudo usermod -aG input $USER) and log in again.\n\n" + "\n".join(listener.errors)
            )
        deadline = time.monotonic() + timeout
        while (left := deadline - time.monotonic()) > 0:
            presses = listener.poll(left)
            if presses:
                return presses[0]
        raise RuntimeError("No button press was seen. The button may not produce a key event on Linux.")
    finally:
        listener.close()


def run_binding(binding: dict) -> None:
    if binding.get("type") == "action":
        actions.run(binding["value"])
    else:
        subprocess.Popen(binding["value"], shell=True, start_new_session=True)


def daemon() -> int:
    """Run forever, executing bindings. Reloads the config when it changes."""
    listener, mtime, cfg, opened_for = None, None, load_config(), None
    while True:
        try:
            now_mtime = config_file().stat().st_mtime
        except OSError:
            now_mtime = None
        devices = button_devices(cfg.get("devices"))
        if listener is None or now_mtime != mtime or devices != opened_for:
            if listener:
                listener.close()
            cfg, mtime = load_config(), now_mtime
            devices = button_devices(cfg.get("devices"))
            listener, opened_for = Listener(devices), devices
            for err in listener.errors:
                print(f"dellruggedcc: cannot read {err}", flush=True)
        by_code = {b["code"]: b for b in cfg.get("bindings", [])}
        for code, _dev in listener.poll(5.0):
            if code in by_code:
                try:
                    run_binding(by_code[code])
                except Exception as e:
                    print(f"dellruggedcc: {key_name(code)} failed: {e}", flush=True)
