"""File preparation regressions. Real Studio check in tests/stl_input.py."""

import asyncio
import json
import struct
import threading
from contextlib import asynccontextmanager
from zipfile import ZipFile

import anyio
import pytest
from mcp.server.fastmcp.exceptions import ToolError
from test_orientation import prism
from test_policy import StandIn

from model_to_print_mcp import handoff, server, studio
from model_to_print_mcp.slice_queue import cancelled
from model_to_print_mcp.stl_input import check_bed_face
from model_to_print_mcp.validation.bed import facets
from model_to_print_mcp.validation.mesh import measure, millimeters
from model_to_print_mcp.validation.walls import InterruptedWall

REQUEST = {
    "source": "Part A.STL",
    "units": "in",
    "expected_dimensions_mm": [76.2, 101.6, 50.8],
    "load_axes": ["X", "Y"],
    "folder": "test",
}


@pytest.fixture
def source(tmp_path, monkeypatch):
    for key in ("STUDIO", "PROFILES", "OUTPUT", "STATE"):
        for prefix in ("MODEL_TO_PRINT_", "BLENDER_PRINT_"):
            monkeypatch.delenv(prefix + key, raising=False)
    inputs = tmp_path / "input"
    inputs.mkdir()
    path = inputs / REQUEST["source"]
    prism(path, "Z")
    monkeypatch.setenv("MODEL_TO_PRINT_INPUT", str(inputs))
    monkeypatch.setenv("MODEL_TO_PRINT_OUTPUT", str(tmp_path / "out"))
    monkeypatch.setenv("MODEL_TO_PRINT_STATE", str(tmp_path / "state"))
    return path


def invoke(**changes):
    return asyncio.run(server.prepare_stl(**dict(REQUEST, **changes)))


def picture(batch, folder, records, parts, marks, *, before_slice):
    """Stand in for the Studio producer only. No bends on a triangular prism."""
    before_slice()
    assert parts["1"]["slide"] == "" and not marks
    editable = batch / f"{folder}.3mf"
    sliced = batch / f"{folder}.gcode.3mf"
    with ZipFile(editable, "x") as archive:
        archive.writestr("3D/3dmodel.model", "<model><build><item/></build></model>")
    sliced.write_bytes(b"synthetic slice")
    report = {"part": "part-1.stl", "status": "no_bends_detected", "requested_bends": 0}
    records[0]["orientation"]["wall_continuity"] = report
    return {
        "status": "sliced",
        "path": f"{folder}/{editable.name}",
        "slice_path": f"{folder}/{sliced.name}",
        "sha256": {p.name: handoff.digest(p) for p in (editable, sliced)},
        "wall_bends": [report],
    }


@pytest.mark.parametrize("encoding", ["binary", "ascii"])
def test_scale_and_pose_preserve_source(source, tmp_path, monkeypatch, encoding):
    data = source.read_bytes()
    if encoding == "ascii":
        lines = ["solid part"]
        for tri in facets(data):
            lines.extend(["facet normal 0 0 0", "outer loop"])
            lines.extend("vertex {:g} {:g} {:g}".format(*point) for point in tri)
            lines.extend(["endloop", "endfacet"])
        source.write_text("\n".join([*lines, "endsolid part"]))
    else:
        source.write_bytes(b"solid" + data[5:])
    before = source.read_bytes(), source.stat().st_mtime_ns
    monkeypatch.setattr(studio, "make_project", picture)
    monkeypatch.setattr(server, "connect", lambda: pytest.fail("Unexpected Lab connection"))
    result = invoke()
    assert (source.read_bytes(), source.stat().st_mtime_ns) == before
    assert not (tmp_path / "state").exists()
    assert result["source"]["sha256"] == handoff.digest(source)
    assert "job_id" not in result and "assembly clearance" in result["coverage"]
    (file,) = result["files"]
    assert file["volume_mm3"] == pytest.approx(12 * 25.4**3)
    assert file["dimensions_mm"] == pytest.approx(REQUEST["expected_dimensions_mm"])
    assert file["orientation"]["build_axis"] in ("Z", "-Z")
    assert file["orientation"]["load_axes"] == ["X", "Y"]
    assert file["orientation"]["wall_continuity"]["status"] == "no_bends_detected"
    assert not file["orientation"]["toolpaths_verified"]
    out = tmp_path / "out"
    assert json.loads((out / result["report_path"]).read_bytes()) == result
    assert min(v[2] for t in facets((out / file["path"]).read_bytes()) for v in t) == 0
    with pytest.raises(ValueError, match="overwrite"):
        invoke()


