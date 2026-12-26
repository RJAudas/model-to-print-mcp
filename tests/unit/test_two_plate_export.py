"""Color jobs use the existing export, with an exact partition of the checked IDs."""

import asyncio
import json
import xml.etree.ElementTree as ET
from io import BytesIO
from zipfile import ZipFile

import pytest
from PIL import Image

from model_to_print_mcp.plates import assembly_args, check_layout, validate_layout
from model_to_print_mcp.process import SETTINGS, prepare_project
from model_to_print_mcp.server import mcp
from model_to_print_mcp.studio import editable, make_project

REQUEST = [
    {"name": "Blue rail", "color": "#003399", "parts": [{"part_id": "42", "wall_loops": 6}]},
    {"name": "Red shoes", "color": "#cc0000", "parts": [{"part_id": "7"}, {"part_id": "3"}]},
]
IDS = ["3", "7", "42"]
MATERIAL = {"name": "PLA", "filament_id": "A"}
MODEL = "Metadata/model_settings.config"


def test_opt_in(tmp_path, monkeypatch):
    tools = asyncio.run(mcp.list_tools())
    schema = next(t.inputSchema for t in tools if t.name == "export_stl")
    option = schema["properties"]["color_plates"]
    assert option["default"] is None
    assert option["anyOf"][0]["minItems"] == option["anyOf"][0]["maxItems"] == 2
    plates = validate_layout(REQUEST, IDS)
    for prefix in ("MODEL_TO_PRINT_", "BLENDER_PRINT_"):
        for name in ("STUDIO", "PROFILES"):
            monkeypatch.delenv(prefix + name, raising=False)
    with pytest.raises(ValueError, match="Configure Studio"):
        make_project(tmp_path, "colors", [], {}, color_plates=plates)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "bad",
    [
        {"name": "blue RAIL"},
        {"name": " "},
        {"name": "Red\nBlue"},
        {"color": "#003399"},
        {"color": "red"},
        {"color": "#aa0000;#ffffff"},
        {"parts": []},
        {"parts": [{"part_id": "3"}]},
        {"parts": [{"part_id": "3"}, {"part_id": "42"}]},
        {"parts": [{"part_id": "3"}, {"part_id": "9"}]},
        {"parts": [{"part_id": "3"}, {"part_id": "7", "wall_loops": 1}]},
        {"parts": [{"part_id": "3"}, {"part_id": "7", "path": "other.stl"}]},
        {"filament": "other.json"},
    ],
)
def test_invalid_color_job(bad):
    with pytest.raises(ValueError):
        validate_layout([REQUEST[0], REQUEST[1] | bad], IDS)


def test_draft_uses_only_checked_files(tmp_path):
    layout = validate_layout(REQUEST, IDS)
    batch = tmp_path / "batch"
    draft = tmp_path / "draft"
    batch.mkdir()
    draft.mkdir()
    for key in IDS:
        (batch / f"part-{key}.stl").write_text(key)
    args = assembly_args(layout, batch, draft, "2")
    assert "#003399;#CC0000" in args
    first, second = json.loads((draft / "assembly.json").read_bytes())["plates"]
    assert first["objects"] == [
        {"path": "part-42.stl", "count": 1, "filaments": [1], "print_params": {"wall_loops": "6"}}
    ]
    assert [x["filaments"] for x in second["objects"]] == [[2], [2]]
    assert (draft / "part-7.stl").read_text() == "7"
    with pytest.raises(ValueError, match="cannot reduce"):
        assembly_args(layout, batch, draft, "7")


def thumbnail(rgb, slot):
    buf = BytesIO()
    Image.new("RGBA", (8, 8), (*rgb, 256 - slot)).save(buf, format="PNG")
    return buf.getvalue()


