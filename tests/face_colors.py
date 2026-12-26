"""Opt-in engineering check. Background Blender and queued Studio, no printer."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

COLORS = [
    {"material_slot": 2, "color": "#362E6E"},
    {"material_slot": 3, "color": "#FFFFE0"},
    {"material_slot": 0, "color": "#D4AF37"},
]


def build(root):
    """Run only inside the isolated Blender process."""
    import bpy

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from model_to_print_mcp.blender import core

    assert bpy.app.background and not bpy.data.filepath
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.001
    # Build along X in Blender. The print copy has X along the long edge.
    vertices = [
        (z, x, y) for x in (0, 6, 16, 30, 40, 48) for y, z in ((0, 0), (24, 0), (24, 1.6), (0, 1.6))
    ]
    faces = [(0, 3, 2, 1), (20, 21, 22, 23)]
    for i in range(5):
        for j in range(4):
            a, b = 4 * i + j, 4 * i + (j + 1) % 4
            faces.append((a, b, b + 4, a + 4))
    obj = core.new_object("Cover", scene.collection, vertices, faces)
    obj.location = (5, 10, -2)
    for name in ("Gold", "Unused", "Indigo", "Ivory"):
        obj.data.materials.append(bpy.data.materials.new(name))
    for face in obj.data.polygons:
        face.material_index = 2
    key = core.object_id(obj)
    art, trim = (obj.data.polygons[i] for i in (8, 16))
    previous_args = None
    for name, slots in (("cover", (3, 0)), ("swap", (0, 3))):
        art.material_index, trim.material_index = slots
        bpy.context.view_layer.update()
        report = core.check([key])
        part = report["parts"][key]
        assert report["passed"] and part["triangles"] == 44
        directory = root / name
        directory.mkdir()
        if name == "swap":
            assert previous_args["expected"][key] == part["fingerprint"]
            try:
                core.stage(**previous_args, directory=directory)
            except ValueError as exc:
                assert "Face materials changed" in str(exc)
            else:
                raise AssertionError("Stale paint accepted")
        args = {
            "ids": [key],
            "expected": {key: part["fingerprint"]},
            "material_fingerprint": part["material_fingerprint"],
        }
        stage = core.stage(**args, directory=directory)
        previous_args = args
        (directory / "case.json").write_text(json.dumps([report, stage]), encoding="utf8")


class Cover:
    """Replay the isolated Blender snapshots through the normal session and handoff."""

    def __init__(self, directory):
        self.directory = directory
        self.report, self.stage = json.loads((directory / "case.json").read_bytes())
        (self.key,) = self.report["parts"]

    async def call(self, action, **kw):
        part = self.report["parts"][self.key]
        if action == "inspect":
            return {
                "pid": 1,
                "scene": "Cover",
                "file": "cover.blend",
                "target_id": "a" * 32,
                "scene_key": "b" * 32,
                "blender": "fixture",
                "scale": 0.001,
                "objects": [part],
                "count": 1,
            }
        if action == "check":
            return self.report
        assert action == "stage" and kw["material_fingerprint"] == part["material_fingerprint"]
        filename = f"part-{self.key}.stl"
        shutil.copyfile(self.directory / filename, Path(kw["directory"]) / filename)
        return self.stage


def check_faces(archive, expected):
    from model_to_print_mcp.validation.sections import meshes

    model = ET.fromstring(archive.read("3D/3dmodel.model"))
    (item,) = model.findall("{*}build/{*}item")
    (obj,) = model.findall("{*}resources/{*}object")
    assert obj.get("id") == item.get("objectid")
    ((mesh, _),) = meshes(archive, model, obj)
    coords = [(float(v.get("x")), float(v.get("z"))) for v in mesh.findall("{*}vertices/{*}vertex")]
    left = min(x for x, z in coords)
    top = max(z for x, z in coords)
    faces = mesh.findall("{*}triangles/{*}triangle")
    assert len(faces) == 44
    for face in faces:
        points = [coords[int(face.get(k))] for k in ("v1", "v2", "v3")]
        x = sum(p[0] for p in points) / 3 - left
        tool = expected(x) if all(z == top for _, z in points) else 0
        assert face.get("paint_color") == ("4", "8", "0C")[tool]


def top_surface(archive, expected):
    """Read actual positive object extrusions. Exclude purge, prime tower and travel."""
    from model_to_print_mcp.validation.toolpaths import NUMBER

    plate = json.loads(archive.read("Metadata/plate_1.json"))
    (box,) = [o["bbox"] for o in plate["bbox_objects"] if o["name"] != "wipe_tower"]
    assert abs(box[2] - box[0] - 48) < 0.001
    samples = [0, 0, 0]
    tool = None
    top = False
    for line in archive.read("Metadata/plate_1.gcode").decode().splitlines():
        if line.startswith("T") and line[1:].isdigit():
            tool = int(line[1:])
        if line.startswith(("; FEATURE:", "; CHANGE_LAYER", "; OBJECT_ID:", "; WIPE_START")):
            top = line == "; FEATURE: Top surface"
            previous = None
        if top and line.startswith("G1 "):
            args = {k: float(v) for k, v in NUMBER.findall(line)}
            if "X" not in args or "Y" not in args:
                previous = None
                continue
            point = (args["X"] - box[0], args["Y"] - box[1])
            if previous and args.get("E", 0) > 0:
                x, y = ((a + b) / 2 for a, b in zip(point, previous))
                if 3 < y < 21 and min(abs(x - b) for b in (6, 16, 30, 40)) > 1:
                    assert tool == expected(x), (x, tool, expected(x))
                    samples[tool] += 1
            previous = point
    assert min(samples) > 10, samples
    return samples


def stage_covers(root):
    from worker import blender

    from model_to_print_mcp.quiet import command

    root.mkdir()
    host = root / "blender"
    with blender(host) as (base, opts):
        argv = [*base, "--offline-mode", "--python", str(Path(__file__).resolve()), "--", str(root)]
        subprocess.run(command(argv, host / "launch.jsonl"), check=True, timeout=40, **opts)


async def exercise(root):
    from model_to_print_mcp.validation.session import Session

    os.environ.update(
        MODEL_TO_PRINT_OUTPUT=str(root / "out"), MODEL_TO_PRINT_STATE=str(root / "state")
    )
    for name, art, trim in (("cover", 1, 2), ("swap", 2, 1)):
        lab = Cover(root / name)
        session = Session(lab)
        target = await session.inspect()
        job = await session.check(target["target_id"], [lab.key], review_required=True)
        result = await session.export(
            job["job_id"],
            name,
            build_axes={lab.key: "X"},
            face_colors=COLORS,
            approved_revision=job["review"]["revision"],
        )
        project = result["studio_project"]
        assert project["plates"] == 1 and "face_slots" not in result["files"][0]
        assert [c["material_slot"] for c in project["face_colors"]] == [2, 3, 0]
        (report,) = project["wall_bends"]
        gap = report["prime_tower"]["clearance_mm"]
        assert gap > 0 and report["layers"] == 8

        def expected(x, art=art, trim=trim):
            return art if 6 < x < 16 else trim if 30 < x < 40 else 0

        with ZipFile(root / "out" / project["path"]) as z:
            assert not any(k.endswith(".gcode") for k in z.namelist())
            check_faces(z, expected)
        with ZipFile(root / "out" / project["slice_path"]) as z:
            check_faces(z, expected)
            print(
                name,
                "top surface extrusion samples by tool",
                top_surface(z, expected),
                "tower clearance (mm)",
                gap,
            )


if __name__ == "__main__":
    folder = Path(sys.argv[-1]).resolve()
    if "--" in sys.argv:
        build(folder)
    else:
        stage_covers(folder)
        asyncio.run(exercise(folder))
