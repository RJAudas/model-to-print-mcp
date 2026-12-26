"""Exercise the local test policy without launching the suites recursively."""

from pathlib import Path
from types import SimpleNamespace

import pytest

SHA = "a" * 40


@pytest.fixture
def checks(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    import checks

    monkeypatch.setattr(checks, "revision", lambda root: (SHA, True))
    return checks


def test_suite_membership(checks, tmp_path):
    # Full includes each smoke step once. Every integration input is required.
    settings = {
        "plates": dict.fromkeys(
            ("project", "slices", "marks", "solo_project", "solo_slices"), str(tmp_path)
        )
    }
    smoke = list(checks.commands(tmp_path, tmp_path, {}, False))
    full = list(checks.commands(tmp_path, tmp_path, settings, True))
    assert [name for name, _ in smoke] == ["sync", "ruff", "unit", "blender"]
    assert full[: len(smoke)] == smoke
    assert [name for name, _ in full[len(smoke) :]] == [
        "clean",
        "blocked",
        "pair",
        "bends",
        "plates",
    ]
    assert full[2][1][1:4] == ["-m", "pytest", "-q"]
    del settings["plates"]["marks"]
    with pytest.raises(ValueError, match="plates.marks"):
        list(checks.commands(tmp_path, tmp_path, settings, True))


def test_missing_studio_cannot_silently_skip(checks, monkeypatch, tmp_path):
    for key in ("BLENDER_EXE", "BLENDER_LAB_EXE", "BLENDER_LAB_ADDON"):
        monkeypatch.setenv(key, str(tmp_path))
    monkeypatch.delenv("MODEL_TO_PRINT_STUDIO", raising=False)
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k something")
    monkeypatch.setenv("PYTHONOPTIMIZE", "1")
    env = checks.environment({}, False)
    assert "PYTEST_ADDOPTS" not in env and "PYTHONOPTIMIZE" not in env
    with pytest.raises(ValueError, match="MODEL_TO_PRINT_STUDIO"):
        checks.environment({}, True)
    with pytest.raises(ValueError, match="No Studio"):
        checks.verify_step("clean", tmp_path)


def test_skipped_tests_and_deadline_cannot_pass(checks, tmp_path, monkeypatch):
    (tmp_path / "unit.xml").write_text("<testsuite><testcase><skipped/></testcase></testsuite>")
    with pytest.raises(ValueError, match="skipped"):
        checks.verify_step("unit", tmp_path)
    monkeypatch.setattr(checks, "environment", lambda *_: {})
    monkeypatch.setattr(checks, "LIMIT", 0)
    assert checks.check("smoke", tmp_path, tmp_path) == 2
    assert "five minutes" in checks.read(tmp_path / "smoke.json")["error"]


def test_release_needs_current_complete_pass(checks, tmp_path, monkeypatch):
    def run(mode):
        return checks.check(mode, tmp_path, tmp_path)

    def success(root, state, full, report, start):
        report["completed"] = list(checks.FULL if full else checks.SMOKE)

    monkeypatch.setattr(checks, "run_checks", success)
    assert run("release") == 2
    assert run("smoke") == 0
    assert run("release") == 2
    assert run("full") == run("release") == 0
    monkeypatch.setattr(checks, "revision", lambda root: ("b" * 40, True))
    assert run("release") == 2
    monkeypatch.setattr(checks, "revision", lambda root: (SHA, False))
    assert run("release") == 2
    monkeypatch.setattr(checks, "revision", lambda root: (SHA, True))

    def fail(*args):
        assert not checks.passed(tmp_path, SHA)
        raise ValueError("missing inputs")

    monkeypatch.setattr(checks, "run_checks", fail)
    assert run("full") == 2
    assert run("release") == 2
    monkeypatch.setattr(checks, "run_checks", success)
    assert run("smoke") == 0
    assert run("release") == 2


def test_dirty_or_changing_checkout_never_qualifies(checks, tmp_path, monkeypatch):
    revisions = iter([(SHA, False), (SHA, True), ("b" * 40, True)])
    monkeypatch.setattr(checks, "revision", lambda root: next(revisions))

    def success(root, state, full, report, start):
        report["completed"] = list(checks.FULL)

    monkeypatch.setattr(checks, "run_checks", success)
    assert checks.check("full", tmp_path, tmp_path) == 0
    assert not checks.passed(tmp_path, SHA)
    assert checks.check("full", tmp_path, tmp_path) == 2
    assert not checks.passed(tmp_path, SHA)


def test_nightly_retries_and_skips_only_a_complete_pass(checks, tmp_path, monkeypatch):
    checks.save(tmp_path / "settings.json", {"remote": "remote"})
    clones = []
    latest = SHA
    monkeypatch.setattr(checks, "revision", lambda root: (latest, True))

    def git(root, action, *args):
        if action == "ls-remote":
            return f"{latest}\trefs/heads/main"
        assert action == "clone"
        clones.append(Path(args[-1]))
        assert clones[-1] != tmp_path

    monkeypatch.setattr(checks, "git", git)
    monkeypatch.setattr(checks, "environment", lambda *_: {})
    monkeypatch.setattr(checks, "verify_step", lambda *_: None)
    monkeypatch.setattr(checks, "commands", lambda *_: [(name, [name]) for name in checks.FULL])

    def complete(cmd, **kwargs):
        return SimpleNamespace(returncode=int(len(clones) == 1 and cmd == ["pair"]))

    monkeypatch.setattr(checks.subprocess, "run", complete)
    assert checks.check("nightly", tmp_path, tmp_path) == 1
    assert not checks.passed(tmp_path, SHA)
    assert checks.check("release", tmp_path, tmp_path) == 2
    assert checks.check("nightly", tmp_path, tmp_path) == 0
    assert checks.passed(tmp_path, SHA)
    assert checks.check("nightly", tmp_path, tmp_path) == 0
    assert checks.read(tmp_path / "nightly.json")["status"] == "skipped"
    assert len(clones) == 2 and all(not p.exists() for p in clones)
    latest = "c" * 40
    assert checks.check("nightly", tmp_path, tmp_path) == 0
    assert len(clones) == 3 and checks.passed(tmp_path, latest)
