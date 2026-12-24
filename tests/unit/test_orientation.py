"""Independent sections and synthetic wall moves. No printer or slicer needed."""

import struct
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

from blender_print_mcp.process import prepare
from blender_print_mcp.validation.orientation import orient, section_review

spec = spec_from_file_location(
    "coupon", Path(__file__).resolve().parents[2] / "examples/check_dovetail_slice.py"
)
coupon = module_from_spec(spec)
spec.loader.exec_module(coupon)


def test_asymmetric_roots_and_inverted_section():
    # The left jaw neck is only 0.6 mm despite an 8 mm broad, support-free base.
    profile = [(0, 0), (8, 0), (8, 3), (5, 3), (6, 1), (0.6, 1), (1.2, 3), (0, 3)]
    for flip in [1, -1]:
        points = [(x, flip * y) for x, y in profile]
        edges = list(zip(points, points[1:] + points[:1]))
        report = section_review(edges, 5)
        (root,) = report["shoulders"]
        assert root["root_widths_mm"] == pytest.approx([0.6, 2])
        assert root["flat_joint_areas_mm2"] == pytest.approx([3, 10])
        assert root["width_per_path_mm"] == pytest.approx([0.15, 0.5])
        assert report["end_face_mm2"] == pytest.approx(14.8)


def prism(path, axis):
    # Extruded 3x4 triangle at a nonzero origin. The extrusion is only 2 mm long.
    order = {"X": (2, 0, 1), "Y": (1, 2, 0), "Z": (0, 1, 2)}[axis]
    vertices = [
        tuple(p[i] for i in order) for z in (-5, -3) for p in ((1, 2, z), (4, 2, z), (1, 6, z))
    ]
    faces = [(0, 2, 1), (3, 4, 5), (0, 1, 4), (0, 4, 3), (1, 2, 5), (1, 5, 4), (2, 0, 3), (2, 3, 5)]
    data = bytearray(80) + struct.pack("<I", len(faces))
    for face in faces:
        normal = tuple((0, 0, -1)[i] for i in order)
        data += struct.pack("<12fH", *normal, *(v for i in face for v in vertices[i]), 0)
    path.write_bytes(data)
    return {
        "bounds_mm": [[fn(v) for v in zip(*vertices)] for fn in (min, max)],
        "dimensions_mm": [(3, 4, 2)[i] for i in order],
        "triangles": len(faces),
        "slide": "",
        "role": "",
    }


@pytest.mark.parametrize("axis", ["X", "Y", "Z"])
def test_existing_part_opt_in_only(tmp_path, axis):
    path = tmp_path / "part.stl"
    part = prism(path, axis)
    original = path.read_bytes()
    assert orient(path, part, None)["orientation"]["mode"] == "as_modeled"
    assert path.read_bytes() == original
    result = orient(path, part, axis)
    assert result["dimensions_mm"] == [3, 4, 2]
    assert result["orientation"]["end_face_mm2"] == 6
    assert result["orientation"]["toolpaths_verified"] is False
    first = struct.unpack_from("<12f", path.read_bytes(), 84)
    assert first == (0, 0, -1, 1, 2, 0, 1, 6, 0, 4, 2, 0)


def test_non_prismatic_or_ambiguous_refused_before_writing(tmp_path):
    path = tmp_path / "part.stl"
    part = prism(path, "X")
    original = path.read_bytes()
    with pytest.raises(ValueError):
        orient(path, part, "Y")
    with pytest.raises(ValueError):
        orient(path, dict(part, slide="tag", role="rail"), None)
    assert path.read_bytes() == original


def test_settings_keep_stronger_wall_count_and_user_calibration():
    profile = {
        "type": "process",
        "wall_generator": "classic",
        "wall_loops": "4",
        "layer_height": "0.2",
        "elefant_foot_compensation": "0.18",
        "slicing_mode": "regular",
    }
    result = prepare(profile)
    assert result["wall_generator"] == "arachne"
    assert result["wall_loops"] == "4" and result["slicing_mode"] == "regular"
    assert result["elefant_foot_compensation"] == "0.18"
    coupon_settings = prepare(dict(profile, wall_loops="1"), coupon=True)
    assert coupon_settings["wall_loops"] == "2"
    assert coupon_settings["seam_position"] == "back"
    assert coupon_settings["top_one_wall_type"] == "not apply"
    assert profile["wall_generator"] == "classic"
    with pytest.raises(ValueError):
        prepare(dict(profile, inherits="base"))
    with pytest.raises(ValueError):
        prepare(dict(profile, layer_height="0.28"), coupon=True)


def turns(moves):
    lines = [
        "M83",
        "; CHANGE_LAYER",
        "; start printing object, unique label id: 3",
        "G1 X4.4 Y1.8",
        "; FEATURE: Inner wall",
        "G1 X5.8 Y3.9 E.05",
        *moves,
        "G1 X3 Y4.6 E.06",
    ]
    return any(
        coupon.crosses_bend(run, coupon.CUTS["carriage"]) for _, _, run in coupon.wall_runs(lines)
    )


def test_continuous_bend():
    assert turns(["; LINE_WIDTH: 0.43", "G1 X5.6 Y4.6 E.04"])


@pytest.mark.parametrize(
    "interruption",
    [
        ["G1 X5.6 Y4.6 F7000"],
        ["G1 E-.05"],
        ["; CHANGE_LAYER"],
        ["; FEATURE: Gap infill"],
        ["; FEATURE: Outer wall"],
        ["; WIPE_START"],
        ["G1 X7 Y0 E.04", "G1 X7 Y6 E.08", "G1 X5.6 Y4.6 E.02"],
    ],
)
def test_split_or_detour_is_not_a_bend(interruption):
    assert not turns(interruption)
