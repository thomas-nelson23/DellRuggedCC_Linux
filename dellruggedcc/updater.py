"""Check GitHub for a newer version and install it from inside the app.

The installed version is identified by the git commit it was built from
(written to ``COMMIT`` next to the helpers by ``make install``). Updating
fetches the repository into the user's cache directory and reinstalls:

* if the app is owned by a pacman package, a new package is built with
  ``makepkg`` (as the user) and installed with ``pkexec pacman -U``;
* otherwise ``pkexec make install`` is used.

Either way the only step that runs as root is the install itself, after a
polkit password prompt.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


REPO_URL = os.environ.get("DRCC_REPO_URL", "https://github.com/thomas-nelson23/dellruggedcc_linux")
BRANCH = os.environ.get("DRCC_REPO_BRANCH", "main")
PACKAGE_DIR = Path(__file__).resolve().parent
COMMIT_FILE = PACKAGE_DIR.parent / "COMMIT"


class UpdateError(Exception):
    pass


@dataclass
class Status:
    installed: str | None  # commit the running app was built from
    latest: str  # commit at the tip of the branch on GitHub
    from_checkout: bool  # running straight from a git checkout, not an install

    @property
    def update_available(self) -> bool:
        return self.installed != self.latest

    @property
    def summary(self) -> str:
        if not self.update_available:
            return f"Up to date ({self.latest[:7]})."
        if self.installed is None:
            return f"Installed version is unknown. Latest on GitHub is {self.latest[:7]}."
        return f"Update available: {self.installed[:7]} → {self.latest[:7]}."


def _run(cmd: list[str], cwd: Path | None = None, timeout: int = 600) -> str:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    try:
        res = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise UpdateError(f"{cmd[0]} is not installed.") from None
    except subprocess.TimeoutExpired:
        raise UpdateError(f"{cmd[0]} timed out.") from None
    if res.returncode != 0:
        tail = "\n".join((res.stderr.strip() or res.stdout.strip()).splitlines()[-8:])
        raise UpdateError(f"{' '.join(cmd[:3])} failed:\n{tail}")
    return res.stdout


def is_checkout() -> bool:
    return (PACKAGE_DIR.parent / ".git").exists()


def installed_commit() -> str | None:
    if is_checkout():
        try:
            return _run(["git", "rev-parse", "HEAD"], cwd=PACKAGE_DIR.parent).strip() or None
        except UpdateError:
            return None
    try:
        return COMMIT_FILE.read_text().strip() or None
    except OSError:
        return None


def latest_commit() -> str:
    out = _run(["git", "ls-remote", REPO_URL, f"refs/heads/{BRANCH}"], timeout=30)
    if not out.split():
        raise UpdateError(f"Branch {BRANCH!r} was not found at {REPO_URL}.")
    return out.split()[0]


def check() -> Status:
    """Ask GitHub for the newest commit. Needs network; raises UpdateError."""
    return Status(installed=installed_commit(), latest=latest_commit(), from_checkout=is_checkout())


def cache_dir() -> Path:
    d = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "dellruggedcc"
    d.mkdir(parents=True, exist_ok=True)
    return d


def fetch_source(commit: str) -> Path:
    """Get a clean copy of the repository at ``commit`` in the cache dir."""
    src = cache_dir() / "src"
    if not (src / ".git").exists():
        if src.exists():
            shutil.rmtree(src)
        _run(["git", "clone", "--branch", BRANCH, REPO_URL, str(src)])
    else:
        _run(["git", "remote", "set-url", "origin", REPO_URL], cwd=src)
        _run(["git", "fetch", "origin", BRANCH], cwd=src)
    _run(["git", "reset", "--hard", commit], cwd=src)
    _run(["git", "clean", "-fdx"], cwd=src)
    return src


def pacman_managed() -> bool:
    """True if the installed app belongs to a pacman package."""
    if not shutil.which("pacman") or not shutil.which("makepkg"):
        return False
    res = subprocess.run(["pacman", "-Qo", str(PACKAGE_DIR / "__init__.py")], capture_output=True)
    return res.returncode == 0


def _install_with_pacman(src: Path) -> None:
    _run(["makepkg", "--force", "--noconfirm"], cwd=src, timeout=900)
    packages = [Path(p) for p in _run(["makepkg", "--packagelist"], cwd=src).split()]
    built = [p for p in packages if p.exists()]
    if not built:
        raise UpdateError("makepkg finished but no package file was produced.")
    _root(["pacman", "-U", "--noconfirm", str(built[0])])


def _root(cmd: list[str]) -> None:
    if not shutil.which("pkexec"):
        raise UpdateError("pkexec (polkit) is needed to install the update.")
    full = ["pkexec", shutil.which(cmd[0]) or cmd[0], *cmd[1:]]
    res = subprocess.run(full, capture_output=True, text=True, timeout=900)
    if res.returncode in (126, 127):
        raise UpdateError("Authentication was cancelled, so nothing was installed.")
    if res.returncode != 0:
        tail = "\n".join((res.stderr.strip() or res.stdout.strip()).splitlines()[-8:])
        raise UpdateError(f"Installing failed:\n{tail}")


def update(status: Status | None = None) -> str:
    """Download and install the latest version. Returns the new commit."""
    status = status or check()
    if status.from_checkout:
        raise UpdateError(
            f"This copy runs from a git checkout ({PACKAGE_DIR.parent}). Update it with 'git pull'.")
    src = fetch_source(status.latest)
    if pacman_managed():
        _install_with_pacman(src)
    else:
        prefix = PACKAGE_DIR.parents[2]  # <prefix>/lib/dellruggedcc/dellruggedcc
        # Root cannot ask git about a checkout owned by the user, so pass the commit in.
        _root(["make", "-C", str(src), "install", f"PREFIX={prefix}", f"COMMIT={status.latest}"])
    return status.latest


def restart_command() -> list[str]:
    launcher = shutil.which("dellruggedcc")
    return [launcher] if launcher else [os.environ.get("PYTHON", "python3"), "-m", "dellruggedcc"]