def archive_data():
    config = ET.Element("config")
    data = {}

    def add(parent, **fields):
        for key, value in fields.items():
            ET.SubElement(parent, "metadata", key=key, value=value)

    for i, (name, keys) in enumerate([("Blue rail", ["42"]), ("Red shoes", ["7", "3"])], 1):
        plate = ET.SubElement(config, "plate")
        add(
            plate,
            plater_id=str(i),
            plater_name=name,
            filament_maps="1 1",
            filament_volume_maps="0 0",
            thumbnail_file=f"Metadata/plate_{i}.png",
            thumbnail_no_light_file=f"Metadata/plate_no_light_{i}.png",
            top_file=f"Metadata/top_{i}.png",
            pick_file=f"Metadata/pick_{i}.png",
        )
        for key in keys:
            obj = ET.SubElement(config, "object", id=key)
            add(obj, name=f"part-{key}_1", extruder=str(i))
            if key == "42":
                add(obj, wall_loops="6")
            add(ET.SubElement(obj, "part"), source_file=f"part-{key}.stl", name=f"part-{key}_1")
            add(ET.SubElement(plate, "model_instance"), object_id=key)
        png = thumbnail((0, 51, 153) if i == 1 else (204, 0, 0), i)
        for file in [
            f"plate_{i}",
            f"plate_{i}_small",
            f"plate_no_light_{i}",
            f"top_{i}",
            f"pick_{i}",
        ]:
            data[f"Metadata/{file}.png"] = png
        data[f"Metadata/plate_{i}.json"] = json.dumps(
            {
                "filament_ids": [i - 1],
                "first_extruder": i - 1,
                "filament_colors": [["#003399", "#CC0000"][i - 1]],
            }
        )
    data[MODEL] = ET.tostring(config)
    data["3D/3dmodel.model"] = (
        b'<model><build><item transform="0 1 0 -1 0 0 0 0 1 435.2 122 0"/></build></model>'
    )
    data[SETTINGS] = json.dumps(
        {
            "from": "project",
            "filament_settings_id": ["PLA", "PLA"],
            "filament_colour": ["#003399", "#CC0000"],
            "filament_ids": ["A", "A"],
            "different_settings_to_system": ["", "filament_colour", "", "nozzle_diameter"],
        }
    )
    return data


def write(path, data):
    with ZipFile(path, "x") as archive:
        for key, value in data.items():
            archive.writestr(key, value)


def test_editable_preserves_transforms_thumbnails_and_only_requested_overrides(tmp_path):
    draft, source, target = (tmp_path / name for name in ("draft.3mf", "source.3mf", "final.3mf"))
    plates = validate_layout(REQUEST, IDS)
    data = archive_data()
    write(draft, data)
    with ZipFile(draft) as z:
        previews = check_layout(z, plates, MATERIAL, draft=True, sliced=True)
    editable(draft, source, plates)
    for unrelated in (None, {"part-3.stl": 6}, {"part-42.stl": 5}):
        with pytest.raises(ValueError, match="Conflicting local override"):
            prepare_project(source, target, object_walls=unrelated)
    prepare_project(source, target, rear_seam=True, object_walls={"part-42.stl": 6})
    with ZipFile(target) as z:
        check_layout(z, plates, MATERIAL, thumbnails=previews)
        settings = json.loads(z.read(SETTINGS))
        assert settings["seam_position"] == "back"
        assert settings["different_settings_to_system"][1:] == [
            "filament_colour",
            "",
            "nozzle_diameter",
        ]
        for key in data:
            if key.endswith((".model", ".png")):
                assert z.read(key) == data[key]


def test_dark_color_and_swapped_thumbnail_bytes(tmp_path):
    plates = validate_layout([REQUEST[0] | {"color": "#000000"}, REQUEST[1]], IDS)
    data = archive_data()
    data[SETTINGS] = data[SETTINGS].replace("#003399", "#000000")
    data["Metadata/plate_no_light_1.png"] = thumbnail((51, 51, 51), 1)
    path = tmp_path / "black.3mf"
    write(path, data)
    with ZipFile(path) as z:
        previews = check_layout(z, plates, MATERIAL, draft=True)
    for kind in ("plate_no_light", "plate", "pick", "top"):
        a, b = (f"Metadata/{kind}_{n}.png" for n in (1, 2))
        swapped = tmp_path / f"{kind}.3mf"
        write(swapped, data | {a: data[b], b: data[a]})
        with ZipFile(swapped) as z, pytest.raises(ValueError, match="[Tt]humbnail"):
            # Even the first draft must reject a different unlit plate image.
            expected = None if kind == "plate_no_light" else previews
            check_layout(z, plates, MATERIAL, draft=True, thumbnails=expected)


@pytest.mark.parametrize(
    "fault", ["map", "slot", "override", "thumbnail", "png", "palette", "slice"]
)
def test_reject_wrong_layout(tmp_path, fault):
    plates = validate_layout(REQUEST, IDS)
    data = archive_data()
    if fault == "png":
        del data["Metadata/plate_2_small.png"]
    elif fault == "palette":
        data[SETTINGS] = data[SETTINGS].replace("#CC0000", "#000000")
    elif fault == "slice":
        data["Metadata/plate_2.json"] = data["Metadata/plate_1.json"]
    else:
        old, new = {
            "map": (b"1 1", b"1 2"),
            "slot": (b'extruder" value="2', b'extruder" value="1'),
            "override": (b'wall_loops" value="6', b'wall_loops" value="2'),
            "thumbnail": (b"plate_2.png", b"plate_1.png"),
        }[fault]
        data[MODEL] = data[MODEL].replace(old, new)
    path = tmp_path / "damaged.3mf"
    write(path, data)
    with ZipFile(path) as z, pytest.raises((ValueError, KeyError)):
        check_layout(z, plates, MATERIAL, draft=True, sliced=True)
