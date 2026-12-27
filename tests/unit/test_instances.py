"""Target resolution, independent leases and stale writes, without a running Blender."""

import asyncio
import json
import os
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from model_to_print_mcp import instances
from model_to_print_mcp.blender import lease
from model_to_print_mcp.lab import LazyLab
from model_to_print_mcp.quiet import command
from model_to_print_mcp.validation.session import Session


def identity(path, pid=12, scene="Bench"):
    return {
        "pid": pid,
        "file": str(path),
        "scene": scene,
        "blender": "5.3.1",
        "target_id": "a" * 32,
        "scene_key": "b" * 32,
        "scale": 0.001,
        "background": True,
        "host": None,
        "load": "first",
        "stamp": lease.stamp(path),
    }


@pytest.fixture
def folder(tmp_path, monkeypatch):
    folder = tmp_path / "trusted"
    folder.mkdir()
    for name in ("A.blend", "B.blend"):
        (folder / name).write_bytes(b"fixture")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("MODEL_TO_PRINT_PROJECTS", str(folder))
    monkeypatch.setenv("MODEL_TO_PRINT_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("MODEL_TO_PRINT_OUTPUT", str(tmp_path / "out"))
    monkeypatch.delenv("BLENDER_MCP_PORT", raising=False)
    monkeypatch.setattr(instances, "alive", lambda pid: True)
    return folder


def test_selection_preserves_unsaved_edits_and_disambiguates(folder):
    a, b = sorted(instances.projects())
    first = identity(a)
    second = identity(a, 13, "Print")
    assert instances.select([first], [a, b]) is first
    assert instances.select([first], [a, b], project=b.name) == b
    assert instances.select([first, second], [a], pid=13) is second
    assert instances.select([first, second], [a], project=a.name, scene="Bench") is first
    assert instances.select([], [a]) == a
    with pytest.raises(ValueError, match="Ambiguous.*A.blend.*B.blend"):
        instances.select([], [a, b])
    with pytest.raises(ValueError, match="Ambiguous.*5.3.1.*12.*13.*Print"):
        instances.select([first, second], [a])
    with pytest.raises(ValueError, match="Ambiguous.*different live file"):
        instances.select([first], [folder.parent / a.name], project=a.name)
    for request in [{"pid": 15}, {"scene": "Other"}]:
        with pytest.raises(ValueError):
            instances.select([first], [a], project=a.name, **request)
    for name in ["../A.blend", str(a), ".", "", "missing.blend"]:
        with pytest.raises(ValueError):
            instances.select([], [a, b], project=name)
    os.link(a, folder / "alias.blend")
    with pytest.raises(ValueError, match="links"):
        instances.projects()


def test_session_reserves_process_and_file_even_through_alias(folder):
    a, b = sorted(instances.projects())
    alias = folder.parent / "alias.blend"
    os.link(a, alias)
    with lease.reserve(identity(a)):
        for other in [identity(b), identity(a, 13, "Other"), identity(alias, 13)]:
            with pytest.raises(lease.Busy), lease.reserve(other):
                pytest.fail("Overlapping reservations")
        # Neither half of a failed acquisition can leak.
        with lease.reserve(identity(b, 13)):
            pass
    with lease.reserve(identity(alias, 13)):
        pass
    with lease.reserve(identity("")), pytest.raises(lease.Busy), lease.reserve(identity(b)):
        pytest.fail("An unsaved scene already owns this instance")


def test_inflight_write_outlives_client_and_delayed_write_cannot_follow(folder):
    a, b = sorted(instances.projects())
    first = identity(a)
    owner = lease.reserve(first)
    old = owner.__enter__()
    with lease.operation(old):
        owner.__exit__(None, None, None)
        with pytest.raises(lease.Busy), lease.reserve(identity(a, 13)):
            pytest.fail("Another instance could interrupt an existing write")
        with lease.reserve(identity(b, 13)):
            pass
    with lease.reserve(first) as new:
        with lease.operation(new):
            pass
        with pytest.raises(OSError), lease.operation(old):
            pytest.fail("Old client can still write")


def test_crashed_process_releases_both_locks_without_renewal(folder):
    info = identity(folder / "A.blend")
    root = folder.parent
    code = """
import json, os, sys
from pathlib import Path
from model_to_print_mcp.blender.lease import reserve
with reserve(json.loads(sys.argv[1]), Path(sys.argv[2])) as claim:
    print(json.dumps(claim), flush=True)
    os._exit(0)
"""
    args = [sys.executable, "-I", "-c", code, json.dumps(info), str(root)]
    result = subprocess.run(
        command(args, root / "launch.jsonl"),
        capture_output=True,
        stdin=subprocess.DEVNULL,
        check=True,
        timeout=15,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    old = json.loads(result.stdout)
    assert Path(old["ticket"]).is_file()
    with lease.reserve(info, root), pytest.raises(ConnectionError), lease.operation(old):
        pytest.fail("Abandoned ticket accepted")


def test_blender_fences_reload_disk_replacement_and_late_execution(folder, monkeypatch):
    path = folder / "A.blend"
    app = SimpleNamespace(driver_namespace={})
    monkeypatch.setitem(sys.modules, "bpy", SimpleNamespace(app=app))

    def read():
        return identity(path)

    def write(_):
        pytest.fail("Stale write reached Blender")

    before = lease.probe(read)
    with lease.reserve(before) as old:
        assert lease.guarded(read, write, None, old)["ok"]
        # Same PID, path, file, scene and target ID after a reload.
        app.driver_namespace.clear()
        assert lease.guarded(read, write, "create", old)["stale"]
    with lease.reserve(lease.probe(read)) as claim:
        assert lease.guarded(read, write, "stage", old)["stale"]
        replacement = folder / "B.blend"
        replacement.replace(path)
        assert lease.guarded(read, write, "stage", claim)["stale"]


class Bridge:
    def __init__(self, info):
        self.info = info
        self.calls = []

    async def close(self):
        pass

    async def call(self, action, claim=None, **kwargs):
        self.calls.append(action)
        if action == "probe":
            return self.info.copy()
        with lease.operation(claim):
            if self.info != claim["identity"]:
                raise ConnectionError("stale")
            if action == "inspect":
                return dict(self.info, objects=[], count=0)
            if action == "check":
                part = {
                    "id": "1",
                    "fingerprint": "same",
                    "passed": True,
                    "bounds_mm": [[], []],
                    "dimensions_mm": [1, 1, 1],
                    "triangles": 12,
                    "slide": "",
                    "role": "",
                    "name": "Item",
                }
                return {"passed": True, "parts": {"1": part}}
            if action == "stage":
                (Path(kwargs["directory"]) / "part-1.stl").touch()
                self.info["load"] = "changed"
                return {"files": [{"id": "1"}]}
            if action == "validate":
                return {}
            pytest.fail(f"Unexpected operation {action}")


def test_mixed_discovery_prefers_configured_live_model_and_never_falls_back(folder, monkeypatch):
    a, b = sorted(instances.projects())
    monkeypatch.setenv("BLENDER_MCP_PORT", "45555")
    configured = Bridge(identity(a))
    other = Bridge(dict(identity(b, 13), host="private"))
    started = []

    @asynccontextmanager
    async def launch(path):
        started.append(path)
        yield {"pid": 13, "port": 45556, "host": "private"}

    monkeypatch.setattr(instances, "dedicated", launch)
    ports = {45555: configured, 45556: other}

    async def run():
        owner, peer = [instances.Router(ports.__getitem__) for _ in range(2)]
        try:
            assert (await owner.call("inspect", project=a.name))["pid"] == 12
            with pytest.raises(ValueError, match="Another session"):
                await peer.call("inspect", project=a.name)
            assert not started
            assert (await peer.call("inspect", project=b.name))["pid"] == 13
            assert started == [b]
            with pytest.raises(ValueError, match="different"):
                await peer.call("inspect", project=a.name)
            other.info["load"] = "reload"
            with pytest.raises(ConnectionError, match="stale"):
                await peer.call("inspect")
            with pytest.raises(lease.Busy), lease.reserve(identity(b, 14)):
                pytest.fail("A transport loss released the private project")
            other.info["load"] = "first"
            assert (await peer.call("inspect"))["pid"] == 13
            assert started == [b]
            b.write_bytes(b"replacement on disk")
            other.info["stamp"] = lease.stamp(b)
            with pytest.raises(ConnectionError, match="stale"):
                await peer.call("inspect")
            with pytest.raises(ConnectionError, match="fresh session"):
                await peer.call("inspect", project=b.name)
            with pytest.raises(ConnectionError, match="Inspect"):
                await peer.call("create")
            assert "create" not in other.calls and started == [b]
            assert (await owner.call("inspect"))["pid"] == 12
        finally:
            await peer.close()
            await owner.close()

        async def disconnected(*args, **kwargs):
            raise ConnectionError("unresolved")

        monkeypatch.setattr(configured, "call", disconnected)
        with pytest.raises(ConnectionError, match="unresolved"):
            await owner.call("inspect", project=a.name)
        assert started == [b]

    asyncio.run(run())


def test_new_design_requires_current_unsaved_scene_and_owns_only_its_blank(folder, monkeypatch):
    monkeypatch.setenv("BLENDER_MCP_PORT", "45555")
    original = Bridge(identity(""))
    blank = folder.parent / "New design.blend"
    blank.touch()
    design = Bridge(dict(identity(blank, 13), target_id="c" * 32, host="new"))
    ports = {45555: original, 45556: design}
    started = []

    @asynccontextmanager
    async def launch(path):
        assert path is None  # Never use either saved project in the trusted directory.
        started.append("launch")
        try:
            yield {"pid": 13, "port": 45556, "host": "new", "file": blank}
        finally:
            started.append("close")

    monkeypatch.setattr(instances, "dedicated", launch)

    async def run():
        router = instances.Router(ports.__getitem__)
        service = Session(router)
        try:
            with pytest.raises(ValueError, match="unsaved"):
                await service.inspect(new_design_from=original.info["target_id"])
            source = (await service.inspect())["target_id"]
            assert service.scene["file"] == ""
            with pytest.raises(ValueError, match="unsaved"):
                await service.inspect(new_design_from="d" * 32)
            with pytest.raises(ValueError, match="alone"):
                await service.inspect(new_design_from=source, project="A.blend")
            with pytest.raises(ValueError, match="different"):
                await service.inspect(project="A.blend")
            assert not started
            result = await service.inspect(new_design_from=source)
            assert result["file"] == str(blank) and result["pid"] == 13
            assert result["target_id"] != source and await service.inspect() == result
            with pytest.raises(ValueError, match="unsaved"):
                await service.inspect(new_design_from=result["target_id"])
            with pytest.raises(ValueError, match="correct scene"):
                await service.create(source)
            assert set(original.calls) == {"probe", "inspect", "validate"}
            with (
                lease.reserve(original.info),
                pytest.raises(lease.Busy),
                lease.reserve(design.info),
            ):
                pytest.fail("Design lease lost")
            assert started == ["launch"]
        finally:
            await router.close()
        assert started == ["launch", "close"]
        with lease.reserve(design.info):
            pass

    asyncio.run(run())


def test_new_design_cannot_redirect_on_failed_launch_or_stale_source(folder, monkeypatch):
    monkeypatch.setenv("BLENDER_MCP_PORT", "45555")
    original = Bridge(identity(""))
    launches = []

    @asynccontextmanager
    async def unavailable(path):
        launches.append(path)
        raise ValueError("Missing Blender")
        yield

    monkeypatch.setattr(instances, "dedicated", unavailable)

    async def run():
        router = instances.Router(lambda port: original)
        try:
            scene = await router.call("inspect")
            source = scene["target_id"]
            with pytest.raises(ValueError, match="Missing Blender"):
                await router.call("inspect", new_design_from=source)
            assert await router.call("inspect") == scene
            original.info["load"] = "changed"
            with pytest.raises(ConnectionError, match="stale"):
                await router.call("inspect", new_design_from=source)
            assert launches == [None] and router.claim is None
        finally:
            await router.close()

    asyncio.run(run())


def test_transport_exit_between_approval_and_inspect_retires_the_job(folder, monkeypatch):
    monkeypatch.setenv("BLENDER_MCP_PORT", "45555")
    bridge = Bridge(identity(folder / "A.blend"))

    @asynccontextmanager
    async def connect():
        yield bridge

    async def run():
        lost = asyncio.get_running_loop().create_future()

        def factory(port):
            lab = LazyLab(connect)
            if not lost.done():
                lab.stop.wait = lambda: lost
            return lab

        router = instances.Router(factory)
        service = Session(router)
        try:
            # Simulate loss of the Lab child after the server has received a
            # review, with the same Blender PID, file and scene still available.
            target = (await service.inspect())["target_id"]
            job = await service.check(target, ["1"], review_required=True)
            await service.inspect()
            assert service.job(job["job_id"])["review"]["revision"] == job["review"]["revision"]
            lost.set_exception(ConnectionError("lost Lab"))
            await router.bridge.task
            with pytest.raises(RuntimeError, match="Lab unavailable"):
                await service.inspect()
            assert not service.jobs
            await service.inspect()
            with pytest.raises(ValueError, match="No current job"):
                await service.export(
                    job["job_id"], "old", approved_revision=job["review"]["revision"]
                )
            assert "stage" not in bridge.calls
        finally:
            if not lost.done():
                lost.set_result(None)
            await router.close()

    asyncio.run(run())


def test_registry_verified_and_exit_releases_while_session_idle(folder, monkeypatch):
    a, b = sorted(instances.projects())
    state = folder.parent / "state/instances"
    state.mkdir(parents=True)
    for i in [12, 13]:
        (state / f"{i}.json").write_text(json.dumps({"pid": i, "port": i, "host": str(i)}))
    first = Bridge(dict(identity(a), host="wrong"))
    second = Bridge(dict(identity(b, 13), host="13"))
    router = instances.Router({12: first, 13: second}.__getitem__)

    async def run():
        try:
            with pytest.raises(ConnectionError, match="endpoint"):
                await router.call("inspect")
            first.info["host"] = "12"
            data = await router.call("inspect", project=a.name)
            assert data["pid"] == 12
            monkeypatch.setattr(instances, "alive", lambda pid: pid != 12)
            await asyncio.wait_for(router.watcher, 2)
            with lease.reserve(identity(a, 14)):
                pass
            with pytest.raises(ConnectionError, match="exited"):
                await router.call("create", target=data["target_id"])
            assert "create" not in first.calls
            assert (await router.call("inspect", project=b.name))["pid"] == 13
        finally:
            await router.close()

    asyncio.run(run())


def test_stale_at_stl_only_release_invalidates_job_and_withholds_output(folder, monkeypatch):
    monkeypatch.setenv("BLENDER_MCP_PORT", "45555")
    bridge = Bridge(identity(folder / "A.blend"))
    router = instances.Router(lambda port: bridge)
    service = Session(router)
    monkeypatch.setattr(
        "model_to_print_mcp.validation.orientation.orient",
        lambda *a, **k: {"orientation": {"build_axis": "Z"}},
    )
    monkeypatch.setattr(
        "model_to_print_mcp.studio.make_project", lambda *a, **k: {"status": "unconfigured"}
    )

    async def run():
        try:
            target = (await service.inspect())["target_id"]
            checked = await service.check(target, ["1"], review_required=True)
            await service.inspect()
            job = checked["job_id"]
            with pytest.raises(RuntimeError, match="stale"):
                await service.export(
                    job, "withhold", approved_revision=checked["review"]["revision"]
                )
            assert service.scene is None and not service.jobs
            assert bridge.calls[-2:] == ["stage", "validate"]
            assert not list((folder.parent / "out").iterdir())
        finally:
            await router.close()

    asyncio.run(run())