@pytest.mark.parametrize(
    "change",
    [
        {"units": "ft"},
        {"load_axes": []},
        {"load_axes": ["-Y"]},
        {"expected_dimensions_mm": [1, 2]},
        {"expected_dimensions_mm": [1, 2, False]},
        {"expected_dimensions_mm": ["4", "16", "12"]},
        {"wall_bends": [{"corner": [0, 1]}]},
        {"folder": "../bad"},
    ],
)
def test_schema_refuses_invalid_input(source, tmp_path, change):
    with pytest.raises(ToolError):
        asyncio.run(server.mcp.call_tool("prepare_stl", dict(REQUEST, **change)))
    assert not (tmp_path / "out").exists()


def test_required_fields():
    tools = {tool.name: tool for tool in asyncio.run(server.mcp.list_tools())}
    assert set(tools["prepare_stl"].inputSchema["required"]) == REQUEST.keys()
    dims = tools["prepare_stl"].inputSchema["properties"]["expected_dimensions_mm"]
    assert dims["minItems"] == dims["maxItems"] == 3
    assert dims["items"]["type"] == "number" and dims["items"]["exclusiveMinimum"] == 0


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"units": "mm"}, "Check STL units"),
        ({"expected_dimensions_mm": [101.6, 76.2, 50.8]}, "XYZ dimensions"),
        ({"build_axis": "-Y"}, "layer plane"),
        ({"load_axes": ["Z", "Z"]}, "distinct"),
        ({"source": "../Part A.STL"}, "relative"),
        ({"source": "linked.stl"}, "without links"),
        ({"source": "missing.stl"}, "Cannot read"),
        ({"folder": "NUL"}, "device"),
    ],
)
def test_before_studio(source, tmp_path, monkeypatch, change, reason):
    if change.get("source") == "linked.stl":
        source.with_name("linked.stl").hardlink_to(source)
    monkeypatch.setattr(studio, "make_project", lambda *a, **k: pytest.fail("Early launch"))
    with pytest.raises(ValueError, match=reason):
        invoke(**change)
    assert not list((tmp_path / "out").iterdir())


def binary(tris):
    data = bytearray(80) + struct.pack("<I", len(tris))
    for tri in tris:
        data += struct.pack("<12fH", 0, 0, 0, *(v for p in tri for v in p), 0)
    return data


@pytest.mark.parametrize(
    "fault, reason",
    [
        ("open", "boundary"),
        ("duplicate", "Non-manifold"),
        ("winding", "inconsistent"),
        ("inverted", "volume"),
        ("island", "connected"),
        ("degenerate", "Degenerate"),
        ("tiny", "Tiny"),
        ("infinite", "Non-finite"),
        ("truncated", "STL"),
    ],
)
def test_invalid_solid(source, tmp_path, monkeypatch, fault, reason):
    tris = list(facets(source.read_bytes()))
    if fault == "open":
        tris.pop()
    if fault == "duplicate":
        tris.append(tris[0])
    if fault == "winding":
        tris[0] = tris[0][::-1]
    if fault == "inverted":
        tris = [t[::-1] for t in tris]
    if fault == "island":
        tris += [tuple((x + 10, y, z) for x, y, z in t) for t in tris]
    if fault == "degenerate":
        tris[0] = [tris[0][0]] * 3
    if fault == "tiny":
        tris[0] = [(0, 0, 0), (2e-9, 0, 0), (0, 1, 0)]
    if fault == "infinite":
        tris[0] = [(float("inf"), 0, 0), *tris[0][1:]]
    raw = binary(tris)
    source.write_bytes(raw[:-1] if fault == "truncated" else raw)
    before = source.read_bytes()
    monkeypatch.setattr(studio, "make_project", lambda *a, **k: pytest.fail("Early launch"))
    with pytest.raises(ValueError, match=reason):
        invoke()
    assert not list((tmp_path / "out").iterdir()) and source.read_bytes() == before


def test_wrong_supported_unit_with_plausible_dimensions(source):
    raw = binary(
        [
            tuple(((x - 1) / 3, (y - 2) / 8, (z + 5) / 8) for x, y, z in t)
            for t in facets(source.read_bytes())
        ]
    )
    expected = [25.4, 12.7, 6.35]
    assert measure(millimeters(raw, "in"), expected)["dimensions_mm"] == pytest.approx(expected)
    with pytest.raises(ValueError, match="Check STL units"):
        measure(millimeters(raw, "mm"), expected)


@pytest.mark.parametrize("node", ["item", "component"])
def test_wrong_face_at_same_dimensions(tmp_path, node):
    path = tmp_path / "flipped.3mf"
    flip = 'transform="1 0 0 0 -1 0 0 0 -1 0 0 4"'
    model = "<model><components><component/></components><build><item/></build></model>"
    with ZipFile(path, "w") as z:
        z.writestr("3D/3dmodel.model", model.replace(f"<{node}/>", f"<{node} {flip}/>"))
    with pytest.raises(ValueError, match="bed face"):
        check_bed_face(path)


