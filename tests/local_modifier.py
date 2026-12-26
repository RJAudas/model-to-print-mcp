"""Opt-in, isolated Studio comparison for a clamp collar and an infill spillover control."""

import json
import os
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from model_to_print_mcp.local_modifier import Band, reinforce
from model_to_print_mcp.modifier_project import CONFIG, SETTINGS, rewrite
from model_to_print_mcp.settings import setting
from model_to_print_mcp.studio import make_project
from model_to_print_mcp.studio_run import load_profiles
from model_to_print_mcp.validation.orientation import orient


def block(path, dims):
    x, y, z = dims
    points = [(a, b, c) for c in (0, z) for a, b in ((0, 0), (x, 0), (x, y), (0, y))]
    faces = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7)]
    for i in range(4):
        j = (i + 1) % 4
        faces.extend([(i, j, j + 4), (i, j + 4, i + 4)])
    with path.open("xb") as stream:
        stream.write(struct.pack("<80xI", len(faces)))
        for face in faces:
            stream.write(struct.pack("<12fH", 0, 0, 0, *(k for i in face for k in points[i]), 0))
    return {
        "dimensions_mm": dims,
        "bounds_mm": [[0, 0, 0], dims],
        "triangles": len(faces),
        "slide": "",
        "role": "",
    }


def control(root):
    presets = root / "profiles"
    presets.mkdir()
    process = load_profiles(Path(setting("PROFILES")), presets)["process"]
    process["wall_loops"] = "3"
    (presets / "process.json").write_text(json.dumps(process), encoding="utf8")
    os.environ["MODEL_TO_PRINT_PROFILES"] = str(presets)
    os.environ["MODEL_TO_PRINT_STATE"] = str(root / "state")
    batch = root / "batch"
    batch.mkdir()
    parts, records = {}, []
    for name, size in (("post", [36, 14, 8]), ("neighbor", [16, 12, 8])):
        path = batch / f"{name}.stl"
        parts[name] = block(path, size)
        records.append(dict(orient(path, parts[name], build="Z"), id=name, path=path.name))
    project = make_project(batch, "control", records, parts)
    assert project["status"] == "sliced"
    return batch / "control.3mf"


def exercise(root):
    source = control(root)
    band = Band("post.stl", 2, 3.6)
    target = root / "collar.3mf"
    # With sparse fill around the region, Studio adds supporting fill beyond the box.
    before = source.read_bytes()
    try:
        reinforce(source, target, band)
    except ValueError as exc:
        assert "Extrusion changed outside" in str(exc), str(exc)
        print("EXPECTED REFUSAL", exc)
    else:
        raise AssertionError("Changed fill outside the collar went unnoticed")
    assert not target.exists() and source.read_bytes() == before

    # Separate baseline. The caps already meet the collar before adding the modifier.
    capped = root / "capped.3mf"
    with ZipFile(source) as archive:
        data = json.loads(archive.read(SETTINGS))
        caps = {"bottom_shell_layers": "10", "top_shell_layers": "23"}
        data.update(caps)
        groups = data["different_settings_to_system"]
        groups[0] = ";".join(sorted(set(groups[0].split(";")) | caps.keys()))
        rewrite(archive, capped, {SETTINGS: json.dumps(data)})
    before = capped.read_bytes()
    result = reinforce(capped, target, band)
    assert result == {
        "part": "post.stl",
        "band_mm": [2, 3.6],
        "layers": 40,
        "reinforced_layers": [11, 18],
        "walls": [3, 6, 3],
        "edited_copy_walls": [3, 4, 3],
        "unchanged_neighbors": ["neighbor.stl"],
    }
    assert capped.read_bytes() == before
    with ZipFile(target) as project, ZipFile(capped) as original:
        assert project.read(SETTINGS) == original.read(SETTINGS)
        assert project.read(CONFIG).count(b'subtype="modifier_part"') == 1
        assert not any(n.endswith(".gcode") for n in project.namelist())
    print("PASS", result)


if __name__ == "__main__":
    if not setting("PROFILES") or not setting("STUDIO"):
        raise SystemExit("Configure the P3C Studio executable and reference profiles.")
    with TemporaryDirectory() as temp:
        exercise(Path(temp))
