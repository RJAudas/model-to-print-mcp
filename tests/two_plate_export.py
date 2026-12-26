"""Opt-in P3C regression. Run with configured Studio and resolved profiles."""

import asyncio
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image
from studio_bends import bracket

from model_to_print_mcp.handoff import digest
from model_to_print_mcp.process import SETTINGS
from model_to_print_mcp.validation import walls
from model_to_print_mcp.validation.sections import POSITION_TOLERANCE
from model_to_print_mcp.validation.session import Session
from model_to_print_mcp.validation.toolpaths import layers

PLATES = [
    {"name": "Orange", "color": "#F47732", "parts": [{"part_id": "2", "wall_loops": 4}]},
    {"name": "Teal", "color": "#155D72", "parts": [{"part_id": "1", "wall_loops": 3}]},
]


class Brackets:
    """Supply real, asymmetric L sections to the normal job and staging path."""

    def __init__(self, root, widths):
        self.parts = {}
        self.source = root
        for key, width in widths.items():
            name = f"part-{key}.stl"
            part = bracket(root / name, width, 0, 0)
            self.parts[key] = dict(
                part, id=key, name=name, passed=True, fingerprint=digest(root / name)
            )

    async def call(self, action, **kw):
        if action == "inspect":
            return {
                "pid": 1,
                "scene": "Brackets",
                "file": "pair.blend",
                "target_id": "a" * 32,
                "scene_key": "b" * 32,
                "blender": "fixture",
                "scale": 0.001,
                "objects": list(self.parts.values()),
                "count": len(self.parts),
            }
        if action == "check":
            return {"passed": True, "parts": {k: self.parts[k] for k in kw["ids"]}}
        assert action == "stage"
        for key in kw["ids"]:
            name = self.parts[key]["name"]
            shutil.copyfile(self.source / name, Path(kw["directory"]) / name)
        return {"files": [{"id": k, "name": self.parts[k]["name"]} for k in kw["ids"]]}


def mark(width):
    return [
        {
            "before": [width + 1.5, width],
            "corner": [width, width],
            "after": [width, width + 1.5],
            "material_side": "left",
            "z_range_mm": [0, width],
        }
    ]


async def export(root, profiles, name, widths, *, rear=False):
    work = root / name
    work.mkdir()
    local = work / "profiles"
    local.mkdir()
    for kind in ("machine", "filament", "process"):
        shutil.copyfile(profiles / f"{kind}.json", local / f"{kind}.json")
    pair = len(widths) == 2
    if not pair or rear:
        process = local / "process.json"
        data = json.loads(process.read_bytes())
        if not pair:
            # Match each object override independently, via the normal solo process.
            data["wall_loops"] = str(next(iter(widths.values())))
        if rear:
            # Isolate a thin section from interruptions at the default seam.
            data["seam_position"] = "back"
        process.write_text(json.dumps(data), encoding="utf8")
    with patch.dict(
        os.environ,
        MODEL_TO_PRINT_OUTPUT=str(root / "exports"),
        MODEL_TO_PRINT_STATE=str(work),
        MODEL_TO_PRINT_PROFILES=str(local),
        MODEL_TO_PRINT_TRACE="1",
    ):
        session = Session(Brackets(work, widths))
        target = await session.inspect()
        job = await session.check(target["target_id"], list(widths), review_required=True)
        result = await session.export(
            job["job_id"],
            name,
            build_axes=dict.fromkeys(widths, "Z"),
            wall_bends={k: mark(w) for k, w in widths.items() if w >= 3},
            color_plates=PLATES if pair else None,
            approved_revision=job["review"]["revision"],
        )
    batch = root / "exports" / name
    project = batch / f"{name}.3mf"
    info = result["studio_project"]
    index = json.loads((batch / "scene-index.json").read_bytes())
    assert index["approved_revision"] == job["review"]["revision"]
    assert all(digest(batch / f) == sha for f, sha in index["sha256"].items())
    if pair:
        assert [p["name"] for p in index["color_plates"]] == ["Orange", "Teal"]
        assert index["critical_bends"] == {f"part-{k}.stl": mark(w) for k, w in widths.items()}
        assert {p["id"]: p["plate"] for p in index["parts"]} == {"2": 1, "1": 2}
        readme = (batch / "README.md").read_text(encoding="utf8")
        for i, plate in enumerate(PLATES, 1):
            assert index["color_plates"][i - 1] == dict(plate, plate=i, filament_slot=i)
            assert f"Plate {i} · {plate['name']} · slot {i} · `{plate['color']}`" in readme
        with ZipFile(project) as archive:
            assert json.loads(archive.read(SETTINGS))["filament_colour"] == ["#F47732", "#155D72"]
            assert not any(n.endswith(".gcode") for n in archive.namelist())
            for i, plate in enumerate(PLATES, 1):
                with (
                    archive.open(f"Metadata/plate_no_light_{i}.png") as stream,
                    Image.open(stream) as image,
                ):
                    rgb = tuple(bytes.fromhex(plate["color"][1:]))
                    colors = image.getcolors(image.width * image.height)
                    assert any(pixel[:3] == rgb and pixel[3] for _, pixel in colors)
            (draft,) = (work / "attempts").glob("*-draft")
            with ZipFile(draft / "draft.3mf") as original:
                for entry in original.namelist():
                    if entry.endswith((".model", ".png")):
                        assert archive.read(entry) == original.read(entry)
    else:
        assert "color_plates" not in index and "critical_bends" not in index
    stage = "rear" if info["seam_adjusted"] else "reopen"
    (folder,) = (work / "attempts").glob(f"*-{stage}")
    manifest = json.loads((folder / "attempt.json").read_bytes())
    assert digest(folder / "slice.3mf") == digest(batch / index["sliced_copy"])
    marks = {f"part-{k}.stl": mark(w) for k, w in widths.items()}
    paths, reports = trace(project, folder, marks)
    assert reports == info["wall_bends"]
    for f, sha in manifest["sha256"].items():
        with (folder / f).open("rb") as stream:
            assert hashlib.file_digest(stream, "sha256").hexdigest() == sha
    return paths


