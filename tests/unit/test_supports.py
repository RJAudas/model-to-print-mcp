"""Placement decisions, scoped Studio overrides and actual layer evidence."""

import base64
import json
import struct
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from test_project import make_project
from wall_case import companion, gcode, project

from model_to_print_mcp.process import SETTINGS, prepare, prepare_project
from model_to_print_mcp.studio import validate_slice
from model_to_print_mcp.validation.support_paths import verify_posts
from model_to_print_mcp.validation.supports import targets
from model_to_print_mcp.validation.walls import verify_walls


def test_asymmetric_brim_needs_independent_wall_alignment(tmp_path):
    source = project(tmp_path)
    path = tmp_path / "plate_1.gcode"
    text = gcode().replace("; OBJECT_ID: 17", "; FEATURE: Brim\n; OBJECT_ID: 17", 1)
    path.write_text(text)
    companion(source, boxes={"plate_1": [8, 16, 32, 36]})
    assert verify_walls(source, tmp_path)[0]["status"] == "verified"
    companion(source, boxes={"plate_1": [10.1, 16, 32, 36]})
    with pytest.raises(ValueError, match="footprint"):
        verify_walls(source, tmp_path)


def test_omitted_regions_and_negative_pose():
    # Twelve individual downward triangles after mapping world -X to print +Z.
    data = bytearray(84)
    for y in range(0, 48, 4):
        data.extend(struct.pack("<12fH", 1, 0, 0, 2, y, 0, 2, y + 2, 0, 2, y, 2, 0))
    part = {"triangles": 12, "dimensions_mm": [10, 48, 2], "bounds_mm": [[0, 0, 0], [10, 48, 2]]}
    spec = targets(part, base64.b64encode(data), "-X", [], 0.2, 10)
    assert spec["regions"] == len(spec["probes"]) == 12
    assert all(x < 0 and 0 < y < 2 and z == 8 for _, (x, y, z) in spec["probes"])


@pytest.mark.parametrize("blender,expected", [(True, "0"), (False, "1")])
def test_defaults_on_reopen_and_seam_retry(tmp_path, blender, expected):
    profile = {"type": "process", "enable_support": "1"}
    assert prepare(profile, blender=blender)["enable_support"] == expected
    src, dst = tmp_path / "old.3mf", tmp_path / "new.3mf"
    make_project(src)
    prepare_project(src, dst, blender=blender, rear_seam=True)
    with ZipFile(dst) as z:
        config = json.loads(z.read(SETTINGS))
    assert config["enable_support"] == expected
    assert "enable_support" in config["different_settings_to_system"][0].split(";")
    assert config["seam_position"] == "back"


def test_slicer_cannot_reenable_supports(tmp_path):
    src = tmp_path / "in.3mf"
    make_project(src, metadata='<object><metadata key="enable_support" value="1"/></object>')
    with pytest.raises(ValueError, match="enable_support"):
        prepare_project(src, tmp_path / "out.3mf", blender=True)
    plate = {"id": 1, "warning_message": "", "objects": []}
    (tmp_path / "plate_1.gcode").write_text("; wall_generator = arachne\n; enable_support = 1\n")
    with pytest.raises(ValueError, match="support generation"):
        list(validate_slice(tmp_path, [], [plate], blender=True))


def proof(change="", height=0.2):
    part = SimpleNamespace(name="slot", xy=lambda xy: complex(18 - xy[1], 20 + xy[0]))
    plan = {
        "build_axis": "Z",
        "layer_mm": 0.2,
        "posts": [
            {
                "name": "post",
                "center_mm": [4, 3],
                "half_width_mm": 1,
                "tip_half_width_mm": 0.24,
                "shoulder_mm": 0.58,
                "base_mm": 0.21,
                "top_mm": 0.78,
                "target_z_mm": 0.8,
                "remove_toward": "-X",
            }
        ],
    }
    if change == "short":
        plan["posts"][0].update(shoulder_mm=0.38, top_mm=0.58)
    lines = ["G90", "M83", "; LINE_WIDTH: 0.48"]
    for i in range(1, 7):
        x = 15
        if i == 4 and change == "tip_shift":
            x = 15.6
        if i == 5:
            if change == "edge":
                x = 15.42
            elif change == "separated":
                x = 15.6
        move = f"G1 X{x} Y24.8 E.1"
        label, feature = 7, "Outer wall"
        if i == 2 and change == "unclassified":
            feature = "Inner wall"
        if i == 3:
            if change == "travel":
                move = "G1 X15 Y24.8"
            elif change == "shift":
                move = "G1 X25 Y24.8 E.1"
            elif change == "other":
                label = 9
            elif change == "generated":
                feature = "Support"
        lines.extend(
            [
                "; CHANGE_LAYER",
                f"; Z_HEIGHT: {i / 5}",
            ]
        )
        if i == 3 and change in {"inherited", "unclassified"}:
            lines.extend(
                [
                    "; stop printing object, unique label id: 7",
                    "; OBJECT_ID: 7",
                    "; start printing object, unique label id: 7",
                ]
            )
        else:
            lines.extend([f"; OBJECT_ID: {label}", f"; FEATURE: {feature}"])
        lines.append("G1 X25 Y23.2" if i == 3 and change == "shift" else f"G1 X{x} Y23.2")
        if i == 3 and change == "wipe":
            lines.append("; WIPE_START")
        if (change == "roof_gap" and i == 5) or (change == "short" and i == 4):
            continue
        if change != "late" or i >= 4:
            lines.append(move)
    return verify_posts({"7": part}, {"slot": plan}, lines, height)["slot"][0]


def test_model_paths_only_inside_open_interval():
    post = proof()
    assert post["plate_xy_mm"] == [15, 24]
    assert (post["first_layer"], post["last_layer"], post["overhang_layer"]) == (2, 4, 5)
    with pytest.raises(ValueError, match="layer height"):
        proof(height=0.28)


def test_tip_can_continue_the_same_objects_outer_wall_across_layers():
    assert proof("inherited") == proof()


def test_tip_must_reach_the_overhang_on_the_next_layer():
    assert proof("edge")["overhang_layer"] == 5
    for change in ("short", "roof_gap", "separated"):
        with pytest.raises(ValueError, match="no contact"):
            proof(change)
    with pytest.raises(ValueError, match="missing model extrusion"):
        proof("tip_shift")


@pytest.mark.parametrize(
    "fault", ["travel", "shift", "other", "generated", "late", "wipe", "unclassified"]
)
def test_do_not_count_floor_roof_or_unrelated_paths(fault):
    with pytest.raises(ValueError, match="missing model extrusion|slicer-generated"):
        proof(fault)
