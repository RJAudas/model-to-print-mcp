"""One checked mesh can carry several paint colors without changing geometry."""

import asyncio
import json
import struct
import xml.etree.ElementTree as ET
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from model_to_print_mcp import handoff, studio
from model_to_print_mcp.face_colors import PaintedPart, paint_code, validate_colors
from model_to_print_mcp.process import SETTINGS
from model_to_print_mcp.server import mcp
from model_to_print_mcp.validation.session import Session

REQUEST = [
    {"material_slot": 2, "color": "#362e6e"},
    {"material_slot": 3, "color": "#FFFFE0"},
    {"material_slot": 0, "color": "#D4AF37"},
]
PART = {
    "id": "1",
    "name": "Book",
    "passed": True,
    "fingerprint": "same",
    "slide": "",
    "bounds_mm": [[0, 0, 0], [10, 10, 2]],
    "dimensions_mm": [10, 10, 2],
    "triangles": 4,
    "material_fingerprint": "checked",
    "material_slots": [
        {"material_slot": 0, "name": "Gold"},
        {"material_slot": 2, "name": "Indigo"},
        {"material_slot": 3, "name": "Ivory"},
    ],
}
SLOTS = [0, 2, 3, 2]
MODEL = "3D/3dmodel.model"


def write_stl(path):
    vertices = [(0, 0, 0), (10, 0, 0), (0, 10, 0), (0, 0, 2)]
    faces = [(0, 2, 1), (0, 1, 3), (1, 2, 3), (2, 0, 3)]
    data = bytes(80) + struct.pack("<I", 4)
    for a, b, c in faces:
        data += struct.pack("<12fH", 0, 0, 0, *vertices[a], *vertices[b], *vertices[c], 0)
    path.write_bytes(data)


def test_schema_and_slot_order():
    tool = next(t for t in asyncio.run(mcp.list_tools()) if t.name == "export_stl")
    field = tool.inputSchema["properties"]["face_colors"]
    assert field["default"] is None
    assert field["anyOf"][0]["minItems"] == 2 and field["anyOf"][0]["maxItems"] == 16
    assert [paint_code(i) for i in (1, 2, 3, 4, 16)] == ["4", "8", "0C", "1C", "DC"]
    with pytest.raises(ValueError, match="one part"):
        validate_colors(REQUEST, {"1": PART, "2": PART})
    empty = [s | {"name": None} for s in PART["material_slots"]]
    with pytest.raises(ValueError, match="every used"):
        validate_colors(REQUEST, {"1": PART | {"material_slots": empty}})


@pytest.mark.parametrize(
    "bad",
    [
        {"material_slot": 3},
        {"material_slot": 1},
        {"material_slot": False},
        {"material_slot": "2"},
        {"color": "indigo"},
        {"color": "#d4af37"},
        {"file": "new"},
    ],
)
def test_bad_mapping(bad):
    with pytest.raises(ValueError):
        validate_colors([REQUEST[0] | bad, *REQUEST[1:]], {"1": PART})