def trace(project, folder, marks):
    """Observe the real verifier, including every bend beyond the public report cap."""
    paths = {}
    active = None
    continuous = walls.continuous

    def capture(stream, parts):
        nonlocal active
        (label,) = parts
        rows = paths[parts[label].name] = []
        for layer in layers(stream, parts):
            active = []
            rows.append((layer.index, layer.top, layer.height, layer.runs[label], active))
            yield layer

    def observe(bend, runs, diameter):
        result = continuous(bend, runs, diameter)
        active.append((bend.corner, result))
        return result

    with patch.object(walls, "layers", capture), patch.object(walls, "continuous", observe):
        reports = walls.verify_walls(project, folder, marks, require_archive=True)
    assert all(r["status"] == "verified" and r["automatic_checks"] == 20 for r in reports)
    return paths, reports


async def exercise(root):
    root.mkdir()
    profiles = Path(os.environ["MODEL_TO_PRINT_PROFILES"])
    widths = {"1": 3, "2": 4}
    pair = await export(root, profiles, "pair", widths)
    for key, width in widths.items():
        name = f"part-{key}.stl"
        solo = await export(root, profiles, f"solo{key}", {key: width})
        assert len(pair[name]) == 20
        for a, b in zip(pair[name], solo[name], strict=True):
            assert a[:4] == b[:4], (name, a[0], "ordered wall path differs")
            assert len(a[4]) == 1 + (a[0] <= width * 5)
            for (p, result), (q, reference) in zip(a[4], b[4], strict=True):
                assert abs(p - q) <= POSITION_TOLERANCE and result == reference
        print(name, "matches all 20 solo layers, ordered walls and bends")

    def released():
        return {p: digest(p) for p in (root / "exports").rglob("*") if p.is_file()}

    prior = released()
    for number, key in enumerate(("2", "1"), 1):
        try:
            await export(root, profiles, f"thin{number}", widths | {key: 0.72}, rear=True)
        except walls.InterruptedWall as exc:
            assert f"Plate {number}, part-{key}.stl" in str(exc)
            assert "Wall continuity interrupted (missing continuous inner wall)" in str(exc)
            assert prior == released() and not (root / "exports" / f"thin{number}").exists()
            print(str(exc).splitlines()[0], "Previous handoffs unchanged.")
        else:
            raise AssertionError("Released a thin bracket.")


if __name__ == "__main__":
    asyncio.run(exercise(Path(sys.argv[1]).resolve()))
