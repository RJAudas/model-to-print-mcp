import asyncio
import hashlib
import json
import os
import shutil
import struct
import subprocess
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from wall_case import companion, gcode, project

from model_to_print_mcp import server
from model_to_print_mcp.lab import program, unpack, validate_schema
from model_to_print_mcp.process import SETTINGS
from model_to_print_mcp.server import mcp
from model_to_print_mcp.validation.placement import UnverifiedPlacement
from model_to_print_mcp.validation.session import Session
from model_to_print_mcp.validation.stl import output_path, verify
from model_to_print_mcp.validation.walls import InterruptedWall


def run(coro):
    return asyncio.run(coro)


@pytest.mark.parametrize(
    "name", ["../file", "f/a", "f\\b", "C:", ".", "NUL", "COM1", "A.", "two words", ""]
)
def test_unsafe_names(tmp_path, name):
    with pytest.raises(ValueError):
        output_path(tmp_path, name)


def test_tool_inventory_and_packaging():
    assert mcp.name == "model-to-print-mcp"
    tools = run(mcp.list_tools())
    assert {t.name for t in tools} == {
        "inspect_scene",
        "check_mesh",
        "sample_linear_motion",
        "export_stl",
        "analyze_print_features",
        "inspect_pose",
        "rig_model",
        "pose_model",
        "make_print_parts",
        "check_assembly",
        "create_dovetail_slide",
        "verify_slice",
        "prepare_stl",
    }
    for t in tools:
        assert "code" not in t.inputSchema["properties"]
        assert t.outputSchema is not None
    example = "a'); this_is_data_only('"
    src = program("inspect", {"text": example})
    assert example not in src and "def run_request(" in src
    compile(src, "worker", "exec")
    with pytest.raises(RuntimeError):
        validate_schema(tools)


def test_discovery_explains_reusable_results_and_export_destination():
    # Clients without the maker skill see tools/list before they have any example data.
    tools = {tool.name: tool for tool in run(mcp.list_tools())}
    assert "screw motion" in mcp.instructions
    assert "dimensions_mm" in tools["inspect_scene"].description
    assert tools["inspect_scene"].inputSchema["properties"]["watch"]["default"] is False
    assert "job_id" in tools["check_mesh"].description
    assert "review_required" in tools["check_mesh"].description
    assert tools["check_mesh"].inputSchema["properties"]["review_required"]["default"] is False
    assert "first_blocked_mm" in tools["sample_linear_motion"].description
    assert "revision" in tools["sample_linear_motion"].description
    assert "full_travel" in tools["create_dovetail_slide"].description
    motion = tools["sample_linear_motion"]
    assert "reverse_mm" in motion.description
    reverse = motion.inputSchema["properties"]["reverse_mm"]
    assert reverse["default"] == reverse["minimum"] == 0 and reverse["maximum"] == 10000
    export = tools["export_stl"]
    assert "approved_revision" in export.inputSchema["properties"]
    assert "approved_revision" in export.description
    assert "slic" in export.description.lower()
    assert "unchecked" in export.description.lower()
    folder = export.inputSchema["properties"]["folder"]
    assert "name" in folder["description"].lower()
    assert "path" in folder["description"].lower()
    collection = tools["create_dovetail_slide"].inputSchema["properties"]["collection"]
    assert collection["default"] == "Dovetail"
    for field in (folder, collection):
        assert "spaces" in field["description"]
        assert field["pattern"] == "^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$"


@pytest.mark.parametrize(
    "data",
    [
        None,
        {},
        {"status": "error"},
        {"status": "ok", "result": "x"},
        {"status": "ok", "result": {"ok": True, "data": "invalid"}},
    ],
)
def test_lab_rejects_invalid_responses(data):
    with pytest.raises(ConnectionError):
        unpack(SimpleNamespace(isError=False, structuredContent=data))


def test_lab_rejects_transport_errors():
    with pytest.raises(ConnectionError):
        unpack(SimpleNamespace(isError=True))


class StandIn:
    def __init__(self):
        self.fail_motion = True
        self.calls = []
        self.truncate = False
        self.hang = False
        self.parts = {
            str(i): {
                "name": f"Item {i}",
                "id": str(i),
                "fingerprint": f"v{i}",
                "passed": True,
                "bounds_mm": [[0, 0, 0], [1, 1, 0]],
                "dimensions_mm": [1, 1, 0],
                "triangles": 1,
                "slide": "",
                "role": "",
            }
            for i in range(1, 4)
        }

    async def call(self, action, **kw):
        self.calls.append(action)
        if action == "inspect":
            return {
                "pid": 1,
                "file": "fixture.blend",
                "scene": "Example",
                "scene_key": "a" * 32,
                "target_id": "test",
                "scale": 0.001,
                "objects": list(self.parts.values()),
                "count": 3,
                "blender": "5.2",
            }
        if action == "check":
            return {"passed": True, "parts": {i: self.parts[i].copy() for i in kw["ids"]}}
        if action == "motion":
            blocks = [0, 1 if self.fail_motion else 0, 0]
            samples = [
                {"mm": i, "overlap_mm3": {k: v for k in kw["fixed"]}} for i, v in enumerate(blocks)
            ]
            return {
                "passed": not self.fail_motion,
                "samples": samples,
                "first_blocked_mm": 1 if self.fail_motion else None,
                "inconclusive_mm": [],
                "parts": {k: self.parts[k] for k in kw["expected"]},
            }
        if action == "stage":
            if self.hang:
                raise TimeoutError()
            for i in kw["ids"]:
                path = Path(kw["directory"]) / f"part-{i}.stl"
                path.write_bytes(b"bad" if i == "2" and self.truncate else TRIANGLE)
            return {"files": [{"id": i, "name": self.parts[i]["name"]} for i in kw["ids"]]}
        raise AssertionError(action)


TRIANGLE = bytes(80) + struct.pack("<I12fH", 1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)


