"""File checks use the real Studio verifier without a live integration."""

import asyncio
import json
import os
import shutil
import subprocess
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from wall_case import companion, gcode, project

from model_to_print_mcp import server
from model_to_print_mcp.quiet import command
from model_to_print_mcp.standalone import check_slice
from model_to_print_mcp.validation.walls import verify_walls

MARK = {"before": [4.2, 3], "corner": [3, 3], "after": [3, 4.2], "material_side": "left"}


def test_stdio_without_blender_lab_or_studio(tmp_path):
    root = tmp_path / "inputs"
    folder = root / "Studio run"
    folder.mkdir(parents=True)
    source = project(folder, plates=2, count=5).rename(root / "Part A.3mf")
    report = folder / "result.json"
    data = json.loads(report.read_bytes())
    data["sliced_plates"].reverse()
    report.write_text(json.dumps(data))
    marks = {"angle": [MARK]}
    expected = verify_walls(source, folder, marks, require_archive=True)
    assert [r["plate"] for r in expected] == [1, 2]
    assert all(r["requested_checks"] == r["automatic_checks"] == 5 for r in expected)
    state = tmp_path / "private"
    args = command(
        [sys.executable, "-I", "-B", "-m", "model_to_print_mcp.server"], tmp_path / "server.jsonl"
    )
    params = StdioServerParameters(
        command=args[0],
        args=args[1:],
        env={"MODEL_TO_PRINT_INPUT": str(root), "MODEL_TO_PRINT_STATE": str(state)},
    )
    request = {"project": source.name, "slice_folder": folder.name, "wall_bends": marks}

    def files():
        return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}

    async def exercise():
        before = files()
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert len(tools) == 10 and tools["verify_slice"].annotations.readOnlyHint
            assert tools["analyze_print_features"].annotations.readOnlyHint
            assert tools["prepare_stl"].annotations.readOnlyHint is False
            for attempt in range(2):
                result = await client.call_tool("verify_slice", request)
                assert not result.isError and result.structuredContent["wall_bends"] == expected
                assert "unverified" in result.structuredContent["coverage"]
                if attempt == 0:
                    assert not state.exists()
                    refused = await client.call_tool("inspect_scene", {})
                    assert refused.isError and "BLENDER_LAB_EXE" in refused.content[0].text
            assert files() == before
            with (folder / "plate_2.gcode").open("a") as f:
                f.write("\n; different run")
            before = files()
            refused = await client.call_tool("verify_slice", request)
            assert refused.isError and not refused.structuredContent
            assert "Plate 2, angle" in refused.content[0].text
            assert "mismatched embedded G-code" in refused.content[0].text
        assert files() == before

    asyncio.run(exercise())


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    root = tmp_path / "trusted"
    root.mkdir()
    monkeypatch.setenv("MODEL_TO_PRINT_INPUT", str(root))
    return root


def test_existing_slice_never_starts_configured_integrations(inputs, monkeypatch):
    project(inputs)

    def unexpected(*args, **kwargs):
        pytest.fail("Checking an existing slice must not open Lab or launch a process.")

    monkeypatch.setattr(subprocess, "Popen", unexpected)
    monkeypatch.setattr(server, "connect", unexpected)
    monkeypatch.setenv("MODEL_TO_PRINT_STUDIO", sys.executable)
    monkeypatch.setenv("MODEL_TO_PRINT_PROFILES", str(inputs))
    monkeypatch.setenv("BLENDER_LAB_EXE", sys.executable)

    async def exercise():
        async with server.lifespan(server.mcp):
            await server.mcp.list_tools()
            assert (await server.verify_slice("part.3mf", "."))["wall_bends"]

    asyncio.run(exercise())


def test_no_turns_and_partial_height_are_not_full_coverage(inputs):
    square = [(0, 0), (16, 0), (16, 12), (0, 12)]
    project(inputs, sections=[(0, square), (0.8, square)])
    (plain,) = check_slice("part.3mf", ".")["wall_bends"]
    assert plain["status"] == "no_bends_detected" and plain["minimum_confirmed_walls"] is None
    marked = inputs / "angle"
    marked.mkdir()
    project(marked)
    mark = dict(MARK, z_range_mm=[0.2, 0.4])
    (turn,) = check_slice("angle/part.3mf", "angle", {"angle": [mark]})["wall_bends"]
    assert turn["requested_bends"] == turn["requested_checks"] == 1
    with pytest.raises(ValueError, match="missing part"):
        check_slice("angle/part.3mf", "angle", {"other": [mark]})


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("report", "stale Studio report"),
        ("missing", "Plate 2.*cover all project plates"),
        ("layers", "Plate 2.*incomplete Studio layers"),
        ("interruption", "Plate 2, angle, layer 2.*interrupted"),
        ("ambiguous", "Multiple sliced"),
        ("malformed", "Cannot read"),
    ],
)
def test_refuse_whole_slice(inputs, fault, reason):
    source = project(inputs, plates=2)
    report = inputs / "result.json"
    if fault == "report":
        os.utime(report, (1, 1))
    elif fault == "missing":
        data = json.loads(report.read_bytes())
        data["sliced_plates"].pop()
        report.write_text(json.dumps(data))
    elif fault in ("layers", "interruption"):
        text = (
            gcode("G1 E-1") if fault == "interruption" else gcode().rsplit("; CHANGE_LAYER", 1)[0]
        )
        (inputs / "plate_2.gcode").write_text(text)
        companion(source)
    elif fault == "ambiguous":
        shutil.copyfile(inputs / "slice.3mf", inputs / "another.3MF")
    else:
        source.write_bytes(b"not a zip")
    with pytest.raises(ValueError, match=reason) as error:
        check_slice(source.name, ".")
    assert str(inputs) not in str(error.value)


def test_require_distinct_editable_and_sliced_archives_even_for_one_plate(inputs):
    project(inputs)
    with pytest.raises(ValueError, match="editable"):
        check_slice("slice.3mf", ".")
    (inputs / "slice.3mf").unlink()
    with pytest.raises(ValueError, match="Missing matching"):
        check_slice("part.3mf", ".")


def test_reject_paths_outside_configured_input(inputs, monkeypatch):
    project(inputs)
    outside = inputs.parent
    project(outside)
    for value in (
        "../part.3mf",
        r"..\part.3mf",
        str(outside / "part.3mf"),
        "C:part.3mf",
        "//host/share",
        "NUL.3mf",
        "part.3mf:stream",
        "part.3mf.",
    ):
        with pytest.raises(ValueError, match="relative"):
            check_slice(value, ".")
    with pytest.raises(ValueError, match="relative"):
        check_slice("part.3mf", "..")
    for root in ("", "relative", r"\\server\share", str(inputs / "absent")):
        monkeypatch.setenv("MODEL_TO_PRINT_INPUT", root)
        with pytest.raises(ValueError, match="MODEL_TO_PRINT_INPUT"):
            check_slice("part.3mf", ".")


@pytest.mark.parametrize("name", ["part.3mf", "result.json", "plate_1.gcode", "slice.3mf"])
def test_refuse_linked_inputs_including_discovered_files(inputs, name):
    project(inputs)
    (inputs.parent / name).hardlink_to(inputs / name)
    with pytest.raises(ValueError, match="links"):
        check_slice("part.3mf", ".")


def test_refuse_directory_links_before_reading_files(inputs):
    outside = inputs.parent / "elsewhere"
    outside.mkdir()
    project(outside)
    link = inputs / "linked"
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(outside), str(link))
    else:
        link.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="links"):
        check_slice("linked/part.3mf", "linked")
