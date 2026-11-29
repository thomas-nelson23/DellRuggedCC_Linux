#!/usr/bin/python3 -I
"""Privileged helper for DellRuggedCC. Runs as root through pkexec.

This file is deliberately standalone (standard library only, no imports from
the app) and only performs a short list of validated operations:

  sysfs mode (installed as ``drcc-helper``)
    write <path> <value>   write one whitelisted sysfs attribute
    bios-dump              print all BIOS attributes as JSON (read only)

  bios mode (installed as ``drcc-bios-helper``)
    bios-set <attr> <value> [--password-stdin]

The two modes are separate executables so polkit can treat BIOS writes more
strictly than everyday controls.
"""

from __future__ import annotations

import json
import os
import re
import sys

FW_BASE = "/sys/class/firmware-attributes"


def _read(p: str) -> str | None:
    try:
        with open(p, errors="replace") as f:
            return f.read().strip()
    except OSError:
        return None


def _tokens(p: str) -> list[str]:
    return [t.strip("[]") for t in (_read(p) or "").split()]


def _int_range(lo: int, hi: int):
    def check(_file: str, value: str) -> bool:
        return value.isdigit() and lo <= int(value) <= hi

    return check


def _choice_in_self(file: str, value: str) -> bool:
    return value in _tokens(file)


def _choice_in(sibling: str):
    def check(file: str, value: str) -> bool:
        return value in _tokens(os.path.join(os.path.dirname(file), sibling))

    return check


def _led_level(file: str, value: str) -> bool:
    top = _read(os.path.join(os.path.dirname(file), "max_brightness"))
    return value.isdigit() and top is not None and top.isdigit() and int(value) <= int(top)


def _timeout(_file: str, value: str) -> bool:
    return re.fullmatch(r"\d{1,6}[smhd]?", value) is not None


# (path regex, value validator). Anything not listed here is refused.
RULES = [
    (r"/sys/class/power_supply/BAT\d+/charge_types?", _choice_in_self),
    (r"/sys/class/power_supply/BAT\d+/charge_control_(start|end)_threshold", _int_range(0, 100)),
    (r"/sys/class/leds/dell::kbd_backlight/brightness", _led_level),
    (r"/sys/class/leds/dell::kbd_backlight/stop_timeout", _timeout),
    (r"/sys/class/backlight/[A-Za-z0-9_.:-]+/brightness", _led_level),
    (r"/sys/firmware/acpi/platform_profile", _choice_in("platform_profile_choices")),
    (r"/sys/class/rfkill/rfkill\d+/soft", _int_range(0, 1)),
]


class Refused(Exception):
    pass


def sysfs_write(path: str, value: str, root: str = "/") -> None:
    value = value.strip()
    for pattern, check in RULES:
        if re.fullmatch(pattern, path):
            break
    else:
        raise Refused(f"path is not on the allow list: {path}")
    real = os.path.realpath(os.path.join(root, path.lstrip("/")))
    sys_root = os.path.realpath(os.path.join(root, "sys"))
    if not real.startswith(sys_root + os.sep) or not os.path.isfile(real):
        raise Refused(f"not a sysfs attribute: {path}")
    logical = os.path.join(root, path.lstrip("/"))
    if not check(logical, value):
        raise Refused(f"value {value!r} is not valid for {path}")
    with open(real, "w") as f:
        f.write(value)


def _fw_dirs(root: str = "/") -> list[str]:
    base = os.path.join(root, FW_BASE.lstrip("/"))
    try:
        return [os.path.join(base, d) for d in sorted(os.listdir(base))]
    except OSError:
        return []


ATTR_FILES = (
    "type", "current_value", "default_value", "display_name", "possible_values",
    "min_value", "max_value", "scalar_increment", "min_length", "max_length",
)


def bios_dump(root: str = "/") -> dict:
    out: dict = {"attributes": {}, "pending_reboot": None, "admin_password": False}
    for fw in _fw_dirs(root):
        adir = os.path.join(fw, "attributes")
        try:
            names = sorted(os.listdir(adir))
        except OSError:
            continue
        out["driver"] = os.path.basename(fw)
        out["pending_reboot"] = _read(os.path.join(adir, "pending_reboot"))
        out["admin_password"] = _read(os.path.join(fw, "authentication", "Admin", "is_enabled")) == "1"
        for name in names:
            d = os.path.join(adir, name)
            if not os.path.isdir(d):
                continue
            attr = {k: _read(os.path.join(d, k)) for k in ATTR_FILES}
            out["attributes"][name] = {k: v for k, v in attr.items() if v is not None}
        break
    return out


def bios_validate(attr_dir: str, value: str) -> None:
    kind = _read(os.path.join(attr_dir, "type"))
    if kind == "enumeration":
        allowed = [v for v in (_read(os.path.join(attr_dir, "possible_values")) or "").split(";") if v]
        if value not in allowed:
            raise Refused(f"{value!r} is not one of: {', '.join(allowed)}")
    elif kind == "integer":
        lo = _read(os.path.join(attr_dir, "min_value"))
        hi = _read(os.path.join(attr_dir, "max_value"))
        if not re.fullmatch(r"-?\d+", value):
            raise Refused("value must be a whole number")
        if lo and hi and not int(lo) <= int(value) <= int(hi):
            raise Refused(f"value must be between {lo} and {hi}")
    elif kind == "string":
        lo = _read(os.path.join(attr_dir, "min_length"))
        hi = _read(os.path.join(attr_dir, "max_length"))
        if "\n" in value or (hi and hi.isdigit() and len(value) > int(hi)) or (
            lo and lo.isdigit() and len(value) < int(lo)
        ):
            raise Refused("string length is out of range")
    else:
        raise Refused(f"attribute type {kind!r} cannot be written by this tool")


def bios_set(name: str, value: str, password: str | None = None, root: str = "/") -> str:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        raise Refused("bad attribute name")
    for fw in _fw_dirs(root):
        attr_dir = os.path.join(fw, "attributes", name)
        if os.path.isdir(attr_dir):
            break
    else:
        raise Refused(f"no such BIOS attribute: {name}")
    bios_validate(attr_dir, value)
    pw_file = os.path.join(fw, "authentication", "Admin", "current_password")
    if password:
        with open(pw_file, "w") as f:
            f.write(password)
    try:
        with open(os.path.join(attr_dir, "current_value"), "w") as f:
            f.write(value)
    finally:
        if password:
            try:
                with open(pw_file, "w") as f:
                    f.write("")
            except OSError:
                pass
    return _read(os.path.join(fw, "attributes", "pending_reboot")) or "0"


def main(argv: list[str]) -> int:
    prog = os.path.basename(argv[0])
    args = argv[1:]
    if prog == "helper.py":  # running from a source checkout
        mode = "sysfs"
        if args and args[0].startswith("--mode="):
            mode = args.pop(0).split("=", 1)[1]
    else:
        mode = "bios" if "bios" in prog else "sysfs"
    try:
        if mode == "sysfs" and len(args) == 3 and args[0] == "write":
            sysfs_write(args[1], args[2])
        elif mode == "sysfs" and args == ["bios-dump"]:
            json.dump(bios_dump(), sys.stdout)
        elif mode == "bios" and len(args) in (3, 4) and args[0] == "bios-set":
            password = None
            if len(args) == 4:
                if args[3] != "--password-stdin":
                    raise Refused("unknown option")
                password = sys.stdin.readline().rstrip("\n")
            print(bios_set(args[1], args[2], password))
        else:
            raise Refused("unknown or disallowed command")
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"failed: {e.strerror or e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
