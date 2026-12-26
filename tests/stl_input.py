"""Opt-in Studio check. Give a fresh private folder. No Blender, Lab or printer."""

import argparse
import asyncio
import json
import os
import shutil
import struct
import sys
from pathlib import Path
from zipfile import ZipFile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from worker import digest, read

from model_to_print_mcp.process import PRINT_DEFAULTS, SETTINGS
from model_to_print_mcp.quiet import command
from model_to_print_mcp.validation.sections import instances
from model_to_print_mcp.validation.walls import verify_walls

MARK = {"before": [4.2, 3], "corner": [3, 3], "after": [3, 4.2], "material_side": "left"}


def bracket(width):
    """L section along X at an offset from the origin."""
    loop = [(0, 0), (16, 0), (16, width), (width, width), (width, 12), (0, 12)]
    points = [(x, y + 2, z - 1) for x in (-7, -3) for y, z in loop]
    end = [(0, 1, 2), (0, 2, 3), (0, 3, 4), (0, 4, 5)]
    faces = [(c, b, a) for a, b, c in end] + [(a + 6, b + 6, c + 6) for a, b, c in end]
    for i in range(6):
        j = (i + 1) % 6
        faces.extend([(i, j, j + 6), (i, j + 6, i + 6)])
    data = bytearray(80) + struct.pack("<I", len(faces))
    for face in faces:
        data += struct.pack("<12fH", 0, 0, 0, *(v for i in face for v in points[i]), 0)
    return data


def setup(root):
    root.mkdir(parents=True)
    inputs = root / "inputs"
    inputs.mkdir()
    for name, width in (("Angle", 3), ("Thin", 0.72)):
        (inputs / f"{name}.stl").write_bytes(bracket(width))
    profiles = root / "profiles"
    profiles.mkdir()
    for name in ("process.json", "machine.json", "filament.json"):
        shutil.copyfile(Path(os.environ["MODEL_TO_PRINT_PROFILES"]) / name, profiles / name)
    return {
        "MODEL_TO_PRINT_INPUT": str(inputs),
        "MODEL_TO_PRINT_OUTPUT": str(root / "exports"),
        "MODEL_TO_PRINT_STATE": str(root / "state"),
        "MODEL_TO_PRINT_PROFILES": str(profiles),
        "MODEL_TO_PRINT_STUDIO": os.environ["MODEL_TO_PRINT_STUDIO"],
        "MODEL_TO_PRINT_TRACE": "1",
    }


def snapshot(folder):
    return {p: (digest(p), p.stat().st_mtime_ns) for p in folder.rglob("*") if p.is_file()}


def check_project(root, result):
    outputs = root / "exports"
    project = result["studio_project"]
    editable = outputs / project["path"]
    assert read(outputs / result["report_path"]) == result
    attempts = sorted((root / "state/attempts").iterdir())
    assert [read(a / "attempt.json")["stage"] for a in attempts] in (
        ["draft", "reopen"],
        ["draft", "reopen", "rear"],
    )
    final = attempts[-1]
    assert digest(final / "slice.3mf") == digest(outputs / project["slice_path"])
    (plate,) = read(final / "result.json")["sliced_plates"]
    with ZipFile(editable) as archive:
        assert not any(p.endswith((".gcode", ".bgcode")) for p in archive.namelist())
        saved = json.loads(archive.read(SETTINGS))
        assert PRINT_DEFAULTS.keys() <= set(saved["different_settings_to_system"][0].split(";"))
        assert all(saved[k] == v for k, v in PRINT_DEFAULTS.items())
        (obj,) = instances(archive, plate).values()
        ((vertices, faces),) = obj.positioned
        assert len(faces) == 20 and obj.pose[8] == 1
        x, y, z = zip(*vertices)
        assert abs(min(z)) < 0.001 and abs(max(z) - 4) < 0.001
        assert sorted([round(max(a) - min(a), 3) for a in (x, y)]) == [12, 16]
    pose = result["files"][0]["orientation"]
    assert pose["bed_face"] == "-X" and pose["load_axes"] == ["Y"]
    reports = verify_walls(editable, final, {"part-1.stl": [MARK]}, require_archive=True)
    assert reports == project["wall_bends"] == [pose["wall_continuity"]]
    (turn,) = reports
    assert turn["status"] == "verified" and turn["minimum_confirmed_walls"] == 2
    assert turn["automatic_checks"] == turn["requested_checks"] == turn["layers"] == 20


async def exercise(root):
    env = setup(root)
    original = snapshot(root / "inputs")
    args = command(
        [sys.executable, "-I", "-B", "-m", "model_to_print_mcp.server"], root / "server.jsonl"
    )
    params = StdioServerParameters(command=args[0], args=args[1:], env=env)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        request = {"units": "mm", "expected_dimensions_mm": [4, 16, 12], "load_axes": ["Y"]}
        ok = await client.call_tool(
            "prepare_stl", dict(request, source="Angle.stl", folder="angle", wall_bends=[MARK])
        )
        assert not ok.isError, ok.content[0].text
        check_project(root, ok.structuredContent)
        before = snapshot(root / "exports")
        thin = await client.call_tool(
            "prepare_stl", dict(request, source="Thin.stl", folder="thin", build_axis="X")
        )
        assert thin.isError and "missing continuous inner wall" in thin.content[0].text, (
            thin.content[0].text
        )
        assert snapshot(root / "exports") == before
        assert [p.name for p in (root / "exports").iterdir()] == ["angle"]
    assert original == snapshot(root / "inputs")
    for attempt in (root / "state/attempts").iterdir():
        assert read(attempt / "attempt.json")["sha256"] == {
            f.name: digest(f) for f in attempt.iterdir() if f.name != "attempt.json"
        }
        if os.name == "nt":
            start, end = map(json.loads, (attempt / "launch.jsonl").read_bytes().splitlines())
            assert start["isolated"] and end["exit"] == 0
    print("Verified 20 layers, automatic and marked bends. Missing inner wall withheld.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    asyncio.run(exercise(parser.parse_args().folder.resolve()))