@pytest.mark.parametrize(
    "fault, reason",
    [
        ("unconfigured", "Configure Studio"),
        ("failed", "reopen failed"),
        ("interrupted", "missing wall"),
        ("changed", "changed"),
        ("extra", "changed"),
    ],
)
def test_no_partial_batch(source, tmp_path, monkeypatch, fault, reason):
    def fail(batch, folder, *args, **kwargs):
        result = picture(batch, folder, *args, **kwargs)
        if fault == "failed":
            raise ValueError("Studio reopen failed.")
        if fault == "interrupted":
            raise InterruptedWall("missing wall")
        (batch / ("extra" if fault == "extra" else "part-1.stl")).write_bytes(b"bad")
        return result

    if fault != "unconfigured":
        monkeypatch.setattr(studio, "make_project", fail)
    before = source.read_bytes()
    good = tmp_path / "out" / "prior" / "old.3mf"
    good.parent.mkdir(parents=True)
    good.write_bytes(b"prior")
    with pytest.raises(ValueError, match=reason):
        invoke()
    assert good.read_bytes() == b"prior" and source.read_bytes() == before
    assert list(good.parent.parent.iterdir()) == [good.parent]


def test_studio_rejection_withholds_print_copy(source, tmp_path, monkeypatch):
    for kind in ("machine", "process", "filament"):
        profile = {"type": kind, "name": kind, "layer_height": "0.2"}
        (tmp_path / f"{kind}.json").write_text(json.dumps(profile))
    exe = tmp_path / "studio.exe"
    exe.touch()
    monkeypatch.setenv("MODEL_TO_PRINT_STUDIO", str(exe))
    monkeypatch.setenv("MODEL_TO_PRINT_PROFILES", str(tmp_path))

    def reject(studio, work, output, args, deadline):
        (output / "result.json").write_text('{"return_code": -18}')

    monkeypatch.setattr(studio, "run", reject)
    with pytest.raises(ValueError, match="Studio draft failed.*code -18"):
        invoke()
    assert not list((tmp_path / "out").iterdir())
    assert list((tmp_path / "state/studio-failures").glob("*/result.json"))


def test_cancelled_worker_cannot_release(source, tmp_path, monkeypatch):
    started, resume = threading.Event(), threading.Event()

    def delayed(*args, **kwargs):
        result = picture(*args, **kwargs)
        started.set()
        assert resume.wait(5)
        return result

    async def exercise():
        task = asyncio.create_task(server.prepare_stl(**REQUEST))
        assert await asyncio.to_thread(started.wait, 5)
        task.cancel()
        resume.set()
        with pytest.raises(asyncio.CancelledError):
            await task

    monkeypatch.setattr(studio, "make_project", delayed)
    asyncio.run(exercise())
    assert not list((tmp_path / "out").iterdir())


def test_mcp_cancellation_preserves_staging_until_worker_exits(source, tmp_path, monkeypatch):
    started, resume = threading.Event(), threading.Event()
    observed = []

    def delayed(batch, *args, **kwargs):
        result = picture(batch, *args, **kwargs)
        started.set()
        assert resume.wait(5)
        observed.append((cancelled.get().is_set(), (batch / "part-1.stl").is_file()))
        return result

    async def request(*, task_status):
        with anyio.CancelScope() as scope:
            task_status.started(scope)
            await server.prepare_stl(**REQUEST)
        observed.append("request ended")

    async def exercise():
        async with anyio.create_task_group() as group:
            scope = await group.start(request)
            try:
                assert await asyncio.to_thread(started.wait, 5)
                scope.cancel()
                await anyio.wait_all_tasks_blocked()
            finally:
                resume.set()

    monkeypatch.setattr(studio, "make_project", delayed)
    asyncio.run(exercise())
    assert observed == [(True, True), "request ended"]
    assert not list((tmp_path / "out").iterdir())


def test_live_sweep_remains_blocked(source, monkeypatch):
    bridge = StandIn()

    @asynccontextmanager
    async def pinned():
        yield bridge

    async def exercise():
        async with server.lifespan(server.mcp) as live:
            service = live()
            await service.inspect()
            checked = await service.check("test", ["1", "2"], review_required=True)
            key = checked["job_id"]
            sweep = await service.sample(
                key, moving="1", fixed=["2", "3"], axis="X", travel_mm=2, step_mm=1
            )
            assert not sweep["passed"]
            before = service.journal().read_bytes(), bridge.calls.copy()
            result = await server.prepare_stl(**REQUEST)
            assert result["studio_project"]["status"] == "sliced"
            with pytest.raises(ValueError, match="Check STL units"):
                await server.prepare_stl(**dict(REQUEST, folder="wrong", units="mm"))
            assert (service.journal().read_bytes(), bridge.calls) == before
            assert service.job(key)["review"]["review_required"]
            with pytest.raises(ValueError, match="motion check"):
                await service.export(key, "blocked")
            assert "stage" not in bridge.calls

    monkeypatch.setattr(server, "connect", pinned)
    monkeypatch.setattr(studio, "make_project", picture)
    asyncio.run(exercise())
