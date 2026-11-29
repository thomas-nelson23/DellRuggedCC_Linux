"""Stealth mode: go dark and quiet with one switch, and undo it afterwards.

Dell's Stealth Mode turns off the screen backlight, keyboard light, sound and
(optionally) radios. We do the same from user space and remember the previous
state so it can be restored, even across restarts of the app.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from . import lights, radios

DEFAULT_OPTIONS = {"display": True, "display_percent": 3, "keyboard": True, "audio": True, "radios": False}


def _dir(env: str, fallback: str) -> Path:
    d = Path(os.environ.get(env) or Path.home() / fallback) / "dellruggedcc"
    d.mkdir(parents=True, exist_ok=True)
    return d


def state_file() -> Path:
    return _dir("XDG_STATE_HOME", ".local/state") / "stealth.json"


def options_file() -> Path:
    return _dir("XDG_CONFIG_HOME", ".config") / "stealth.json"


def load_options() -> dict:
    opts = dict(DEFAULT_OPTIONS)
    try:
        opts.update(json.loads(options_file().read_text()))
    except (OSError, ValueError):
        pass
    return opts


def save_options(opts: dict) -> None:
    options_file().write_text(json.dumps(opts, indent=2))


def is_active() -> bool:
    return state_file().exists()


def _audio_muted() -> bool | None:
    if not shutil.which("wpctl"):
        return None
    res = subprocess.run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], capture_output=True, text=True)
    return "MUTED" in res.stdout if res.returncode == 0 else None


def _set_audio_muted(muted: bool) -> None:
    if shutil.which("wpctl"):
        subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if muted else "0"],
                       capture_output=True)


def enable(opts: dict | None = None) -> list[str]:
    """Turn stealth mode on. Returns a list of problems (empty if all went well)."""
    if is_active():
        return []
    opts = opts or load_options()
    saved: dict = {}
    problems: list[str] = []

    def attempt(what: str, fn) -> None:
        try:
            fn()
        except Exception as e:  # keep going: partial stealth beats none
            problems.append(f"{what}: {e}")

    disp, kbd = lights.display(), lights.keyboard()
    if opts.get("display") and disp:
        saved["display"] = disp.brightness()
        attempt("Display", lambda: disp.set(max(1, round(disp.max() * opts.get("display_percent", 3) / 100))))
    if opts.get("keyboard") and kbd:
        saved["keyboard"] = kbd.brightness()
        attempt("Keyboard backlight", lambda: kbd.set(0))
    if opts.get("audio"):
        muted = _audio_muted()
        if muted is not None:
            saved["audio_muted"] = muted
            attempt("Audio", lambda: _set_audio_muted(True))
    if opts.get("radios"):
        saved["radios"] = {str(r.index): r.soft for r in radios.radios()}
        attempt("Radios", lambda: radios.set_all_blocked(True))
    state_file().write_text(json.dumps(saved))
    return problems


def disable() -> list[str]:
    """Turn stealth mode off and restore what was saved."""
    try:
        saved = json.loads(state_file().read_text())
    except (OSError, ValueError):
        saved = {}
    problems: list[str] = []

    def attempt(what: str, fn) -> None:
        try:
            fn()
        except Exception as e:
            problems.append(f"{what}: {e}")

    disp, kbd = lights.display(), lights.keyboard()
    if "display" in saved and disp:
        attempt("Display", lambda: disp.set(saved["display"]))
    if "keyboard" in saved and kbd:
        attempt("Keyboard backlight", lambda: kbd.set(saved["keyboard"]))
    if saved.get("audio_muted") is False:
        attempt("Audio", lambda: _set_audio_muted(False))
    for idx, was_blocked in saved.get("radios", {}).items():
        if not was_blocked:
            attempt("Radios", lambda i=int(idx): radios.set_blocked(i, False))
    state_file().unlink(missing_ok=True)
    return problems


def toggle() -> bool:
    """Flip stealth mode. Returns the new state."""
    if is_active():
        disable()
        return False
    enable()
    return True
