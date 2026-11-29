"""BIOS settings through the kernel firmware-attributes class (dell-wmi-sysman).

Reading values usually needs root on Dell machines, and writing always does.
The GUI is responsible for asking the user to confirm before calling
:func:`set_attribute`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import helper, privileged, sysfs

FW = "/sys/class/firmware-attributes"


@dataclass
class Attribute:
    name: str
    type: str = ""
    current: str | None = None
    default: str | None = None
    display_name: str = ""
    possible: list[str] = field(default_factory=list)
    min_value: int | None = None
    max_value: int | None = None
    max_length: int | None = None

    @property
    def editable(self) -> bool:
        return self.type in ("enumeration", "integer", "string") and self.current is not None

    @property
    def constraint(self) -> str:
        if self.type == "enumeration":
            return ", ".join(self.possible)
        if self.type == "integer" and self.min_value is not None:
            return f"{self.min_value} to {self.max_value}"
        if self.type == "string" and self.max_length:
            return f"text, up to {self.max_length} characters"
        return self.type


@dataclass
class BiosState:
    attributes: dict[str, Attribute] = field(default_factory=dict)
    pending_reboot: bool = False
    admin_password: bool = False

    def matching(self, pattern: str) -> list[Attribute]:
        try:
            rx = re.compile(pattern, re.I)
        except re.error:
            rx = re.compile(re.escape(pattern), re.I)
        return [a for a in self.attributes.values() if rx.search(a.name) or rx.search(a.display_name)]


def available() -> bool:
    return any(sysfs.exists(f"{FW}/{d}/attributes") for d in sysfs.ls(FW))


def needs_auth_to_read() -> bool:
    """True if attribute values are root-only (the usual case on Dell)."""
    for d in sysfs.ls(FW):
        for name in sysfs.ls(f"{FW}/{d}/attributes"):
            p = sysfs.path(f"{FW}/{d}/attributes/{name}/current_value")
            if p.exists():
                try:
                    p.read_text()
                    return False
                except OSError:
                    return True
    return False


def _to_int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _from_dump(dump: dict) -> BiosState:
    state = BiosState(
        pending_reboot=dump.get("pending_reboot") == "1",
        admin_password=bool(dump.get("admin_password")),
    )
    for name, raw in dump.get("attributes", {}).items():
        state.attributes[name] = Attribute(
            name=name,
            type=raw.get("type", ""),
            current=raw.get("current_value"),
            default=raw.get("default_value"),
            display_name=raw.get("display_name", ""),
            possible=[v for v in raw.get("possible_values", "").split(";") if v],
            min_value=_to_int(raw.get("min_value")),
            max_value=_to_int(raw.get("max_value")),
            max_length=_to_int(raw.get("max_length")),
        )
    return state


def load() -> BiosState:
    """Read every BIOS attribute. May show a polkit prompt."""
    if sysfs.MOCK or not needs_auth_to_read():
        return _from_dump(helper.bios_dump(str(sysfs.ROOT)))
    return _from_dump(privileged.bios_dump())


def set_attribute(name: str, value: str, password: str | None = None) -> bool:
    """Write one BIOS attribute. Returns True if a reboot is now pending."""
    if sysfs.MOCK:
        try:
            return helper.bios_set(name, value, password, root=str(sysfs.ROOT)) == "1"
        except (helper.Refused, OSError) as e:
            raise privileged.WriteError(str(e)) from None
    return privileged.bios_set(name, value, password) == "1"
