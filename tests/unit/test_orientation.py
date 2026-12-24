"""Independent sections and synthetic wall moves. No printer or slicer needed."""

import struct

import pytest

from model_to_print_mcp.process import prepare
from model_to_print_mcp.validation import coupon
from model_to_print_mcp.validation.orientation import orient, section_review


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
def test_existing_part_automatic_and_explicit(tmp_path, axis):
    path = tmp_path / "part.stl"
    part = prism(path, axis)
    review = orient(path, part)["orientation"]
    assert review["mode"] == "bed_comparison" and len(review["candidates"]) == 6
    part = prism(path, axis)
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
    assert result["only_one_wall_first_layer"] == "0"
    assert result["top_one_wall_type"] == "not apply"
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


def fork(path, flip=False):
    """U profile with unequal prongs. No generator metadata, flat or inverted."""
    profile = [(0, 0), (8, 0), (8, 4), (6, 4), (6, 1), (1, 1), (1, 4), (0, 4)]
    vertices = [
        (x, 8 - y if flip else y, 4 - z if flip else z) for x in (0, 10) for y, z in profile
    ]
    ends = [(0, 1, 4), (0, 4, 5), (1, 2, 3), (1, 3, 4), (0, 5, 6), (0, 6, 7)]
    faces = [(c, b, a) for a, b, c in ends] + [(a + 8, b + 8, c + 8) for a, b, c in ends]
    for i in range(8):
        j = (i + 1) % 8
        faces.extend([(i, j, j + 8), (i, j + 8, i + 8)])
    out = bytearray(80) + struct.pack("<I", len(faces))
    for face in faces:
        out += struct.pack("<12fH", 0, 0, 0, *(v for i in face for v in vertices[i]), 0)
    path.write_bytes(out)
    return {
        "bounds_mm": [[0, 0, 0], [10, 8, 4]],
        "dimensions_mm": [10, 8, 4],
        "triangles": len(faces),
        "slide": "",
        "role": "",
    }


@pytest.mark.parametrize("flip", [False, True])
def test_auto_stands_untagged_arms_on_end(tmp_path, flip):
    path = tmp_path / "fork.stl"
    result = orient(path, fork(path, flip))
    pose = result["orientation"]
    assert pose["build_axis"] == "X" and result["dimensions_mm"] == [8, 4, 10]
    assert sorted(pose["shoulders"][0]["flat_joint_areas_mm2"]) == [10, 20]
    for axis in ("Z", "-Z"):
        shelf = pose["candidates"][axis]["weakest_shelf"]
        assert shelf["joint_mm2"] == 30 and shelf["fraction"] == 0.375
    assert not pose["toolpaths_verified"]


@pytest.mark.parametrize("build", ["Z", "-X"])
def test_required_profile_explains_rejected_build_direction(tmp_path, build):
    path = tmp_path / "fork.stl"
    part = fork(path)
    before = path.read_bytes()
    with pytest.raises(ValueError, match=f"build direction {build}.*profile requires X"):
        orient(path, part, axis="X", build=build)
    assert path.read_bytes() == before


def test_force_direction_and_signed_pose(tmp_path):
    path = tmp_path / "fork.stl"
    part = fork(path)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="layer plane"):
        orient(path, part, load="Z", build="-Z")
    with pytest.raises(ValueError, match="load axis X.*profile.*layer plane"):
        orient(path, part, axis="X", load="X")
    assert path.read_bytes() == before
    assert orient(path, part, load="X")["orientation"]["build_axis"][-1] != "X"
    result = orient(path, fork(path), load="Y", build="-Z")
    assert result["orientation"]["bed_face"] == "Z"
    # First vertex (0,6,1) rotates about Y then lands on the former high Z face.
    assert struct.unpack_from("<3f", path.read_bytes(), 96) == (0, 6, 3)