@pytest.fixture
def service(tmp_path, monkeypatch):
    for name in ("STATE", "OUTPUT", "STUDIO", "PROFILES"):
        monkeypatch.delenv("BLENDER_PRINT_" + name, raising=False)
    monkeypatch.delenv("MODEL_TO_PRINT_STUDIO", raising=False)
    monkeypatch.delenv("MODEL_TO_PRINT_PROFILES", raising=False)
    monkeypatch.setenv("MODEL_TO_PRINT_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("MODEL_TO_PRINT_OUTPUT", str(tmp_path / "out"))
    s = Session(StandIn())
    run(s.inspect())
    return s


def job(s):
    return run(s.check("test", ["1", "2"]))["job_id"]


def test_watch_is_opt_in_and_bound_to_the_inspected_build(service, tmp_path, monkeypatch):
    ctx = SimpleNamespace(request_context=SimpleNamespace(lifespan_context=lambda: service))
    launches = []
    target = "test"
    original = service.lab.call
    created = []

    async def call(action, **kw):
        if action == "create":
            created.append(kw)
            return {
                "rail_id": "1",
                "carriage_id": "2",
                "parts": {k: service.lab.parts[k] for k in ("1", "2")},
            }
        assert "watch" not in kw
        return dict(await original(action, **kw), target_id=target)

    def launch(args, **opts):
        assert "--disable-autoexec" in args and "--offline-mode" in args
        assert Path(args[args.index("--python") + 1]).name == "viewer.py"
        assert "-b" not in args and opts["stdin"] == subprocess.DEVNULL
        root = opts["cwd"]
        assert root.parent == service.state / "watch"
        assert Path(opts["env"]["BLENDER_USER_CONFIG"]).parent == root
        (root / "ready").touch()
        launches.append(root)
        return SimpleNamespace(pid=999, poll=lambda: None)

    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(service.lab, "call", call)
    monkeypatch.setenv("BLENDER_EXE", str(tmp_path / "missing"))
    assert "watch" not in run(server.inspect_scene(ctx)).structuredContent
    run(service.create(target))
    assert "watch_folder" not in created[-1]
    with pytest.raises(ValueError, match="historical"):
        run(server.inspect_scene(ctx, watch=True, evidence_id="a" * 32))
    with pytest.raises(ValueError, match="BLENDER_EXE"):
        run(server.inspect_scene(ctx, watch=True))
    assert not launches
    binary = tmp_path / "trusted.exe"
    binary.touch()
    monkeypatch.setenv("BLENDER_EXE", str(binary))
    info = run(server.inspect_scene(ctx, watch=True)).structuredContent["watch"]
    assert info["viewer_pid"] == 999 and "milestone" in info["custom_script_setup"]
    assert run(service.inspect(watch=True))["watch"] == run(service.inspect())["watch"] == info
    run(service.create(target))
    assert len(launches) == 1 and created[-1]["watch_folder"] == str(launches[0])
    service.viewer.process.poll = lambda: 0
    run(service.create(target))
    assert "watch_folder" not in created[-1]
    assert "watch" not in run(service.inspect())
    run(service.inspect(watch=True))
    assert len(launches) == 2 and launches[0] != launches[1]
    target = "other"
    assert "watch" not in run(service.inspect())
    run(service.create(target))
    assert "watch_folder" not in created[-1]


def sample(s, key, fixed=("2", "3"), distance=2):
    return run(
        s.sample(key, moving="1", fixed=list(fixed), axis="X", travel_mm=distance, step_mm=1)
    )


def test_one_lazy_bridge_and_motion_job_across_file_checks(service, tmp_path, monkeypatch):
    owners = []

    @asynccontextmanager
    async def pinned():
        owners.append(asyncio.current_task())
        try:
            yield service.lab
        finally:
            owners.append(asyncio.current_task())

    monkeypatch.setattr(server, "connect", pinned)
    monkeypatch.delenv("MODEL_TO_PRINT_INPUT", raising=False)
    project(tmp_path, plates=2)

    async def exercise():
        async with server.lifespan(mcp) as live:
            ctx = SimpleNamespace(request_context=SimpleNamespace(lifespan_context=live))
            with pytest.raises(ValueError, match="MODEL_TO_PRINT_INPUT"):
                await server.verify_slice("part.3mf", ".")
            assert not owners
            await asyncio.create_task(server.inspect_scene(ctx))
            checked = await asyncio.create_task(server.check_mesh(ctx, "test", ["1", "2"], True))
            key = checked.structuredContent["job_id"]
            result = await server.sample_linear_motion(ctx, key, "1", ["2", "3"], travel_mm=2)
            assert result.structuredContent["first_blocked_mm"] == 1
            monkeypatch.setenv("MODEL_TO_PRINT_INPUT", str(tmp_path))
            before = service.lab.calls.copy()
            assert len((await server.verify_slice("part.3mf", "."))["wall_bends"]) == 2
            assert before == service.lab.calls
            with pytest.raises(ValueError, match="motion check"):
                await server.export_stl(ctx, key, "forbidden")
            assert len(owners) == 1 and "stage" not in service.lab.calls
        assert len(owners) == 2 and owners[0] is owners[1] and owners[0].done()

    run(exercise())


def test_failed_lab_start_does_not_stop_file_checks_or_next_inspection(service, tmp_path, monkeypatch):
    starts = []

    @asynccontextmanager
    async def flaky():
        starts.append(asyncio.current_task())
        if len(starts) == 1:
            raise RuntimeError("private diagnostic")
        yield service.lab

    project(tmp_path)
    monkeypatch.setenv("MODEL_TO_PRINT_INPUT", str(tmp_path))
    monkeypatch.setattr(server, "connect", flaky)

    async def exercise():
        async with server.lifespan(mcp) as live:
            with pytest.raises(RuntimeError, match="Lab unavailable") as error:
                await live().inspect()
            assert "private diagnostic" not in str(error.value)
            assert (await server.verify_slice("part.3mf", "."))["wall_bends"]
            assert len(starts) == 1
            assert (await live().inspect())["target_id"] == "test"
            assert len(starts) == 2

    run(exercise())


def test_approval_tracks_latest_sweep_including_nonexported_stop(service, tmp_path):
    service.lab.fail_motion = False
    checked = run(service.check("test", ["1", "2"], review_required=True))
    key = checked["job_id"]
    first = sample(service, key)
    old = first["review"]
    assert old == {
        "target_id": "test",
        "pid": 1,
        "file": "fixture.blend",
        "scene": "Example",
        "export_ids": ["1", "2"],
        "review_required": True,
        "revision": old["revision"],
    }
    assert old["revision"] != checked["review"]["revision"]
    service.lab.parts["3"]["fingerprint"] = "moved"
    latest = sample(service, key)
    assert latest["passed"] and latest["job_id"] == key
    assert latest["review"]["revision"] != old["revision"]
    for approval in (None, old["revision"], checked["review"]["revision"]):
        with pytest.raises(ValueError, match="review"):
            run(service.export(key, "stale", approved_revision=approval))
    assert "stage" not in service.lab.calls
    assert not (tmp_path / "out/stale").exists()
    result = run(service.export(key, "fresh", approved_revision=latest["review"]["revision"]))
    assert result["review"] == latest["review"]
    assert result["studio_project"]["status"] == "unconfigured"
    assert {p.name for p in (tmp_path / "out/fresh").iterdir()} == {"part-1.stl", "part-2.stl"}


def test_same_names_in_another_project_cannot_inherit_review(service, monkeypatch):
    first = run(service.check("test", ["1"], review_required=True))
    original = service.lab.call

    async def other_instance(action, **kwargs):
        data = await original(action, **kwargs)
        if action == "inspect":
            data.update(target_id="elsewhere", pid=2, file="other.blend", scene_key="b" * 32)
        return data

    monkeypatch.setattr(service.lab, "call", other_instance)
    run(service.inspect())
    with pytest.raises(ValueError, match="scene"):
        run(service.create("test"))
    with pytest.raises(ValueError, match="job"):
        run(service.export(first["job_id"], "wrong", approved_revision=first["review"]["revision"]))
    other = run(service.check("elsewhere", ["1"]))
    assert not other["review"]["review_required"]
    with pytest.raises(ValueError, match="review"):
        run(service.export(other["job_id"], "wrong", approved_revision=first["review"]["revision"]))
    assert not {"create", "stage"}.intersection(service.lab.calls)
    assert run(service.export(other["job_id"], "direct"))["files"]


def test_review_survives_stale_stage_and_overlapping_recheck(service, monkeypatch):
    first = run(service.check("test", ["1", "2"], review_required=True))
    original = service.lab.call

    async def changed(action, **kwargs):
        if action == "stage":
            raise ValueError("Missing, duplicate or replaced part.")
        return await original(action, **kwargs)

    monkeypatch.setattr(service.lab, "call", changed)
    with pytest.raises(ValueError, match="replaced part.*review"):
        run(service.export(first["job_id"], "stale", approved_revision=first["review"]["revision"]))
    assert first["job_id"] not in service.jobs
    run(service.inspect())
    retry = run(service.check("test", ["2"]))
    assert retry["review"]["review_required"]
    with pytest.raises(ValueError, match="review"):
        run(service.export(retry["job_id"], "retry"))
    service.lab.fail_motion = True
    assert sample(service, job(service)).get("review") is None


def test_block_reconnect_and_recover(service, tmp_path):
    key = job(service)
    assert not sample(service, key)["passed"]
    for s in (service, Session(service.lab)):
        run(s.inspect())
        key = job(s)
        with pytest.raises(ValueError):
            run(s.export(key, "forbidden"))
        with pytest.raises(ValueError):
            sample(s, key, ("2",))
        with pytest.raises(ValueError):
            sample(s, key, distance=1)
        assert not (tmp_path / "out/forbidden").exists()
    s.lab.fail_motion = False
    assert sample(s, key)["passed"]
    batch = run(s.export(key, "valid"))
    assert len(batch["files"]) == 2
    with pytest.raises(ValueError):
        run(s.export(key, "valid"))


def test_reverse_sweep_explains_required_motion_after_recheck(service):
    service.lab.fail_motion = False
    assert sample(service, job(service))["passed"]
    key = job(service)
    with pytest.raises(ValueError, match="axis X, travel 2 mm, step 1 mm"):
        run(service.sample(key, moving="1", fixed=["2", "3"], axis="-X", travel_mm=2, step_mm=1))
    with pytest.raises(ValueError, match="motion check"):
        run(service.export(key, "unverified"))
    assert sample(service, key)["passed"]


def test_two_sided_review_and_reconnect(service, tmp_path, monkeypatch):
    original = service.lab.call
    offsets = [-1.5, -1, 0, 1, 2]

    async def simulate(action, **kw):
        if action != "motion":
            return await original(action, **kw)
        assert kw["reverse_mm"] == 1.5 and kw["travel_mm"] == 2
        stop = -1 if service.lab.fail_motion else None
        return {
            "parts": {k: service.lab.parts[k] for k in kw["expected"]},
            "samples": [{"mm": x, "overlap_mm3": {"2": 0, "3": int(x == stop)}} for x in offsets],
            "passed": stop is None,
            "first_blocked_mm": stop,
            "inconclusive_mm": [],
        }

    monkeypatch.setattr(service.lab, "call", simulate)
    args = {"moving": "1", "fixed": ["2", "3"], "axis": "X", "travel_mm": 2, "step_mm": 1}
    blocked = run(service.sample(job(service), **args, reverse_mm=1.5))
    assert not blocked["passed"] and blocked["first_blocked_mm"] == -1
    assert "review" not in blocked
    fresh = Session(service.lab)
    run(fresh.inspect())
    key = run(fresh.check("test", ["1", "2"], review_required=True))["job_id"]
    for reverse in (0, 1, 2):
        with pytest.raises(ValueError, match="reverse 1.5 mm"):
            run(fresh.sample(key, **args, reverse_mm=reverse))
        with pytest.raises(ValueError, match="motion check"):
            run(fresh.export(key, "partial"))
    assert not (tmp_path / "out").exists()
    service.lab.fail_motion = False
    first = run(fresh.sample(key, **args, reverse_mm=1.5))["review"]["revision"]
    offsets[0] = 0  # A response of the right length can still omit the reverse endpoint.
    with pytest.raises(ValueError, match="Missing motion sample"):
        run(fresh.sample(key, **args, reverse_mm=1.5))
    with pytest.raises(ValueError, match="motion check"):
        run(fresh.export(key, "partial", approved_revision=first))
    offsets[0] = -1.5
    offsets[2:4] = [False, True]
    with pytest.raises(ValueError, match="Missing motion sample"):
        run(fresh.sample(key, **args, reverse_mm=1.5))
    with pytest.raises(ValueError, match="motion check"):
        run(fresh.export(key, "malformed", approved_revision=first))
    offsets[2:4] = [0, 1]
    current = run(fresh.sample(key, **args, reverse_mm=1.5))["review"]["revision"]
    with pytest.raises(ValueError, match="approval"):
        run(fresh.export(key, "old", approved_revision=first))
    assert "stage" not in service.lab.calls
    assert run(fresh.export(key, "both", approved_revision=current))["approved_revision"] == current


def test_legacy_motion_without_reverse_extent(service):
    service.lab.fail_motion = False
    assert sample(service, job(service))["passed"]
    assert service.entries()[0]["motion"] == {"axis": "X", "travel_mm": 2, "step_mm": 1}
    fresh = Session(service.lab)
    run(fresh.inspect())
    args = {"moving": "1", "fixed": ["2", "3"], "axis": "X", "travel_mm": 2, "step_mm": 1}
    key = job(fresh)
    assert run(fresh.sample(key, **args, reverse_mm=0))["passed"]
    with pytest.raises(ValueError, match="original motion"):
        run(fresh.sample(key, **args, reverse_mm=1))
    with pytest.raises(ValueError, match="motion check"):
        run(fresh.export(key, "invalidated"))


def test_reverse_extent_counts_against_budget(service):
    key = job(service)
    args = {"moving": "1", "fixed": ["2", "3"], "axis": "-X", "travel_mm": 250, "step_mm": 1}
    with pytest.raises(ValueError, match="512"):
        run(service.sample(key, **args, reverse_mm=5.1))
    assert not service.entries()
    with pytest.raises(ValueError, match="Incomplete motion result"):
        # Exactly 512 comparisons must reach the worker, which returns only three samples.
        run(service.sample(key, **args, reverse_mm=5))
    assert service.lab.calls.count("motion") == 1


def test_decimal_steps_use_distinct_endpoints(service, monkeypatch):
    original = service.lab.call

    async def full_budget(action, **kw):
        if action != "motion":
            return await original(action, **kw)
        return {
            "parts": {k: service.lab.parts[k] for k in kw["expected"]},
            "samples": [{"mm": i * 3 / 10, "overlap_mm3": {"2": 0}} for i in range(-7, 505)],
            "passed": True,
            "first_blocked_mm": None,
            "inconclusive_mm": [],
        }

    monkeypatch.setattr(service.lab, "call", full_budget)
    key = job(service)
    args = {"moving": "1", "fixed": ["2"], "axis": "X", "reverse_mm": 2.1, "step_mm": 0.3}
    with pytest.raises(ValueError, match="512"):
        run(service.sample(key, **args, travel_mm=151.21))
    assert run(service.sample(key, **args, travel_mm=151.2))["passed"]


def test_motion_argument_error_vs_refused_retry(service, monkeypatch):
    monkeypatch.setattr("model_to_print_mcp.server.session", lambda ctx: service)
    service.lab.fail_motion = False
    key = run(service.check("test", ["1", "2"], review_required=True))["job_id"]
    revision = sample(service, key)["review"]["revision"]
    args = {"job_id": key, "moving": "1", "fixed": ["2", "3"], "travel_mm": 2}
    with pytest.raises(ToolError, match="reverse_mm"):
        run(mcp.call_tool("sample_linear_motion", {**args, "reverse_mm": -1}))
    assert run(service.export(key, "same", approved_revision=revision))["files"]
    with pytest.raises(ToolError, match="original motion"):
        run(mcp.call_tool("sample_linear_motion", {**args, "reverse_mm": 1}))
    with pytest.raises(ValueError, match="motion check"):
        run(service.export(key, "mismatch", approved_revision=revision))


def test_rename_preserves_motion_requirements(service, tmp_path, monkeypatch):
    monkeypatch.delenv("MODEL_TO_PRINT_STATE")
    monkeypatch.setenv("BLENDER_PRINT_STATE", str(tmp_path / "state"))
    old = Session(service.lab)
    run(old.inspect())
    assert not sample(old, job(old))["passed"]
    monkeypatch.delenv("BLENDER_PRINT_STATE")
    monkeypatch.setenv("MODEL_TO_PRINT_STATE", str(tmp_path / "state"))
    new = Session(service.lab)
    run(new.inspect())
    with pytest.raises(ValueError, match="motion check"):
        run(new.export(job(new), "forbidden"))
    assert not (tmp_path / "out/forbidden").exists()


def test_default_journal_survives_rename(service, tmp_path, monkeypatch):
    monkeypatch.delenv("MODEL_TO_PRINT_STATE")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    previous = tmp_path / ".blender-print-mcp"
    previous.mkdir()
    assert Session(service.lab).state == previous
    (tmp_path / ".model-to-print-mcp").mkdir()
    with pytest.raises(ValueError, match="Two state folders"):
        Session(service.lab)
    monkeypatch.setenv("MODEL_TO_PRINT_STATE", str(previous))
    assert Session(service.lab).state == previous


def test_conflicting_profiles_fail_closed(service, monkeypatch):
    monkeypatch.setenv("BLENDER_PRINT_OUTPUT", "different")
    with pytest.raises(ValueError, match="Conflicting"):
        run(service.export(job(service), "ambiguous"))


def test_second_file_failure_rolls_back(service, tmp_path):
    service.lab.truncate = True
    with pytest.raises(ValueError):
        run(service.export(job(service), "failed"))
    assert not list((tmp_path / "out").iterdir())


def test_orientation_never_bypasses_staging(service, tmp_path):
    key = job(service)
    with pytest.raises(ValueError, match="axis"):
        run(service.export(key, "wrong", {"3": "X"}))
    assert "stage" not in service.lab.calls
    with pytest.raises(ValueError, match="flat ends"):
        run(service.export(key, "unsupported", {"2": "Z"}))
    assert not list((tmp_path / "out").iterdir())
    result = run(service.export(key, "plain"))
    assert result["slicer_defaults"]["wall_generator"] == "arachne"
    assert result["studio_project"]["status"] == "unconfigured"
    assert all(f["orientation"]["mode"] == "bed_comparison" for f in result["files"])


@pytest.mark.parametrize("setting", ["MODEL_TO_PRINT_STUDIO", "MODEL_TO_PRINT_PROFILES"])
def test_partial_configuration_cannot_fall_back_to_stl(service, tmp_path, monkeypatch, setting):
    monkeypatch.setenv(setting, str(tmp_path))
    with pytest.raises(ValueError, match="Configure both"):
        run(service.export(job(service), "missing"))
    assert not list((tmp_path / "out").iterdir())


def test_required_bends_need_current_part_and_studio(service, tmp_path):
    key = job(service)
    with pytest.raises(ValueError, match="exported part IDs"):
        run(service.export(key, "wrong", wall_bends={"3": [{}]}))
    with pytest.raises(ValueError, match="Configure Studio"):
        run(service.export(key, "missing", wall_bends={"1": [{}]}))
    assert not list((tmp_path / "out").iterdir())


def test_slicer_failure_holds_entire_batch(service, tmp_path, monkeypatch):
    def failed(batch, folder, records, parts, wall_bends, *, before_slice, blender):
        assert blender
        before_slice()
        assert len(list(batch.glob("*.stl"))) == 2
        (batch / "partial.3mf").write_bytes(b"bad")
        raise ValueError("Slice failed")

    monkeypatch.setattr("model_to_print_mcp.studio.make_project", failed)
    with pytest.raises(ValueError, match="Slice failed"):
        run(service.export(job(service), "failed"))
    assert not list((tmp_path / "out").iterdir())


@pytest.mark.parametrize("action", ["edit", "cancel"])
def test_queued_export_is_never_launched_after_change_or_cancel(
    service, tmp_path, monkeypatch, two_plate_studio, action
):
    from model_to_print_mcp.slice_queue import slot

    queue = tmp_path / "queue"
    monkeypatch.setattr("model_to_print_mcp.studio.slot", partial(slot, root=queue))
    monkeypatch.setattr("model_to_print_mcp.studio.run", lambda *_: pytest.fail("Studio launched"))
    key = job(service)

    async def exercise():
        async with asyncio.timeout(5):
            with slot(root=queue):
                task = asyncio.create_task(service.export(key, "queued"))
                while len(list(queue.glob("*.ticket"))) < 2:
                    if task.done():
                        await task
                        pytest.fail("Job did not queue")
                    await asyncio.sleep(0.01)
                if action == "cancel":
                    task.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await task
                else:
                    service.lab.parts["1"]["fingerprint"] = "new revision"
            if action == "edit":
                with pytest.raises(ValueError, match="changed before slicing"):
                    await task

    run(exercise())
    assert not list(queue.glob("*.ticket"))
    assert not list((tmp_path / "out").iterdir())


@pytest.fixture
def two_plate_studio(tmp_path, monkeypatch):
    binary = tmp_path / "studio.exe"
    binary.touch()
    for kind, name in (("process", "Test process"), ("filament", "PLA"), ("machine", "Test")):
        data = {"name": name, "type": kind}
        if kind == "process":
            data["layer_height"] = "0.2"
        (tmp_path / f"{kind}.json").write_text(json.dumps(data))
    monkeypatch.setenv("MODEL_TO_PRINT_STUDIO", str(binary))
    monkeypatch.setenv("MODEL_TO_PRINT_PROFILES", str(tmp_path))

    def orient(*args, **kwargs):
        return {
            "dimensions_mm": [16, 12, 0.8],
            "triangles": 12,
            "orientation": {"roots_checked": True, "build_axis": "Z"},
        }

    monkeypatch.setattr("model_to_print_mcp.validation.orientation.orient", orient)


@pytest.mark.parametrize(
    "fault", ["uncertain", "interrupted", "missing_retry", "recovered", "first", "missing_id"]
)
def test_plate_preflight_and_retry_release(service, tmp_path, monkeypatch, two_plate_studio, fault):
    """Run the real exporter, with only geometry staging and the Studio executable simulated."""
    attempts = []

    def simulate(studio, work, output, args, deadline):
        p = project(output, 2, studio=True)
        target = output / args[args.index("--export-3mf") + 1]
        if output.name == "draft":
            (output / "slice.3mf").rename(target)
            return
        attempts.append(output.name)
        assert target == output / "slice.3mf"
        if output.name == "rear" and fault == "missing_retry":
            target.unlink()
            return
        if output.name == "reopen" or fault == "interrupted":
            (output / "plate_1.gcode").write_text(gcode("G1 E-1"))
        boxes = {"plate_2": [6, 20, 26, 32]} if fault == "uncertain" else None
        if fault == "first":
            boxes = {"plate_1": [6, 16, 32, 36]}
            (output / "plate_2.gcode").unlink()
        if fault == "missing_id":
            result = output / "result.json"
            data = json.loads(result.read_bytes())
            del data["sliced_plates"][1]["objects"][0]["name"]
            result.write_text(json.dumps(data))
        companion(p, boxes=boxes, studio=True)

    monkeypatch.setattr("model_to_print_mcp.studio.run", simulate)
    key = job(service)
    if fault == "recovered":
        result = run(service.export(key, "pair"))
        assert result["studio_project"]["seam_adjusted"]
        assert (tmp_path / "out/pair/pair.3mf").exists()
        assert not (tmp_path / "out/pair/slice.3mf").exists()
    else:
        error = InterruptedWall if fault == "interrupted" else UnverifiedPlacement
        msg = (
            "Plate 2, part-2.stl"
            if fault in ("uncertain", "missing_id", "first")
            else "Plate 1, part-1.stl"
        )
        with pytest.raises(error, match=msg):
            run(service.export(key, "pair"))
        assert not list((tmp_path / "out").iterdir())
    assert attempts == (
        ["reopen", "rear"] if fault in ("interrupted", "missing_retry", "recovered") else ["reopen"]
    )


@pytest.mark.parametrize("changed", ["1", "3"])
def test_edit_during_slice_holds_batch(service, tmp_path, monkeypatch, two_plate_studio, changed):
    key = job(service)
    service.lab.fail_motion = False
    assert sample(service, key)["passed"]

    def simulate(studio, work, output, args, deadline):
        project(output, 2, studio=True)
        if output.name == "draft":
            (output / "slice.3mf").rename(output / "draft.3mf")
        else:
            service.lab.parts[changed]["fingerprint"] = "edited"

    monkeypatch.setattr("model_to_print_mcp.studio.run", simulate)
    with pytest.raises(ValueError, match="changed while slicing"):
        run(service.export(key, "stale"))
    assert not list((tmp_path / "out").iterdir())


@pytest.mark.parametrize(
    "change,expected",
    [
        ("stage", []),
        ("draft", ["draft"]),
        ("reopen", ["draft", "reopen"]),
        ("file", []),
        ("invalid", []),
        ("none", ["draft", "reopen", "rear"]),
    ],
)
def test_live_binding_before_every_slice(
    service, tmp_path, monkeypatch, two_plate_studio, change, expected
):
    """The worker must stop before starting the next Studio process."""
    launched = []
    original = service.lab.call

    async def live(action, **kwargs):
        assert kwargs["target"] == "test"
        data = await original(action, **kwargs)
        if action == "stage" and change == "stage":
            service.lab.parts["3"]["fingerprint"] = "moved stop"
        if action == "check" and "stage" in service.lab.calls:
            assert set(kwargs["ids"]) == {"1", "2", "3"}
            if change == "file":
                raise ValueError("Scene, instance or units changed.")
            if change == "invalid":
                data["parts"]["1"]["passed"] = False
        return data

    def simulate(studio, work, output, args, deadline):
        launched.append(output.name)
        if change == output.name:
            service.lab.parts["3"]["fingerprint"] = "moved stop"
        p = project(output, 2, studio=True)
        if output.name == "draft":
            (output / "slice.3mf").rename(output / "draft.3mf")
            return
        if output.name == "reopen":
            (output / "plate_1.gcode").write_text(gcode("G1 E-1"))
        companion(p, studio=True)

    monkeypatch.setattr(service.lab, "call", live)
    monkeypatch.setattr("model_to_print_mcp.studio.run", simulate)
    service.lab.fail_motion = False
    key = run(service.check("test", ["1", "2"], review_required=True))["job_id"]
    review = sample(service, key)["review"]

    async def export():
        async with asyncio.timeout(10), service.serial():
            return await service.export(key, "pair", approved_revision=review["revision"])

    if change == "none":
        result = run(export())
        assert result["review"] == review
        assert result["approved_revision"] == review["revision"]
        assert result["studio_project"]["seam_adjusted"]
    else:
        with pytest.raises(ValueError, match="review"):
            run(export())
        assert key not in service.jobs
        assert not list((tmp_path / "out").iterdir())
    assert launched == expected


@pytest.mark.parametrize(
    "stage,fault",
    [
        ("draft", -18),
        ("reopen", -100),
        ("rear", -18),
        ("draft", "exit"),
        ("reopen", "rejected_exit"),
        ("draft", "stale_exit"),
        ("draft", "timeout"),
        ("draft", "missing"),
        ("draft", "incomplete"),
        ("draft", "no_dimensions"),
        ("reopen", "no_dimensions"),
        ("draft", "no_x"),
        ("reopen", "nan_y"),
        ("reopen", "missing_triangles"),
        ("draft", "extra_gcode"),
        ("reopen", "malformed"),
        ("draft", "stale_report"),
        ("reopen", "stale_archive"),
        ("rear", "stale_gcode"),
        ("reopen", "corrupt_archive"),
        ("draft", "bad_id"),
        ("draft", "bad_process"),
        ("draft", "bad_filament"),
        ("draft", "bad_height"),
        ("reopen", "private_error"),
        ("draft", "storage_error"),
    ],
)
def test_studio_attempt_failure(service, tmp_path, monkeypatch, two_plate_studio, stage, fault):
    from zipfile import ZipFile

    attempts = []
    private = str(tmp_path / "private-sentinel")

    def launch(args, *, cwd, stdout, stderr, **kwargs):
        attempts.append(cwd.name)
        stdout.write(b"original output")
        stderr.write(private.encode())
        p = project(cwd, 2, studio=True)
        archive = cwd / args[args.index("--export-3mf") + 1]
        if stage == "rear" and cwd.name == "reopen":
            (cwd / "plate_1.gcode").write_text(gcode("G1 E-1"))
            companion(p, studio=True)
        if cwd.name == "draft":
            (cwd / "slice.3mf").rename(archive)
        status = 0
        if cwd.name == stage:
            report = cwd / "result.json"
            data = json.loads(report.read_bytes())
            if fault in ("no_dimensions", "no_x", "nan_y", "missing_triangles"):

                def unexpected(*args):
                    pytest.fail("Incomplete report reached path or dimension checks")

                monkeypatch.setattr("model_to_print_mcp.studio.check_member", unexpected)
                monkeypatch.setattr("model_to_print_mcp.studio.validate_slice", unexpected)
                monkeypatch.setattr(
                    "model_to_print_mcp.validation.placement.check_member", unexpected
                )
                monkeypatch.setattr("model_to_print_mcp.validation.placement.instances", unexpected)
                obj = data["sliced_plates"][-1]["objects"][0]
                if fault == "no_dimensions":
                    del obj["bbox"]
                elif fault == "no_x":
                    del obj["bbox"]["x"]
                elif fault == "nan_y":
                    obj["bbox"]["y"] = float("nan")
                else:
                    del obj["triangle_count"]
                report.write_text(json.dumps(data))
            elif isinstance(fault, int) or fault in (
                "rejected_exit",
                "storage_error",
                "stale_exit",
            ):
                code = fault if isinstance(fault, int) else -100
                report.write_text(
                    json.dumps(
                        {
                            "return_code": code,
                            "error_string": private,
                            "layer_height": 0,
                        }
                    )
                )
                if fault in ("rejected_exit", "stale_exit"):
                    status = 7
                if fault == "stale_exit":
                    os.utime(report, (100000, 100000))
                if fault == "storage_error":
                    (service.state / "studio-failures").touch()
            elif fault == "exit":
                status = 7
            elif fault == "timeout":
                raise subprocess.TimeoutExpired(private, 1)
            elif fault == "missing":
                report.unlink()
            elif fault == "incomplete":
                data["sliced_plates"].pop()
                report.write_text(json.dumps(data))
            elif fault == "extra_gcode":
                with ZipFile(archive, "a") as z:
                    z.writestr("Metadata/plate_3.gcode", b"extra")
            elif fault == "malformed":
                report.write_text("[")
            elif fault in ("stale_archive", "corrupt_archive"):
                shutil.copyfile(archive, cwd / "alternate.3mf")
                if fault == "stale_archive":
                    os.utime(archive, (100000, 100000))
                else:
                    archive.write_bytes(b"corrupt")
            elif fault in ("stale_gcode", "stale_report"):
                target = report if fault == "stale_report" else cwd / "plate_2.gcode"
                os.utime(target, (100000, 100000))
            elif fault in ("bad_id", "bad_process", "bad_filament", "bad_height"):
                with ZipFile(archive) as z:
                    files = {name: z.read(name) for name in z.namelist()}
                key = "Metadata/project_settings.config"
                settings = json.loads(files[key])
                if fault == "bad_id":
                    settings["printer_settings_id"] = private
                elif fault == "bad_process":
                    settings["print_settings_id"] = private
                elif fault == "bad_filament":
                    settings["filament_settings_id"] = [private]
                else:
                    settings["layer_height"] = "0"
                files[key] = json.dumps(settings)
                with ZipFile(archive, "w") as z:
                    for name, value in files.items():
                        z.writestr(name, value)
            elif fault == "private_error":
                raise PermissionError(private)
        return subprocess.CompletedProcess(args, status)

    monkeypatch.setattr("model_to_print_mcp.studio_run.subprocess.run", launch)
    with pytest.raises(ValueError) as failed:
        run(service.export(job(service), "attempt"))
    error = str(failed.value)
    assert stage in error and "sentinel" not in error and str(tmp_path) not in error
    assert "sliced_plates" not in error and "Test process" not in error
    assert attempts == ["draft", "reopen", "rear"][: ["draft", "reopen", "rear"].index(stage) + 1]
    assert not list((tmp_path / "out").iterdir())
    if fault == "storage_error":
        assert "-100" in error and "save" in error
        return
    (failure,) = (service.state / "studio-failures").iterdir()
    assert (failure / "stderr.log").read_bytes() == private.encode()
    assert (failure / "stdout.log").read_bytes() == b"original output"
    assert not any(f.suffix in (".gcode", ".stl", ".3mf") for f in failure.iterdir())
    assert json.loads((failure / "process.json").read_bytes())["wall_generator"] == "arachne"
    assert (failure / "machine.json").read_bytes() == (tmp_path / "machine.json").read_bytes()
    assert (failure / "filament.json").read_bytes() == (tmp_path / "filament.json").read_bytes()
    if stage == "rear":
        assert json.loads((failure / "project.json").read_bytes())["seam_position"] == "back"
    if isinstance(fault, int) or fault == "rejected_exit":
        data = json.loads((failure / "result.json").read_bytes())
        assert data["error_string"] == private and str(data["return_code"]) in error
    if fault in ("exit", "rejected_exit"):
        assert "7" in error and "7" in (failure / "status.txt").read_text()
    if fault == "stale_exit":
        assert "7" in error and "-100" not in error
        assert "-100" not in (failure / "status.txt").read_text()
        assert json.loads((failure / "result.json").read_bytes())["return_code"] == -100


def test_rear_preparation_refuses_privately(service, tmp_path, monkeypatch, two_plate_studio):
    attempts = []

    def simulate(studio, work, output, args, deadline):
        attempts.append(output.name)
        p = project(output, 2, studio=True)
        if output.name == "draft":
            (output / "slice.3mf").rename(output / "draft.3mf")
        else:
            (output / "plate_1.gcode").write_text(gcode("G1 E-1"))
            companion(p, studio=True)
            (work / "rear.3mf").touch()

    monkeypatch.setattr("model_to_print_mcp.studio.run", simulate)
    with pytest.raises(ValueError, match="rear") as failed:
        run(service.export(job(service), "pair"))
    assert str(tmp_path) not in str(failed.value)
    assert attempts == ["draft", "reopen"]
    assert not list((tmp_path / "out").iterdir())
    (failure,) = (service.state / "studio-failures").iterdir()
    assert "rear" in (failure / "status.txt").read_text()
    assert (failure / "process.json").is_file()
    assert not (failure / "result.json").exists()


@pytest.mark.parametrize("kind", ["machine", "process", "filament"])
@pytest.mark.parametrize(
    "fault", ["missing", "malformed", "type", "name", "inherits", "include", "list"]
)
def test_invalid_profiles_never_launch(
    service, tmp_path, monkeypatch, two_plate_studio, kind, fault
):
    path = tmp_path / f"{kind}.json"
    if fault == "missing":
        path.unlink()
    elif fault in ("malformed", "list"):
        path.write_text("[" if fault == "malformed" else "[]")
    else:
        data = json.loads(path.read_bytes())
        data[fault] = " " if fault == "name" else "private-sentinel"
        path.write_text(json.dumps(data))
    monkeypatch.setattr("model_to_print_mcp.studio.run", lambda *a: pytest.fail("launched"))
    with pytest.raises(ValueError, match=kind) as err:
        run(service.export(job(service), "pair"))
    assert "sentinel" not in str(err.value) and str(tmp_path) not in str(err.value)
    assert not list((tmp_path / "out").iterdir())


@pytest.mark.parametrize(
    "invalid",
    [
        {"compatible_printers": ["other"]},
        {"layer_height": "nan"},
        {"layer_height": True},
        {"layer_height": "0"},
        {"wall_loops": "private-sentinel"},
    ],
)
def test_invalid_process_never_launches(service, tmp_path, monkeypatch, two_plate_studio, invalid):
    path = tmp_path / "process.json"
    path.write_text(json.dumps(json.loads(path.read_bytes()) | invalid))
    monkeypatch.setattr("model_to_print_mcp.studio.run", lambda *a: pytest.fail("launched"))
    with pytest.raises(ValueError, match="process") as err:
        run(service.export(job(service), "pair"))
    assert "sentinel" not in str(err.value)


def test_reviewed_handoff_tracks_final_attempt(service, tmp_path, monkeypatch, two_plate_studio):
    monkeypatch.setenv("MODEL_TO_PRINT_TRACE", "1")
    process = tmp_path / "process.json"
    process.write_text(json.dumps(json.loads(process.read_bytes()) | {"wall_loops": "4"}))

    def simulate(studio, work, output, args, deadline):
        p = project(output, 2, studio=True)
        if output.name == "reopen":
            (output / "plate_1.gcode").write_text(gcode("G1 E-1"))

        def settings(files):
            if output.name == "draft":
                config = json.loads(files[SETTINGS])
                files[SETTINGS] = json.dumps(config | {"wall_loops": "4"}).encode()
            else:
                with ZipFile(args[-1]) as source:
                    files[SETTINGS] = source.read(SETTINGS)

        companion(p, studio=True, alter=settings)
        if output.name == "draft":
            (output / "slice.3mf").rename(output / "draft.3mf")

    monkeypatch.setattr("model_to_print_mcp.studio.run", simulate)
    service.lab.fail_motion = False
    service.lab.parts["1"]["name"] = "Rail [A](bad) | <img>"
    checked = run(service.check("test", ["2", "1"], review_required=True))
    key = checked["job_id"]
    review = sample(service, key)["review"]
    revision = review["revision"]
    result = run(service.export(key, "pair", approved_revision=revision))
    info = result["studio_project"]
    root = tmp_path / "out/pair"
    index = json.loads((root / "scene-index.json").read_bytes())
    readme = (root / "README.md").read_text(encoding="utf8")
    walls = json.loads((root / "wall-evidence.json").read_bytes())
    assert index["revision"] == index["approved_revision"] == walls["revision"] == revision
    assert index["review_state"] == "approved" and index["review_required"]
    assert index["target_id"] == review["target_id"] and index["scene"] == review["scene"]
    assert index["job_id"] == walls["job_id"] == key
    assert revision in readme and "approved" in readme and "Example" in readme
    assert checked["review"]["revision"] not in readme
    assert "<img>" not in readme and "](bad)" not in readme
    assert index["seam_adjusted"] and info["seam_adjusted"]
    assert index["settings"]["wall_loops"] == "4" and index["settings"]["seam_position"] == "back"
    assert "wall_loops" in readme and "back" in readme and "Test process" in readme
    assert {p["id"]: p["plate"] for p in index["parts"]} == {"1": 1, "2": 2}
    for part in index["parts"]:
        assert part["name"] == service.lab.parts[part["id"]]["name"]
        assert part["file"] == f"part-{part['id']}.stl"
        assert f"({part['file']})" in readme and f"Plate {part['plate']}" in readme
    assert walls["wall_bends"] == info["wall_bends"]
    assert info["path"] == "pair/pair.3mf" and info["slice_path"] == "pair/pair.gcode.3mf"
    assert info["readme_path"] == "pair/README.md"
    assert info["scene_index_path"] == "pair/scene-index.json"
    assert info["wall_evidence_path"] == "pair/wall-evidence.json"
    for field in ("editable_project", "sliced_copy", "wall_evidence"):
        name = index[field]
        assert f"({name})" in readme
        assert index["sha256"][name] == hashlib.sha256((root / name).read_bytes()).hexdigest()
        if field != "wall_evidence":
            assert walls["sha256"][name] == index["sha256"][name]
    with ZipFile(root / index["editable_project"]) as editable:
        assert not any(n.endswith(".gcode") for n in editable.namelist())
        actual = json.loads(editable.read(SETTINGS))
        assert all(actual[k] == v for k, v in index["settings"].items())
    sliced = root / index["sliced_copy"]
    with ZipFile(sliced) as archive:
        assert archive.read("Metadata/plate_2.gcode")
    traces = service.state / "attempts"
    assert sliced.read_bytes() == next(traces.glob("*-rear/slice.3mf")).read_bytes()
    assert sliced.read_bytes() != next(traces.glob("*-reopen/slice.3mf")).read_bytes()


@pytest.mark.parametrize(
    "fault",
    [
        "slice",
        "verification",
        "write",
        "missing",
        "swap",
        "record",
        "rename",
        "project_edit",
        "slice_edit",
        "live_edit",
        "stl_edit",
        "last_check",
        "no_archive",
    ],
)
def test_failed_handoff_preserves_prior_batch(
    service, tmp_path, monkeypatch, two_plate_studio, fault
):
    from model_to_print_mcp import studio

    def simulate(studio, work, output, args, deadline):
        p = project(output, 2, studio=True)
        if output.name == "draft":
            (output / "slice.3mf").rename(output / "draft.3mf")
        elif fail and fault == "slice":
            (output / "result.json").write_text('{"return_code": -18}')
            (output / "slice.3mf").unlink()
        elif fail and fault == "no_archive":
            (output / "slice.3mf").unlink()
        elif fail and fault == "verification":
            (output / "plate_1.gcode").write_text(gcode("G1 E-1"))
            companion(p, studio=True)

    monkeypatch.setattr("model_to_print_mcp.studio.run", simulate)
    out = tmp_path / "out"

    def snapshot():
        return {p.relative_to(out): p.read_bytes() if p.is_file() else None for p in out.rglob("*")}

    fail = False
    run(service.export(job(service), "good"))
    prior = snapshot()
    direct = json.loads((out / "good/scene-index.json").read_bytes())
    assert direct["approved_revision"] is None and direct["review_state"] == "direct"
    key = job(service)
    fail = True
    write, rename = Path.write_bytes, Path.rename
    prepare, verify = studio.prepare_copy, studio.verify_walls
    recheck = service.recheck

    async def check_then_change(job_id, checks, when):
        await recheck(job_id, checks, when)
        if when == "while slicing" and fault == "last_check":
            next(out.glob(".staging-*/batch/next.gcode.3mf")).write_bytes(b"changed")

    def prepare_then_change(*args):
        result = prepare(*args)
        if fault == "project_edit":
            path = result[0]
            with ZipFile(path) as z:
                files = {name: z.read(name) for name in z.namelist()}
            files[SETTINGS] = json.dumps(json.loads(files[SETTINGS]) | {"wall_loops": "8"})
            with ZipFile(path, "w") as z:
                for name, content in files.items():
                    z.writestr(name, content)
        return result

    def verify_then_change(*args, **kwargs):
        reports = verify(*args, **kwargs)
        if fault == "slice_edit":
            kwargs["archive_path"].write_bytes(b"changed")
        return reports

    def interrupt(path, data):
        if path.name == "README.md":
            assert (path.parent / "scene-index.json").exists()
            if fault == "write":
                raise OSError("private-sentinel")
            if fault == "missing":
                (path.parent / "next.3mf").unlink()
            if fault == "swap":
                shutil.copyfile(path.parent / "next.3mf", path.parent / "next.gcode.3mf")
            if fault == "record":
                write(path.parent / "scene-index.json", b"{}")
            if fault == "live_edit":
                service.lab.parts["1"]["fingerprint"] = "moved"
            if fault == "stl_edit":
                write(path.parent / "part-1.stl", b"changed")
        return write(path, data)

    def release(path, target):
        if path.name == "batch" and fault == "rename":
            raise OSError("private-sentinel")
        return rename(path, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_bytes", interrupt)
        patch.setattr(Path, "rename", release)
        patch.setattr(studio, "prepare_copy", prepare_then_change)
        patch.setattr(studio, "verify_walls", verify_then_change)
        patch.setattr(service, "recheck", check_then_change)
        error = {
            "verification": InterruptedWall,
            "slice": studio.SliceError,
            "no_archive": UnverifiedPlacement,
        }.get(fault, ValueError)
        with pytest.raises(error, match="-18" if fault == "slice" else None) as exc:
            run(service.export(key, "next"))
        assert "private-sentinel" not in str(exc.value)
    assert snapshot() == prior
    fail = False
    if fault == "live_edit":
        assert key not in service.jobs
        key = job(service)
    result = run(service.export(key, "next"))
    latest = json.loads((out / "next/scene-index.json").read_bytes())
    assert latest["revision"] == result["review"]["revision"] != direct["revision"]
    assert prior.items() <= snapshot().items()


def test_fresh_slice_after_rejection(service, tmp_path, monkeypatch, two_plate_studio):
    def simulate(studio, work, output, args, deadline):
        project(output, 2, studio=True)
        if output.name == "draft":
            (output / "slice.3mf").rename(output / "draft.3mf")
        elif reject:
            (output / "result.json").write_text('{"return_code": -18}')

    monkeypatch.setattr("model_to_print_mcp.studio.run", simulate)
    key = job(service)
    reject = False
    assert run(service.export(key, "first"))["studio_project"]["status"] == "sliced"
    first = tmp_path / "out/first/first.3mf"
    prior = first.read_bytes()
    reject = True
    with pytest.raises(ValueError, match="-18"):
        run(service.export(key, "second"))
    assert list((tmp_path / "out").iterdir()) == [first.parent]
    reject = False
    assert run(service.export(key, "second"))["studio_project"]["status"] == "sliced"
    assert first.read_bytes() == prior


def test_reused_records_clear_evidence_on_early_and_late_failure(
    service, tmp_path, monkeypatch, two_plate_studio
):
    from model_to_print_mcp import studio

    def simulate(studio, work, output, args, deadline):
        project(output, 2, studio=True)
        if output.name == "draft":
            (output / "slice.3mf").rename(output / "draft.3mf")
            if fault == "early":
                (output / "result.json").write_text('{"return_code": -100}')

    verify = studio.verify_walls

    def reports(*args, **kwargs):
        result = verify(*args, **kwargs)
        if fault == "late":
            result[-1]["status"] = "no_bends_detected"
        return result

    monkeypatch.setattr(studio, "run", simulate)
    monkeypatch.setattr(studio, "verify_walls", reports)
    records = [
        {
            "id": i,
            "path": f"part-{i}.stl",
            "triangles": 12,
            "dimensions_mm": [16, 12, 0.8],
            "orientation": {"roots_checked": True},
        }
        for i in ("1", "2")
    ]
    for index, fault in enumerate([None, "early", None, "late", None]):
        batch = tmp_path / str(index) / "batch"
        batch.mkdir(parents=True)
        args = (batch, "pair", records, service.lab.parts)
        if fault:
            with pytest.raises(ValueError, match="-100" if fault == "early" else "roots"):
                studio.make_project(*args)
            assert not (batch / "pair.3mf").exists()
        else:
            assert studio.make_project(*args)["status"] == "sliced"
        for item in records:
            pose = item["orientation"]
            assert pose["toolpaths_verified"] is (fault is None)
            assert ("wall_continuity" in pose) is (fault is None)


def test_interrupted_write_no_retry(service):
    service.lab.hang = True
    key = job(service)
    with pytest.raises(RuntimeError, match="unknown"):
        run(service.export(key, "uncertain"))
    with pytest.raises(ValueError):
        run(service.export(key, "uncertain"))
    assert service.lab.calls.count("stage") == 1
    assert service.scene is None


def test_previous_pass_cannot_survive_failed_recheck(service):
    key = job(service)
    service.lab.fail_motion = False
    assert sample(service, key)["passed"]
    service.lab.fail_motion = True
    assert not sample(service, key)["passed"]
    with pytest.raises(ValueError):
        run(service.export(key, "recheck"))


def test_tampered_binary(tmp_path):
    path = tmp_path / "fixture.stl"
    path.write_bytes(TRIANGLE)
    with pytest.raises(ValueError):
        verify(
            path,
            {"triangles": 1, "bounds_mm": [[0, 0, 0], [20, 3, 0]], "dimensions_mm": [20, 3, 0]},
        )


def test_lost_response_keeps_motion_obligation(service, monkeypatch):
    key = job(service)
    original = service.lab.call

    async def disconnect(action, **kw):
        if action == "check":
            raise ConnectionError()
        return await original(action, **kw)

    with monkeypatch.context() as patch:
        patch.setattr(service.lab, "call", disconnect)
        with pytest.raises(RuntimeError):
            sample(service, key)
    run(service.inspect())
    with pytest.raises(ValueError, match="motion check"):
        run(service.export(job(service), "restarted"))


def test_inconclusive_and_incomplete_samples(service, monkeypatch):
    key = job(service)
    service.lab.fail_motion = False
    original = service.lab.call
    for case in ("unknown", "missing"):

        async def malformed(action, case=case, **kw):
            result = await original(action, **kw)
            if action == "motion":
                if case == "missing":
                    result["samples"].pop()
                else:
                    result["samples"][1]["overlap_mm3"]["2"] = None
            return result

        monkeypatch.setattr(service.lab, "call", malformed)
        with pytest.raises(ValueError):
            sample(service, key)
        with pytest.raises(ValueError):
            run(service.export(key, "false_pass"))


def test_bad_scene_key_is_never_a_filename(service, monkeypatch):
    original = service.lab.call

    async def invalid(action, **kw):
        result = await original(action, **kw)
        result["scene_key"] = "../other"
        return result

    monkeypatch.setattr(service.lab, "call", invalid)
    with pytest.raises(ValueError):
        run(service.inspect())


def test_budget_is_bounded(service):
    key = job(service)
    with pytest.raises(ValueError, match="512"):
        sample(service, key, distance=513)
    assert "motion" not in service.lab.calls
    with pytest.raises(ValueError):
        run(service.export(key, "budget"))