@pytest.mark.parametrize("slots", [None, [0, 2, 3], [0, 2, 2, 2], [0, 2, 3, 9]])
def test_refuse_incomplete_staging(tmp_path, slots):
    path = tmp_path / "part-1.stl"
    write_stl(path)
    with pytest.raises(ValueError):
        PaintedPart.from_stl(path, validate_colors(REQUEST, {"1": PART}), slots)


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "swapped",
        "moved",
        "lost",
        "extra",
        "palette",
        "plate",
        "purge_only",
    ],
)
def test_reopened_paint_by_triangle_and_actual_use(tmp_path, fault):
    path = tmp_path / "part-1.stl"
    write_stl(path)
    paint = PaintedPart.from_stl(path, validate_colors(REQUEST, {"1": PART}), SLOTS)
    args, seed = paint.draft_args(tmp_path, path.name)
    assert "#362E6E;#FFFFE0;#D4AF37" in args
    with ZipFile(seed) as z:
        model = ET.fromstring(z.read(MODEL))
    faces = model.findall(".//{*}triangle")
    assert [f.get("paint_color") for f in faces] == ["0C", "4", "8", "4"]
    for v in model.findall(".//{*}vertex"):
        v.set("x", str(float(v.get("x")) - 5))
    item = model.find("{*}build/{*}item")
    item.set("transform", "0 1 0 -1 0 0 0 0 1 128 128 0")
    settings = {"filament_settings_id": ["PLA"] * 3, "filament_colour": paint.palette}
    plate = {"filament_ids": [0, 1, 2], "filament_colors": paint.palette}
    usage = [{"id": i, "main_used_g": 1.2} for i in range(1, 4)]
    if fault == "swapped":
        faces[0].set("paint_color", "8")
        faces[2].set("paint_color", "0C")
    elif fault == "moved":
        faces[0].set("v1", "3")
    elif fault == "lost":
        del faces[0].attrib["paint_color"]
    elif fault == "extra":
        model.find("{*}build").append(item)
    elif fault == "palette":
        settings["filament_colour"].reverse()
    elif fault == "plate":
        plate["filament_ids"].reverse()
    elif fault == "purge_only":
        usage[1]["main_used_g"] = 0
    with ZipFile(BytesIO(), "w") as z:
        z.writestr(SETTINGS, json.dumps(settings))
        z.writestr("Metadata/plate_1.json", json.dumps(plate))
        z.writestr(MODEL, ET.tostring(model))
        reports = [{"id": 1, "filaments": usage}]
        if fault:
            with pytest.raises(ValueError):
                paint.check(z, {"name": "PLA"}, reports)
        else:
            paint.check(z, {"name": "PLA"})
            paint.check(z, {"name": "PLA"}, reports)


class Book:
    fingerprint = "checked"

    async def call(self, action, **kwargs):
        if action == "inspect":
            return {
                "pid": 1,
                "target_id": "book",
                "scene_key": "b" * 32,
                "file": "book.blend",
                "scene": "Cover",
                "objects": [PART],
                "count": 1,
                "scale": 0.001,
                "blender": "test",
            }
        if action == "check":
            return {
                "passed": True,
                "parts": {"1": PART | {"material_fingerprint": self.fingerprint}},
            }
        assert action == "stage" and kwargs["material_fingerprint"] == "checked"
        write_stl(Path(kwargs["directory"]) / "part-1.stl")
        return {"files": [{"id": "1", "name": "Book", "face_slots": SLOTS}]}


@pytest.mark.parametrize("change", ["draft", "reopen", "retry", "release", "unconfigured"])
def test_changed_paint_blocks_release(tmp_path, monkeypatch, change):
    for key in ("STATE", "OUTPUT", "STUDIO", "PROFILES"):
        for prefix in ("MODEL_TO_PRINT_", "BLENDER_PRINT_"):
            monkeypatch.delenv(prefix + key, raising=False)
    monkeypatch.setenv("MODEL_TO_PRINT_OUTPUT", str(tmp_path / "out"))
    monkeypatch.setenv("MODEL_TO_PRINT_STATE", str(tmp_path / "state"))
    lab = Book()
    session = Session(lab)
    run = asyncio.run
    run(session.inspect())
    checked = run(session.check("book", ["1"], review_required=True))
    job = checked["job_id"]
    with pytest.raises(ValueError, match="approval"):
        run(session.export(job, "old", approved_revision="old", face_colors=REQUEST))
    with pytest.raises(ValueError, match="either"):
        run(session.export(job, "mixed", color_plates=[], face_colors=REQUEST))

    def simulate(*args, before_slice, paint, blender):
        assert blender
        assert paint.palette == ["#362E6E", "#FFFFE0", "#D4AF37"]
        for stage in ("draft", "reopen", "retry"):
            if stage == change:
                lab.fingerprint = "swapped"
            before_slice()
        lab.fingerprint = "swapped"
        return {"status": "sliced"}

    if change != "unconfigured":
        monkeypatch.setattr(studio, "make_project", simulate)
        monkeypatch.setattr(handoff, "stage", lambda *args: handoff.inventory(args[0]))
    message = "Configure Studio" if change == "unconfigured" else "Face materials changed"
    with pytest.raises(ValueError, match=message):
        run(
            session.export(
                job, "book", approved_revision=checked["review"]["revision"], face_colors=REQUEST
            )
        )
    assert not list((tmp_path / "out").iterdir())
    if change != "unconfigured":
        assert job not in session.jobs
