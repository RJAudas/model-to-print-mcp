"""Background verification invariants. Uses no modeler, slicer or desktop input."""

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image

from model_to_print_mcp import evidence, preview, quiet, slice_queue
from model_to_print_mcp.studio_run import attempt
from model_to_print_mcp.validation.slice import SliceError


def part():
    return {"parts": {"23": [[[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]]]}}


@pytest.mark.parametrize("occupied", [False, True])
def test_uat_workers_get_separate_clients(tmp_path, monkeypatch, occupied):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from session_uat import client_folder

    project = tmp_path / "project"
    project.mkdir()
    instructions = project / "AGENTS.md"
    if occupied:
        instructions.write_text("other work")
    first = client_folder(project, tmp_path / "first")
    second = client_folder(project, tmp_path / "second")
    for folder in (first, second):
        assert folder.parent == tmp_path and not any(folder.iterdir())
    (first / "can.scad").write_text("first")
    (second / "can.scad").write_text("second")
    assert (first / "can.scad").read_text() == "first"
    assert (second / "can.scad").read_text() == "second"
    if occupied:
        assert instructions.read_text() == "other work"
    else:
        assert not any(project.iterdir())
    with pytest.raises(FileExistsError):
        client_folder(project, tmp_path / "first")
    with pytest.raises(ValueError):
        client_folder(project, project / "run")


