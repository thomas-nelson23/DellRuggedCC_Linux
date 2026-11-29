"""Entry point: ``python -m dellruggedcc`` or the ``dellruggedcc`` launcher."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    from . import __version__

    ap = argparse.ArgumentParser(prog="dellruggedcc", description="Control center for Dell Rugged devices")
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("--demo", action="store_true", help="run against fake hardware (changes nothing real)")
    ap.add_argument("--action", metavar="NAME", help="run one quick action and exit (see --list-actions)")
    ap.add_argument("--list-actions", action="store_true")
    ap.add_argument("--button-daemon", action="store_true", help="listen for programmable buttons")
    args, qt_args = ap.parse_known_args(argv)

    if args.demo and not os.environ.get("DRCC_SYSFS_ROOT"):
        # Must be set before the hardware modules are imported.
        tmp = tempfile.mkdtemp(prefix="dellruggedcc-demo-")
        os.environ["DRCC_SYSFS_ROOT"] = tmp
        for var in ("XDG_STATE_HOME", "XDG_CONFIG_HOME"):
            os.environ[var] = os.path.join(tmp, "home")
        from . import mock

        mock.build(Path(tmp))

    if args.list_actions:
        from .actions import ACTIONS

        for name, (label, _) in ACTIONS.items():
            print(f"{name:18} {label}")
        return 0
    if args.action:
        from .actions import ACTIONS, run

        if args.action not in ACTIONS:
            ap.error(f"unknown action {args.action!r}; try --list-actions")
        try:
            run(args.action)
        except Exception as e:
            print(f"dellruggedcc: {e}", file=sys.stderr)
            return 1
        return 0
    if args.button_daemon:
        from .buttons import daemon

        try:
            return daemon()
        except KeyboardInterrupt:
            return 0

    try:
        from .ui.window import run_gui
    except ImportError as e:
        print(f"dellruggedcc: the GUI needs PySide6 (Arch: pacman -S pyside6): {e}", file=sys.stderr)
        return 1
    return run_gui([sys.argv[0]] + qt_args, demo=args.demo)


if __name__ == "__main__":
    sys.exit(main())
