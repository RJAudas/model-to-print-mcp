"""No clients, printers or subprocesses are needed to test the comparison gate."""

import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from model_to_print_mcp.validation.slice import SliceError


@pytest.fixture
def session(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from windows_isolation import session

    return session


@pytest.fixture
def evidence():
    return {
        "slices": {name: {"checks": 20, "minimum_walls": 2} for name in ("PLA Basic", "PETG HF")},
    }


def test_verified_slices(session, evidence):
    assert not session.blockers(evidence)
    evidence["slices"]["PETG HF"]["minimum_walls"] = 1
    assert len(session.blockers(evidence)) == 1


def test_unmatched_slices(session, evidence):
    evidence["slices"]["PLA Basic"]["checks"] = 19
    del evidence["slices"]["PETG HF"]
    assert len(session.blockers(evidence)) == 2


def test_paired_prompts_and_recovery(session, tmp_path):
    folder = tmp_path / ".agents/skills/test-model-to-print/references"
    folder.mkdir(parents=True)
    (folder / "modeling.md").write_text(
        "## T · Tray\n> tray\n> tray control\n## B · Bracket\n> bracket\n> bracket control\n"
        "## L · Lid\n> lid\n> lid control\n> follow-up\n## Other\n> unrelated\n",
        encoding="utf-8",
    )
    rows = session.plan(tmp_path)
    assert len(rows) == 30
    for mode in session.MODES:
        chosen = [r for r in rows if r["mode"] == mode]
        assert sum(r["type"] == "natural" for r in chosen) == 5
        assert sum(r["type"] == "control" for r in chosen) == 5
        assert sum(r["recovery"] == "follow-up" for r in chosen) == 2
    assert not any(r["prompt"] in ("follow-up", "unrelated") for r in rows)


def test_cli_only_reopens_the_current_local_project(session, tmp_path):
    staging = ".staging-1234abcd"
    (tmp_path / "exports" / staging / "studio/reopen").mkdir(parents=True)
    cmd = session.slicing.command(tmp_path, "studio.exe", staging, "reopen")
    assert cmd[-1] == str(tmp_path / "exports" / staging / "studio/reopen.3mf")
    assert cmd[cmd.index("--slice") + 1] == "0"
    for folder, action in ((staging, "print"), ("../another", "draft")):
        with pytest.raises(ValueError):
            session.slicing.command(tmp_path, "studio.exe", folder, action)


def test_length_comes_from_live_scene(session):
    case = {"case": "T", "variant": "57 mm"}
    name = "Loose rail 48 mm"
    rail = {"selected": True, "name": name, "dims": [48, 16, 6]}
    scene = {
        "mode": "OBJECT",
        "system": "METRIC",
        "scale": 0.001,
        "active": name,
        "objects": [rail, {"selected": False}],
    }
    with pytest.raises(RuntimeError):
        session.comparison.validate(scene, case)
    rail["dims"][0] = 57
    session.comparison.validate(scene, case)


def test_changed_maker_skill_rejected_before_case(session, tmp_path):
    with ZipFile(BytesIO(), "w") as archive:
        name = "skills/model-to-print/SKILL.md"
        archive.writestr(name, "original")
        archive.extractall(tmp_path)
        session.verify_archive(tmp_path, archive)
        (tmp_path / name).write_text("later guidance")
        with pytest.raises(RuntimeError, match="pinned revision"):
            session.verify_archive(tmp_path, archive)


@pytest.mark.parametrize(
    "options",
    [
        ["--modeling-case", "1"],
        ["--modeling-case", "1", "--skill", "--run"],
        ["--modeling-preflight", "--run"],
    ],
)
def test_only_explicit_case_can_start_a_turn(session, tmp_path, monkeypatch, options):
    import session_uat

    project = tmp_path / "Documents/ChatGPT/UAT Sessions"
    project.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(sys, "argv", ["uat", str(tmp_path), "--project", str(project), *options])
    monkeypatch.setattr(session.comparison, "run_case", lambda *_: pytest.fail("Started a case"))
    monkeypatch.setattr(session, "preflight", lambda *_: pytest.fail("Started a preflight"))
    with pytest.raises(SystemExit) as error:
        session_uat.main()
    assert error.value.code == 2


def test_case_requires_matching_slices_and_host_queue(session, tmp_path, monkeypatch, evidence):
    root = tmp_path / "results"
    project = tmp_path / "project"
    (root / "lab/stdio").mkdir(parents=True)
    case = {"mode": "lab"}
    report = {
        "status": "preflight passed",
        "baseline": session.PIN,
        "runner": "runner",
        "model": {"name": "matched"},
        "project": str(project),
        "configurations": dict.fromkeys(session.MODES, evidence),
    }
    store = session.worker.store
    store(root / "plan.json", [case])
    store(root / "lab/stdio/inventory.json", ["execute_blender_code"])
    monkeypatch.setattr(session, "baseline", lambda folder, existing: folder / "baseline")
    monkeypatch.setattr(session, "plan", lambda _: [case])
    monkeypatch.setattr(session.checks, "git", lambda *_: "runner")
    monkeypatch.setattr(session.checks, "environment", lambda *_, **kw: {})
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    slot = session.slice_queue.slot
    queue = tmp_path / "queue"
    monkeypatch.setattr(session.slice_queue, "slot", lambda: slot(root=queue, wait=0))

    def application(folder, *args, **kwargs):
        with pytest.raises(SliceError, match="queue timed out"), slot(root=queue, wait=0):
            pytest.fail("Studio was not reserved during the case")
        folder.mkdir()
        return {"mcp": {}, "scripting": []}

    monkeypatch.setattr(session, "application", application)
    monkeypatch.setattr(session, "shutdown", lambda *_: None)
    evidence["slices"]["PETG HF"]["checks"] = 19
    store(root / "preflight.json", report)
    with pytest.raises(ValueError, match="matching preflight"):
        session.comparison.run_case(root, project, 1)
    evidence["slices"]["PETG HF"]["checks"] = 20
    store(root / "preflight.json", report)
    with slot(root=queue), pytest.raises(SliceError, match="queue timed out"):
        session.comparison.run_case(root, project, 1)
    assert not (root / "run-01").exists()
    session.comparison.run_case(root, project, 1)
    assert session.worker.read(root / "run-01/complete.json")["studio_queue_wait_s"] >= 0