def test_uat_waits_for_successful_review(monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from session_uat import ready_for_approval

    result = {"review": {"review_required": True}, "passed": True}
    calls = [
        {
            "tool": "sample_linear_motion",
            "status": "completed",
            "result": {"structuredContent": result},
        }
    ]
    question = "Are you happy with this design for slicing?"
    assert ready_for_approval(calls, question)
    assert ready_for_approval(calls, "Do you approve the updated bracket?")
    assert not ready_for_approval(calls, "Are you happy with 16 mm of travel?")
    result["passed"] = False
    assert not ready_for_approval(calls, question)
    result.clear()
    assert not ready_for_approval(calls, question)


def test_open_mesh_projection_marks_edges():
    data = part() | {"invalid": ["23"]}
    with Image.open(BytesIO(preview.render("model", data))) as picture:
        assert any(rgb == (255, 225, 92) for _, rgb in picture.getcolors(1_000_000))


@pytest.mark.parametrize("failed", [False, True])
def test_preview_history_no_replay(failed):
    history = evidence.History()
    service = SimpleNamespace(scene={"target_id": "target"})
    calls = []

    async def operation():
        calls.append(1)
        evidence.current.get().model(part())
        return {"passed": not failed, "job_id": None if failed else "ok"}

    reply = asyncio.run(history.check(service, "mesh", operation(), False))
    key = reply.structuredContent["evidence"]["id"]
    assert reply.structuredContent["passed"] is not failed
    assert len(reply.content) == 1 + failed
    assert history.find(key).content[-1].type == "image"
    assert len(calls) == 1 and evidence.current.get() is None
    with pytest.raises(ValueError, match="expired"):
        evidence.History().find(key)
    for _ in range(8):
        history.save(evidence.Evidence({}))
    with pytest.raises(ValueError, match="expired"):
        history.find(key)


def test_renderer_failure_preserves_refusal(monkeypatch):
    history = evidence.History()

    def broken(*_):
        raise OSError("private failure")

    async def refuse():
        evidence.current.get().model(part())
        raise ValueError("Wall check failed")

    monkeypatch.setattr(preview, "render", broken)
    r = asyncio.run(history.check(SimpleNamespace(scene={}), "export", refuse(), False))
    assert r.isError and r.structuredContent["error"] == "Wall check failed"
    assert r.structuredContent["evidence"]["preview_incomplete"]
    assert "private failure" not in str(r)


def test_queue_lease_and_timeout(tmp_path):
    (tmp_path / "000.ticket").touch()
    with (
        slice_queue.slot(root=tmp_path),
        pytest.raises(SliceError, match="queue timed out"),
        slice_queue.slot(root=tmp_path, wait=0),
    ):
        pytest.fail("overlapping jobs")
    assert not list(tmp_path.glob("*.ticket"))
    with slice_queue.slot(root=tmp_path):
        pass


def test_cancelled_waiter_never_launches(tmp_path):
    entered = threading.Event()
    stop = threading.Event()

    def wait():
        token = slice_queue.cancelled.set(stop)
        try:
            entered.set()
            with slice_queue.slot(root=tmp_path, wait=3):
                pytest.fail("cancelled waiter launched")
        finally:
            slice_queue.cancelled.reset(token)

    with ThreadPoolExecutor(1) as pool, slice_queue.slot(root=tmp_path):
        future = pool.submit(wait)
        assert entered.wait(2)
        stop.set()
        with pytest.raises(SliceError, match="cancelled"):
            future.result(timeout=4)
    assert not list(tmp_path.glob("*.ticket"))


def test_trace_opt_in_and_separate_attempts(monkeypatch, tmp_path):
    state = tmp_path / "private"
    monkeypatch.setenv("MODEL_TO_PRINT_STATE", str(state))
    monkeypatch.delenv("MODEL_TO_PRINT_TRACE", raising=False)
    with attempt(tmp_path, "draft", []) as (out, _):
        (out / "result.json").write_text("{}")
    assert not state.exists()
    monkeypatch.setenv("MODEL_TO_PRINT_TRACE", "1")
    with (
        evidence.collect(SimpleNamespace(scene={"target_id": "id"}), "export") as data,
        attempt(tmp_path, "reopen", []) as (out, _),
    ):
        (out / "result.json").write_text("{}")
    manifest = json.loads(next(state.glob("attempts/*/attempt.json")).read_bytes())
    assert manifest["evidence_id"] == data.key and manifest["stage"] == "reopen"
    assert manifest["source"]["target_id"] == "id" and "result.json" in manifest["sha256"]


@pytest.mark.skipif(os.name != "nt", reason="Windows start-up isolation")
def test_child_belongs_to_disposable_desktop(tmp_path):
    """Inspect only the test child's own startup desktop, never its contents."""
    code = (
        "import win32api as a, win32service as s; "
        "d=s.GetThreadDesktop(a.GetCurrentThreadId()); "
        "print(s.GetUserObjectInformation(d,s.UOI_NAME)); raise SystemExit(17)"
    )
    receipt = tmp_path / "child.jsonl"
    result = subprocess.run(
        quiet.command([sys.executable, "-c", code], receipt),
        timeout=15,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    assert result.returncode == 17, result.stderr
    assert result.stdout.strip().startswith(b"ModelToPrint_")
    start, end = map(json.loads, receipt.read_bytes().splitlines())
    assert start["isolated"] and end["exit"] == 17 and end["end_ns"] >= start["start_ns"]


@pytest.mark.skipif(os.name != "nt", reason="Windows job lifetime")
def test_supervisor_timeout_ends_only_owned_child(tmp_path):
    import win32api
    import win32event

    ready = tmp_path / "ready"
    code = "import pathlib, sys, time; pathlib.Path(sys.argv[1]).touch(); time.sleep(30)"
    cmd = quiet.command([sys.executable, "-c", code, str(ready)], tmp_path / "log")
    with subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as proc:
        try:
            # Allow slow starts without making every successful run pay that delay.
            deadline = time.monotonic() + 10
            while not ready.exists():
                assert proc.poll() is None and time.monotonic() < deadline
                time.sleep(0.01)
            with pytest.raises(subprocess.TimeoutExpired):
                proc.wait(timeout=0.05)
            pid = json.loads((tmp_path / "log").read_bytes())["pid"]
            child = win32api.OpenProcess(0x00100000, False, pid)
        finally:
            proc.kill()
            proc.wait()
        assert win32event.WaitForSingleObject(child, 3000) == win32event.WAIT_OBJECT_0
