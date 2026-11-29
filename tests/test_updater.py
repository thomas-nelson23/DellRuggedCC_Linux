"""The updater is tested against a local git repository standing in for GitHub."""

import subprocess

import pytest

from dellruggedcc import updater


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def remote(tmp_path, monkeypatch):
    repo = tmp_path / "remote"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "Makefile").write_text("install:\n\tmkdir -p $(PREFIX) && cp VERSION $(PREFIX)/VERSION && echo $(COMMIT) > $(PREFIX)/COMMIT\n")
    (repo / "VERSION").write_text("1\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "one")
    monkeypatch.setattr(updater, "REPO_URL", str(repo))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    # Pretend to be an installed copy under <prefix>/lib/dellruggedcc/dellruggedcc.
    prefix = tmp_path / "prefix"
    pkg = prefix / "lib/dellruggedcc/dellruggedcc"
    pkg.mkdir(parents=True)
    monkeypatch.setattr(updater, "PACKAGE_DIR", pkg)
    monkeypatch.setattr(updater, "COMMIT_FILE", pkg.parent / "COMMIT")
    monkeypatch.setattr(updater, "pacman_managed", lambda: False)
    # Run the install step directly instead of through pkexec.
    monkeypatch.setattr(updater, "_root", lambda cmd: updater._run(cmd))
    return repo, prefix


def test_check_and_update(remote):
    repo, prefix = remote
    first = git(repo, "rev-parse", "HEAD")

    status = updater.check()
    assert status.installed is None and status.latest == first and status.update_available

    updater.COMMIT_FILE.write_text(first + "\n")
    status = updater.check()
    assert not status.update_available and "Up to date" in status.summary

    (repo / "VERSION").write_text("2\n")
    git(repo, "commit", "-qam", "two")
    second = git(repo, "rev-parse", "HEAD")
    status = updater.check()
    assert status.update_available and first[:7] in status.summary and second[:7] in status.summary

    assert updater.update(status) == second
    assert (prefix / "VERSION").read_text() == "2\n"
    assert (prefix / "COMMIT").read_text().strip() == second

    # A second update reuses the cached clone and still lands on the right commit.
    (repo / "VERSION").write_text("3\n")
    git(repo, "commit", "-qam", "three")
    updater.update()
    assert (prefix / "VERSION").read_text() == "3\n"


def test_checkout_is_not_overwritten(remote, monkeypatch):
    monkeypatch.setattr(updater, "is_checkout", lambda: True)
    with pytest.raises(updater.UpdateError, match="git pull"):
        updater.update()


def test_unreachable_repo_reports_an_error(remote, monkeypatch, tmp_path):
    monkeypatch.setattr(updater, "REPO_URL", str(tmp_path / "nope"))
    with pytest.raises(updater.UpdateError):
        updater.check()
