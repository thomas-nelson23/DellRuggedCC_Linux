"""Client side of privileged operations.

Writes are attempted directly first (works for attributes the user already
has access to, and in demo mode). Only when the kernel says "permission
denied" do we go through the pkexec helper.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import sysfs

INSTALLED_DIR = Path(os.environ.get("DRCC_HELPER_DIR", "/usr/lib/dellruggedcc"))
SOURCE_HELPER = Path(__file__).with_name("helper.py")


class WriteError(Exception):
    pass


def _helper_cmd(mode: str) -> list[str]:
    name = "drcc-bios-helper" if mode == "bios" else "drcc-helper"
    installed = INSTALLED_DIR / name
    if installed.exists():
        return ["pkexec", str(installed)]
    # Source checkout: pkexec falls back to its generic "run as root" prompt.
    return ["pkexec", sys.executable, "-I", str(SOURCE_HELPER), f"--mode={mode}"]


def _run_helper(mode: str, args: list[str], stdin: str | None = None) -> str:
    if not shutil.which("pkexec"):
        raise WriteError("pkexec (polkit) is not installed, so privileged changes are unavailable.")
    try:
        res = subprocess.run(
            _helper_cmd(mode) + args, input=stdin, capture_output=True, text=True, timeout=300
        )
    except subprocess.TimeoutExpired:
        raise WriteError("Timed out waiting for authentication.") from None
    if res.returncode in (126, 127) and not res.stderr.startswith(("refused", "failed")):
        raise WriteError("Authentication was cancelled or not authorised.")
    if res.returncode != 0:
        raise WriteError(res.stderr.strip() or f"helper exited with status {res.returncode}")
    return res.stdout


def write(p: str, value) -> None:
    """Write one sysfs attribute, escalating through polkit if needed."""
    value = str(value)
    if sysfs.MOCK:
        # Real "a [b] c" attributes keep their list of choices; imitate that.
        choices, current = sysfs.parse_choices(sysfs.read(p))
        if current is not None and value in choices:
            value = " ".join(f"[{c}]" if c == value else c for c in choices)
    try:
        with open(sysfs.path(p), "w") as f:
            f.write(value)
        return
    except PermissionError:
        if sysfs.MOCK:
            raise WriteError(f"Permission denied: {p}") from None
    except OSError as e:
        raise WriteError(f"{p}: {e.strerror or e}") from None
    _run_helper("sysfs", ["write", p, value])


def bios_dump() -> dict:
    return json.loads(_run_helper("sysfs", ["bios-dump"]))


def bios_set(name: str, value: str, password: str | None = None) -> str:
    args = ["bios-set", name, value]
    if password:
        args.append("--password-stdin")
    return _run_helper("bios", args, stdin=(password + "\n") if password else None).strip()
