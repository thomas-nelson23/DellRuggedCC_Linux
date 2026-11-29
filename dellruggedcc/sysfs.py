"""Small helpers for reading kernel interfaces.

Every path goes through :func:`path`, so the whole app can be pointed at a
fake tree with ``DRCC_SYSFS_ROOT`` (used by ``--demo`` and by the tests).
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(os.environ.get("DRCC_SYSFS_ROOT") or "/")
MOCK = bool(os.environ.get("DRCC_SYSFS_ROOT"))


def path(p: str | os.PathLike) -> Path:
    return ROOT / str(p).lstrip("/")


def exists(p: str) -> bool:
    return path(p).exists()


def read(p: str, default: str | None = None) -> str | None:
    try:
        return path(p).read_text(errors="replace").strip()
    except OSError:
        return default


def read_int(p: str, default: int | None = None) -> int | None:
    try:
        return int(read(p, ""))
    except (TypeError, ValueError):
        return default


def ls(p: str) -> list[str]:
    try:
        return sorted(os.listdir(path(p)))
    except OSError:
        return []


def parse_choices(text: str | None) -> tuple[list[str], str | None]:
    """Parse ``"a [b] c"`` into ``(["a", "b", "c"], "b")``."""
    choices: list[str] = []
    current = None
    for tok in (text or "").split():
        if tok.startswith("[") and tok.endswith("]"):
            tok = tok[1:-1]
            current = tok
        choices.append(tok)
    return choices, current
