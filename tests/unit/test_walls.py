"""Small synthetic sections and Bambu-style paths. No installed profiles required."""

import json
import math
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import pytest
from pydantic import ValidationError
from wall_case import companion, gcode, project, tapered_entry

from model_to_print_mcp.evidence import Evidence, current
from model_to_print_mcp.studio_run import stage_errors
from model_to_print_mcp.validation.bends import automatic, continuous, single_outer_trace, specified
from model_to_print_mcp.validation.placement import UnverifiedPlacement
from model_to_print_mcp.validation.slice import SliceError
from model_to_print_mcp.validation.toolpaths import arc, layers
from model_to_print_mcp.validation.walls import InterruptedWall, WallBend, main, verify_walls

# A 3 mm L, translated by (10,20) on the plate. The inside turn is at (13,23).
MARK = WallBend(before=[4.2, 3], corner=[3, 3], after=[3, 4.2], material_side="left")
FILLET = WallBend(before=[5, 3], corner=[3.293, 3.293], after=[3, 5], material_side="left")


def test_tapered_rounded_entry_control(tmp_path):
    p = tapered_entry(tmp_path, 5.5)
    reverse = FILLET.model_copy(
        update={"before": FILLET.after, "after": FILLET.before, "material_side": "right"}
    )
    (report,) = verify_walls(p, tmp_path, {"angle": [FILLET, reverse]})
    assert report == {
        "plate": 1,
        "part": "angle",
        "status": "verified",
        "minimum_confirmed_walls": 2,
        "layers": 7,
        "automatic_checks": 7,
        "automatic_status": "verified",
        "requested_bends": 2,
        "requested_checks": 14,
        "requested_results": [
            {"mark": 1, "status": "verified", "checks": 7, "first_layer": 1, "last_layer": 7},
            {"mark": 2, "status": "verified", "checks": 7, "first_layer": 1, "last_layer": 7},
        ],
        "locations": [{"plate_xy_mm": [13.293, 23.293], "first_layer": 1, "last_layer": 7}],
    }


def test_taper_displaces_only_mark_entry_despite_continuous_paths(tmp_path):
    p = tapered_entry(tmp_path, 4.6)
    partial = FILLET.model_copy(update={"z_range_mm": (0, 0.6)})
    (report,) = verify_walls(p, tmp_path, {"angle": [partial]})
    assert report["automatic_checks"] == 7 and report["requested_checks"] == 3
    with pytest.raises(SliceError, match=r"angle, layer 4, Z 0.8.*mark 1.*unverified.*section"):
        verify_walls(p, tmp_path, {"angle": [FILLET]})


def test_replay_of_saved_marks_uses_the_same_checks(tmp_path):
    p = tapered_entry(tmp_path, 4.6)
    partial = FILLET.model_copy(update={"z_range_mm": (0, 0.6)})
    assert verify_walls(p, tmp_path, {"angle": [partial.model_dump(mode="json")]}) == verify_walls(
        p, tmp_path, {"angle": [partial]}
    )
    with pytest.raises(SliceError, match="layer 4.*mark 1.*unverified"):
        verify_walls(p, tmp_path, {"angle": [FILLET.model_dump(mode="json")]})
    with pytest.raises(ValidationError):
        verify_walls(p, tmp_path, {"angle": [{"corner": [3, 3]}]})


def inherited_layer():
    blocks = gcode().split("; CHANGE_LAYER")
    # End the first layer with a labeled outer wall, so Studio's placement
    # parser carries its label into the next layer of the same object.
    first = blocks[1].split("; FEATURE: Bridge")[0]
    intro, outer = first.split("; FEATURE: Outer wall")
    outer, inner = outer.split("; FEATURE: Inner wall")
    blocks[1] = intro + "; FEATURE: Inner wall" + inner + "; FEATURE: Outer wall" + outer
    return blocks


@pytest.mark.parametrize("trace", ["two walls", "fragment", 0.6, 0.9, 0.2])
def test_inherited_label_requires_a_single_outer_trace(tmp_path, trace):
    p = project(tmp_path)
    blocks = inherited_layer()
    header = blocks[2].split("; FEATURE: Outer wall")[0]
    if trace == "fragment":
        blocks[2] = header + "G1 X14.21 Y22.8\nG1 X14.19 E.01\n"
    elif trace == "two walls":
        blocks[2] = re.sub(r"; FEATURE: (Outer|Inner) wall\n", "", blocks[2])
    else:
        # Same closed L at different depths. Only 0.2 mm is close enough
        # to be an outer wall at both flanks and the bisector.
        blocks[2] = header + (
            f"G1 X{10 + trace} Y{32 - trace}\nG1 Y{20 + trace} E.2\n"
            f"G1 X{26 - trace} E.2\nG1 Y{23 - trace} E.2\n"
            f"G1 X{13 - trace} E.2\nG1 Y{32 - trace} E.2\nG1 X{10 + trace} E.2\n"
        )
    (tmp_path / "plate_1.gcode").write_text("; CHANGE_LAYER".join(blocks))
    companion(p)
    error, reason = (InterruptedWall, "inner wall") if trace == 0.2 else (SliceError, "unverified")
    with pytest.raises(error, match=f"layer 2.*{reason}"):
        verify_walls(p, tmp_path, {"angle": [MARK]})


def inherited_trace(tmp_path, points, features=None):
    p = project(tmp_path)
    blocks = inherited_layer()
    blocks[2] = blocks[2].split("; FEATURE: Outer wall")[0]
    for i, (x, y) in enumerate(points):
        if features and i in features:
            blocks[2] += f"; FEATURE: {features[i]} wall\n"
        blocks[2] += f"G1 X{x} Y{y}" + (" E.2\n" if i else "\n")
    (tmp_path / "plate_1.gcode").write_text("; CHANGE_LAYER".join(blocks))
    companion(p)
    return p


OUTER = [(10.2, 31.8), (10.2, 20.2), (25.8, 20.2), (25.8, 22.8), (12.8, 22.8), (12.8, 31.8)]
INNER = [(10.6, 31.4), (10.6, 20.6), (25.4, 20.6), (25.4, 22.4), (12.4, 22.4), (12.4, 31.4)]


@pytest.mark.parametrize(
    "trace",
    [
        OUTER + [OUTER[0]] + INNER + [INNER[0], OUTER[0]],
        # Almost complete laps in opposite directions, with no repeated vertices.
        OUTER + [(10.26, 31.8), (10.66, 31.4)] + INNER[::-1] + [OUTER[0]],
        # Touch and cross the interior of the first edge away from the tested bend.
        OUTER + [(10.2, 31.2), (10.7, 31.6), OUTER[0]],
        OUTER + [(9.9, 31.2), (10.7, 31.6), OUTER[0]],
        OUTER + [(11.0, 31.8), (11.5, 31.8), OUTER[0]],
    ],
    ids=["joined", "narrow return", "touch", "cross", "backtrack"],
)
@pytest.mark.parametrize("reverse", [False, True])
def test_compound_inherited_trace_is_unverified(tmp_path, trace, reverse):
    p = inherited_trace(tmp_path, trace[::-1] if reverse else trace)
    with pytest.raises(SliceError) as error:
        verify_walls(p, tmp_path, {"angle": [MARK]})
    for source in ("automatic", "mark 1"):
        context = f"Plate 1, angle, layer 2, Z 0.4 mm, plate XY (13.000, 23.000) mm, {source}"
        assert f"{context}. Wall continuity unverified" in str(error.value)
    assert "ambiguous wall labels" in str(error.value)
    assert "interrupted (" not in str(error.value)


def test_single_inherited_contour_with_seam_gap(tmp_path):
    p = inherited_trace(tmp_path, OUTER + [(10.26, 31.8)])
    with pytest.raises(InterruptedWall, match="layer 2.*missing continuous inner wall"):
        verify_walls(p, tmp_path, {"angle": [MARK]})


def test_return_track_requires_an_opposite_surface():
    bend = specified(4.2 + 3j, 3 + 3j, 3 + 4.2j, "left", 0.4)
    # Both faces of a 0.72 mm L pass through the same gates. Moving the
    # opposite face away leaves the same two tracks on one side of a 3 mm L.
    points = [(2.48, 11.8), (2.48, 2.48), (15.8, 2.48), (15.8, 2.8), (2.8, 2.8), (2.8, 11.8)]
    segments = [(a, b, 0.4) for a, b in zip(points, points[1:] + points[:1])]
    for inset, expected in [(2.28, True), (0, False)]:
        loop = [complex(inset, inset), 16 + inset * 1j, 16 + 3j, 3 + 3j, 3 + 12j, inset + 12j]
        assert single_outer_trace(segments, bend, 0.4, [loop]) is expected


@pytest.mark.parametrize("gap", [0.25, 0.4, 0.6])
@pytest.mark.parametrize("reverse", [False, True])
def test_nested_tracks_on_same_face_need_labels(tmp_path, gap, reverse):
    # A simple ring can still trace two walls along the same face of a thick L.
    trace = OUTER + [(10.2 + gap, 31.8), (10.6 + gap, 31.4)] + INNER[::-1] + [OUTER[0]]
    if reverse:
        trace.reverse()
    features = {1: "Inner", 8: "Outer"} if reverse else {1: "Outer", 8: "Inner"}
    p = inherited_trace(tmp_path, trace, features)
    (report,) = verify_walls(p, tmp_path, {"angle": [MARK]})
    assert report["status"] == "verified"

    path = tmp_path / "plate_1.gcode"
    blocks = path.read_text().split("; CHANGE_LAYER")
    blocks[2] = re.sub(r"; FEATURE: (Outer|Inner) wall\n", "", blocks[2])
    path.write_text("; CHANGE_LAYER".join(blocks))
    companion(p)
    with pytest.raises(SliceError) as error:
        verify_walls(p, tmp_path, {"angle": [MARK]})
    for source in ("automatic", "mark 1"):
        assert f"{source}. Wall continuity unverified" in str(error.value)


def test_closing_gap_cannot_supply_a_missing_crossing(tmp_path):
    trace = [(12.8, 22.85), *OUTER[5:], *OUTER[:4], (12.85, 22.8)]
    p = inherited_trace(tmp_path, trace)
    with pytest.raises(SliceError, match="layer 2.*unverified"):
        verify_walls(p, tmp_path, {"angle": [MARK]})


@pytest.mark.parametrize("missing", ["both", "inner", "outer", "inherited outer"])
def test_unlabeled_extrusion_cannot_be_diagnosed_as_a_missing_wall(tmp_path, missing):
    p = project(tmp_path)
    blocks = gcode().split("; CHANGE_LAYER") if missing == "outer" else inherited_layer()
    header = blocks[2].split("; FEATURE: Outer wall")[0]
    outer = """; FEATURE: Outer wall
G1 X10.2 Y31.8
G1 Y20.2 E.2
G1 X25.8 E.2
G1 Y22.8 E.2
G1 X12.8 E.2
G1 Y31.8 E.2
G1 X10.2 E.2
"""
    inner = """; FEATURE: Inner wall
G1 X16 Y22.4
G2 X12.4 Y22.4 I-1.8 J100 E.2
G2 X12.4 Y26 I100 J1.8 E.2
"""
    blocks[2] = header + (inner + outer if missing == "inner" else outer + inner)
    path = tmp_path / "plate_1.gcode"
    path.write_text("; CHANGE_LAYER".join(blocks))
    companion(p)
    (report,) = verify_walls(p, tmp_path, {"angle": [MARK]})
    assert report["automatic_checks"] == report["requested_checks"] == 4
    if missing != "inner":
        blocks[2] = blocks[2].replace("; FEATURE: Outer wall\n", "")
    if missing in ("inner", "both"):
        blocks[2] = blocks[2].replace("; FEATURE: Inner wall\n", "")
    path.write_text("; CHANGE_LAYER".join(blocks))
    companion(p)
    with pytest.raises(SliceError) as error:
        verify_walls(p, tmp_path, {"angle": [MARK]})
    assert re.search("layer 2.*automatic.*unverified", str(error.value))
    assert re.search("layer 2.*mark 1.*unverified", str(error.value))
    assert "Wall continuity interrupted" not in str(error.value)


def test_untagged_full_circle_is_local_to_object_and_layer():
    blocks = inherited_layer()
    blocks[2] += "; OBJECT_ID: 18\nG3 I2 J0 E.2\n"
    stream = "; CHANGE_LAYER".join(blocks).splitlines()
    assert [layer.unclassified for layer in layers(stream, {"17", "18"})] == [
        set(),
        {"18"},
        set(),
        set(),
    ]


def test_reopen_reports_invalid_bend_spacing(tmp_path, monkeypatch):
    p = project(tmp_path)
    monkeypatch.setenv("MODEL_TO_PRINT_STATE", str(tmp_path / "private"))
    far = WallBend(before=[13, 3], corner=[3, 3], after=[3, 10], material_side="left")
    with (
        pytest.raises(SliceError, match=r"Place bend probes 1\.5 to 12 nozzle diameters"),
        stage_errors(tmp_path, "reopen", []),
    ):
        verify_walls(p, tmp_path, {"angle": [far]})

    (report,) = verify_walls(p, tmp_path, {"angle": [MARK]})
    assert report["requested_checks"] == report["layers"] == 4


def test_every_failed_turn_survives_managed_refusal(tmp_path, monkeypatch):
    p = tapered_entry(tmp_path, 4.2, cut=True)
    monkeypatch.setenv("MODEL_TO_PRINT_STATE", str(tmp_path / "private"))
    evidence = Evidence({}, stage="reopen")
    token = current.set(evidence)
    try:
        with pytest.raises(SliceError) as error, stage_errors(tmp_path, "reopen", []):
            verify_walls(p, tmp_path, {"angle": [FILLET]})
    finally:
        current.reset(token)
    message = str(error.value)
    assert str(tmp_path) not in message
    for layer, z, kind, reason in [
        (1, 0.2, "automatic", "inner wall"),
        (1, 0.2, "mark 1", "inner wall"),
        (4, 0.8, "automatic", "too little surface"),
        (4, 0.8, "mark 1", "section"),
    ]:
        location = f"Plate 1, angle, layer {layer}, Z {z} mm, plate XY (13.293, 23.293) mm"
        status = "interrupted" if layer == 1 else "unverified"
        assert re.search(rf"{re.escape(location)}.*{kind}.*{status}.*{reason}", message)
    assert evidence.views["walls_reopen"]["layer"] == 1
    assert "inner wall" in evidence.views["walls_reopen"]["problem"]


def test_interrupted_rounded_entry_is_still_a_wall_failure(tmp_path):
    p = tapered_entry(tmp_path, 5.5, cut=True)
    with pytest.raises(InterruptedWall, match=r"angle, layer 1.*inner wall"):
        verify_walls(p, tmp_path, {"angle": [FILLET]})


@pytest.mark.parametrize(
    "change", [{"corner": (3.04, 3.04)}, {"after": (2.96, 4.2)}, {"material_side": "right"}]
)
def test_required_turn_must_follow_the_boundary(tmp_path, change):
    p = project(tmp_path)
    with pytest.raises(SliceError, match="mark 2.*unverified.*section"):
        verify_walls(p, tmp_path, {"angle": [MARK, MARK.model_copy(update=change)]})


def test_cli_reports_breaks_and_missing_local_paths_across_plates(tmp_path, monkeypatch, capsys):
    p = project(tmp_path, 2)
    (tmp_path / "plate_1.gcode").write_text(gcode("G1 E-1", 4))
    blocks = gcode().split("; CHANGE_LAYER")
    # Keep labeled outer paths elsewhere on layer 2, then omit layer 3's
    # paths entirely. Other layers still establish the plate position.
    blocks[2] = blocks[2].split("G1 X16 Y22.8")[0]
    blocks[3] = blocks[3].split("; FEATURE: Outer wall")[0]
    (tmp_path / "plate_2.gcode").write_text("; CHANGE_LAYER".join(blocks))
    companion(p)
    monkeypatch.setattr(sys, "argv", ["walls", str(p), str(tmp_path)])
    with pytest.raises(SystemExit) as exc:
        main()
    result = capsys.readouterr()
    assert exc.value.code == 1 and not result.out
    assert re.search("Plate 1, angle, layer 4.*interrupted.*inner wall", result.err)
    for layer in (2, 3):
        assert re.search(
            rf"Plate 2, angle, layer {layer}.*13.000, 23.000.*unverified.*missing wall paths",
            result.err,
        )


def test_unmeasurable_flank_does_not_hide_another_turn(tmp_path):
    # A slot with one too-short entry at the right root and a long left wall.
    profile = [(0, 0), (16, 0), (16, 3.2), (9, 3.2), (9, 3), (3, 3), (3, 12), (0, 12)]
    p = project(tmp_path, sections=[(0, profile), (0.8, profile)])
    (tmp_path / "plate_1.gcode").write_text(gcode("G1 E-1"))
    companion(p)
    with pytest.raises(SliceError) as error:
        verify_walls(p, tmp_path)
    message = str(error.value)
    assert message.count("too little surface") == 4
    assert re.search("layer 2.*19.000, 23.000.*unverified.*too little surface", message)
    assert re.search("layer 2.*13.000, 23.000.*interrupted.*inner wall", message)


def test_missing_mark_samples_include_their_ranges_and_block_retry(tmp_path):
    p = project(tmp_path)
    (tmp_path / "plate_1.gcode").write_text(gcode("G1 E-1"))
    companion(p)
    marks = [
        MARK.model_copy(update={"z_range_mm": interval}) for interval in [(0, 0.02), (0.2, 0.21)]
    ]
    with pytest.raises(SliceError) as error:
        verify_walls(p, tmp_path, {"angle": marks})
    message = str(error.value)
    assert "interrupted" in message
    for i, interval in enumerate(("[0, 0.02)", "[0.2, 0.21)"), 1):
        assert f"angle, Z range {interval} mm, plate XY (13.000, 23.000) mm, mark {i}" in message
    assert message.count("No layer sampled") == 2


def test_all_layers_and_local_height_request(tmp_path):
    p = project(tmp_path)
    mark = MARK.model_copy(update={"z_range_mm": (0.2, 0.4)})
    (report,) = verify_walls(p, tmp_path, {"angle": [mark]})
    assert report["minimum_confirmed_walls"] == 2 and report["layers"] == 4
    assert report["locations"] == [{"plate_xy_mm": [13, 23], "first_layer": 1, "last_layer": 4}]
    assert report["automatic_checks"] == 4 and report["requested_checks"] == 1
    with pytest.raises(ValueError, match="No layer"):
        verify_walls(p, tmp_path, {"angle": [MARK.model_copy(update={"z_range_mm": (0, 0.01)})]})
    with pytest.raises(ValueError, match="missing part"):
        verify_walls(p, tmp_path, {"absent": [MARK]})


@pytest.mark.parametrize(
    "origins", [[(0, 0), (217.5, -75.75)], [(-410.21, 0.125), (32.5, 489.125)], [(0, -201), (0, 0)]]
)
def test_local_coordinates_follow_plate_ids_not_order(tmp_path, origins):
    p = project(tmp_path, origins=origins, count=5)
    file = tmp_path / "result.json"
    data = json.loads(file.read_bytes())
    data["sliced_plates"].reverse()
    file.write_text(json.dumps(data))
    # A stale archive and an unrelated editable project are not matches.
    shutil.copyfile(p, tmp_path / "editable.3mf")
    shutil.copyfile(tmp_path / "slice.3mf", tmp_path / "stale.3mf")
    with (tmp_path / "plate_1.gcode").open("a") as f:
        f.write("\n; fresh")
    companion(p, boxes={"plate_2": [6, 16, 30, 36]})
    before = {f: f.read_bytes() for f in tmp_path.iterdir()}
    reports = verify_walls(p, tmp_path, {"angle": [MARK]})
    assert [r["plate"] for r in reports] == [1, 2]
    for r in reports:
        assert r["automatic_checks"] == r["requested_checks"] == 5
        assert r["locations"] == [{"plate_xy_mm": [13, 23], "first_layer": 1, "last_layer": 5}]
    assert all(f.read_bytes() == payload for f, payload in before.items())


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "duplicate",
        "stale",
        "swapped",
        "uneven",
        "label",
        "nan",
        "partial",
        "missing_id",
        "ambiguous",
    ],
)
def test_uncertain_placement_is_not_a_break(tmp_path, fault):
    p = project(tmp_path, 2, count=4)
    archive = tmp_path / "slice.3mf"
    plate = 2
    if fault == "missing":
        archive.unlink()
        plate = 1
    elif fault == "duplicate":
        shutil.copyfile(archive, tmp_path / "other.3mf")
        plate = 1
    elif fault == "stale":
        (tmp_path / "plate_2.gcode").write_text(gcode("G1 E-1", count=4))
    elif fault == "swapped":
        companion(
            p, alter=lambda f: f.update({"Metadata/plate_2.gcode": f["Metadata/plate_1.gcode"]})
        )
    elif fault == "uneven":
        companion(p, boxes={"plate_2": [6, 16, 32, 36]})
    elif fault == "nan":
        companion(p, boxes={"plate_2": [10, 20, 26, float("nan")]})
    elif fault == "partial":
        companion(p, alter=lambda f: f.pop("Metadata/plate_2.json"))
    elif fault == "label":
        (tmp_path / "plate_2.gcode").write_text(gcode(count=4).replace("ID: 17", "ID: 71"))
        companion(p)
    else:
        result = tmp_path / "result.json"
        data = json.loads(result.read_bytes())
        record = data["sliced_plates"][1]
        if fault == "missing_id":
            del record["id"]
        else:
            record["objects"] *= 2
        result.write_text(json.dumps(data))
    with pytest.raises(UnverifiedPlacement, match=rf"Plate {plate}, angle.*unverified"):
        verify_walls(p, tmp_path)


def test_cli_finds_renamed_slice_and_refuses_ambiguous_footprints(tmp_path, monkeypatch, capsys):
    p = project(tmp_path, 2)
    archive = tmp_path / "slice.3mf"
    archive.rename(tmp_path / "Studio output.3MF")
    monkeypatch.setattr(sys, "argv", ["walls", str(p), str(tmp_path)])
    main()
    assert [r["plate"] for r in json.loads(capsys.readouterr().out)] == [1, 2]

    def duplicate_object(files):
        key = "Metadata/plate_2.json"
        data = json.loads(files[key])
        data["bbox_objects"] *= 2
        files[key] = json.dumps(data)

    companion(p, alter=duplicate_object)
    (tmp_path / "Studio output.3MF").unlink()
    with pytest.raises(SystemExit) as exc:
        main()
    captured = capsys.readouterr()
    assert exc.value.code == 1 and not captured.out
    assert "Plate 2, angle. Wall continuity unverified" in captured.err


def test_report_rounding_does_not_move_local_bends(tmp_path):
    p = project(tmp_path, 2)
    result = tmp_path / "result.json"
    data = json.loads(result.read_bytes())
    box = data["sliced_plates"][1]["objects"][0]["bbox"]
    box["x"] += 0.002
    result.write_text(json.dumps(data))
    report = verify_walls(p, tmp_path, {"angle": [MARK]})[1]
    assert report["locations"] == [{"plate_xy_mm": [13, 23], "first_layer": 1, "last_layer": 4}]
    box["x"] += 1
    result.write_text(json.dumps(data))
    with pytest.raises(UnverifiedPlacement, match="Plate 2, angle.*position"):
        verify_walls(p, tmp_path)


def test_one_plate_no_archive_requires_independent_evidence(tmp_path):
    p = project(tmp_path, count=4)
    (tmp_path / "slice.3mf").unlink()
    assert verify_walls(p, tmp_path)[0]["status"] == "verified"
    with pytest.raises(UnverifiedPlacement, match="Missing matching"):
        verify_walls(p, tmp_path, require_archive=True)
    (tmp_path / "plate_1.gcode").write_text(gcode(count=4).replace("; LINE_WIDTH: 0.4", ""))
    with pytest.raises(UnverifiedPlacement, match="independent"):
        verify_walls(p, tmp_path)
    p.unlink()
    p = project(tmp_path, origins=[(8, 9)], count=4)
    (tmp_path / "slice.3mf").unlink()
    with pytest.raises(UnverifiedPlacement, match="Conflicting"):
        verify_walls(p, tmp_path)


@pytest.mark.parametrize("count", [1, 2, 4])
def test_equal_sized_footprint_still_requires_independent_proof(tmp_path, count):
    p = project(tmp_path, 2, count=count)
    path = tmp_path / "plate_2.gcode"
    path.write_text(path.read_text().replace("G1 X16 Y22.8", "; LINE_WIDTH: 0.42\nG1 X16 Y22.8"))
    companion(p, boxes={"plate_2": [10.1, 20, 26.1, 32]})
    first = 1 if count < 3 else 2
    with pytest.raises(UnverifiedPlacement, match=f"Plate {first}, angle.*unverified"):
        verify_walls(p, tmp_path)


def test_late_layer_drift_is_not_a_wall_failure(tmp_path):
    p = project(tmp_path, 2, count=6)
    path = tmp_path / "plate_2.gcode"
    blocks = path.read_text().split("; CHANGE_LAYER")
    blocks[5] = re.sub(r"X([\d.]+)", lambda m: f"X{float(m[1]) + 0.1:g}", blocks[5])
    path.write_text("; CHANGE_LAYER".join(blocks))
    companion(p, boxes={"plate_2": [6, 16, 30, 36]})
    with pytest.raises(UnverifiedPlacement, match="Plate 2, angle.*Conflicting.*layer 5"):
        verify_walls(p, tmp_path)


@pytest.mark.parametrize("fault", ["omitted", "reused", "duplicate_label"])
def test_complete_build_membership_is_required(tmp_path, fault):
    p = project(tmp_path, 2, studio=True)
    with ZipFile(p) as z:
        files = {k: z.read(k) for k in z.namelist()}
    config = ET.fromstring(files["Metadata/model_settings.config"])
    second = config.findall("plate")[1]
    node = second.find("model_instance")
    if fault == "omitted":
        config.remove(second)
        result = tmp_path / "result.json"
        data = json.loads(result.read_bytes())
        data["sliced_plates"].pop()
        result.write_text(json.dumps(data))
        (tmp_path / "plate_2.gcode").unlink()
        (tmp_path / "slice.3mf").unlink()
    elif fault == "reused":
        node.find("metadata[@key='object_id']").set("value", "1")
    else:
        ET.SubElement(node, "metadata", key="identify_id", value="17")
    files["Metadata/model_settings.config"] = ET.tostring(config)
    with ZipFile(p, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    # Model a fresh run of the edited project, leaving the membership fault intact.
    for output in tmp_path.iterdir():
        if output != p:
            output.touch()
    with pytest.raises(UnverifiedPlacement, match="part-.*unverified.*(instance|Duplicate)"):
        verify_walls(p, tmp_path)


@pytest.mark.parametrize("second", ["report", "archive", "gcode"])
def test_coverage_precedes_geometry_then_first_placement_failure_wins(
    tmp_path, second, monkeypatch
):
    p = project(tmp_path, 2)

    def omit_second(files):
        if second == "archive":
            del files["Metadata/plate_2.json"]

    companion(p, boxes={"plate_1": [6, 16, 32, 36]}, alter=omit_second)
    if second == "report":
        result = tmp_path / "result.json"
        data = json.loads(result.read_bytes())
        del data["sliced_plates"][1]["id"]
        result.write_text(json.dumps(data))
    elif second == "gcode":
        (tmp_path / "plate_2.gcode").unlink()
    if second == "archive":
        expected = "Plate 1, angle.*Conflicting"
    else:

        def unexpected(*args):
            pytest.fail("Incomplete slice reached dimensions or paths")

        monkeypatch.setattr("model_to_print_mcp.validation.placement.instances", unexpected)
        monkeypatch.setattr("model_to_print_mcp.validation.placement.check_member", unexpected)
        expected = "Plate 2, angle.*" + ("project plates" if second == "report" else "G-code")
    with pytest.raises(UnverifiedPlacement, match=expected):
        verify_walls(p, tmp_path)


def test_failed_archive_selection_is_independent_of_filename(tmp_path):
    p = project(tmp_path, 2)
    stale = tmp_path / "a.3mf"
    (tmp_path / "slice.3mf").rename(stale)
    with (tmp_path / "plate_1.gcode").open("a") as f:
        f.write("\n; fresh")
    companion(p, alter=lambda files: files.pop("Metadata/plate_2.json"))
    for _ in range(2):
        with pytest.raises(UnverifiedPlacement, match="Plate 2, angle.*plate_2.json"):
            verify_walls(p, tmp_path)
        if stale.exists():
            stale.rename(tmp_path / "z.3mf")


def test_later_unknown_origin_precedes_earlier_break(tmp_path):
    p = project(tmp_path, 2, count=4)
    (tmp_path / "plate_1.gcode").write_text(gcode("G1 E-1", count=4))
    companion(p, boxes={"plate_2": [10, 20, 28, 32]})
    with pytest.raises(UnverifiedPlacement, match="Plate 2, angle"):
        verify_walls(p, tmp_path)


def test_rotated_objects_must_agree_on_a_common_origin(tmp_path):
    p = project(tmp_path, origins=[(180, -60)])
    with ZipFile(p) as z:
        files = {name: z.read(name) for name in z.namelist()}
    model = ET.fromstring(files["3D/3dmodel.model"])
    second = ET.fromstring(ET.tostring(model.find("resources/object")))
    second.set("id", "2")
    model.find("resources").append(second)
    ET.SubElement(
        model.find("build"), "item", objectid="2", transform="0 1 0 -1 0 0 0 0 1 230 -20 0"
    )
    files["3D/3dmodel.model"] = ET.tostring(model)
    config = ET.fromstring(files["Metadata/model_settings.config"])
    config.append(ET.fromstring('<object id="2"><metadata key="name" value="turned"/></object>'))
    inst = ET.SubElement(config.find("plate"), "model_instance")
    for k, v in (("object_id", "2"), ("instance_id", "0"), ("identify_id", "23")):
        ET.SubElement(inst, "metadata", key=k, value=v)
    files["Metadata/model_settings.config"] = ET.tostring(config)
    with ZipFile(p, "w") as z:
        for name, payload in files.items():
            z.writestr(name, payload)
    result = tmp_path / "result.json"
    data = json.loads(result.read_bytes())
    data["sliced_plates"][0]["objects"].append(
        {
            "name": "turned",
            "bbox": {"x": 218, "y": -20, "z": 0, "width": 12, "depth": 16, "height": 0.8},
        }
    )
    result.write_text(json.dumps(data))
    turned = """; OBJECT_ID: 23
; FEATURE: Outer wall
; LINE_WIDTH: 0.4
G1 X38.2 Y40.2
G1 X49.8 E.2
G1 Y55.8 E.2
G1 X47.2 E.2
G1 X38.2 Y42.8
G1 Y40.2 E.2
G1 X47.2 Y46
G1 Y42.8 E.2
G1 X44 E.2
; FEATURE: Inner wall
G1 X47.6 Y46
G1 Y42.4 E.2
G1 X44 E.2"""
    path = tmp_path / "plate_1.gcode"
    path.write_text(gcode().replace("; FEATURE: Bridge", turned))

    def local_boxes(files):
        files["Metadata/plate_1.json"] = json.dumps(
            {
                "bbox_objects": [
                    {"name": "turned", "bbox": [38 + error, 40, 50 + error, 56]},
                    {"name": "angle", "bbox": [10 + angle_dx, 20, 26 + angle_dx, 32]},
                ]
            }
        ).encode()

    angle_dx = error = 0
    companion(p, alter=local_boxes)
    report = verify_walls(p, tmp_path, {"turned": [MARK]})[1]
    assert report["requested_checks"] == report["automatic_checks"] == 4
    assert report["locations"][0]["plate_xy_mm"] == [47, 43]
    error = 1
    companion(p, alter=local_boxes)
    with pytest.raises(UnverifiedPlacement, match="turned.*(disagree|Conflicting)"):
        verify_walls(p, tmp_path)

    # Each part individually fits its own estimate within 0.004 mm. The two
    # measured origins differ by 0.012 mm, so no shared translation is valid.
    angle_dx, error = 0.002, -0.002

    def shifted(text, dx):
        return re.sub(r"X([\d.]+)", lambda m: f"X{float(m[1]) + dx:g}", text)

    path.write_text(shifted(gcode(), 0.006).replace("; FEATURE: Bridge", shifted(turned, -0.006)))
    companion(p, alter=local_boxes)
    with pytest.raises(UnverifiedPlacement, match="Plate 1, angle, turned.*Conflicting"):
        verify_walls(p, tmp_path)


def test_moved_component_and_build_transform_cancel(tmp_path):
    p = project(tmp_path)

    def split_transform(files):
        key = "3D/3dmodel.model"
        model = ET.fromstring(files[key])
        model.find("resources/object").set("id", "2")
        parent = ET.SubElement(model.find("resources"), "object", id="1")
        ET.SubElement(
            ET.SubElement(parent, "components"),
            "component",
            objectid="2",
            transform="1 0 0 0 1 0 0 0 1 3 7 0",
        )
        model.find("build/item").set("transform", "1 0 0 0 1 0 0 0 1 7 13 0")
        files[key] = ET.tostring(model)

    companion(p, alter=split_transform)
    assert verify_walls(p, tmp_path)[0]["status"] == "verified"


@pytest.mark.parametrize(
    "cut",
    [
        "G0 X12.4 Y22.4",
        "G1 E-.05",
        "G1 X12.4 Y22.4 E0",
        "; WIPE_START\n; WIPE_END",
        "; FEATURE: Gap infill",
        "; FEATURE: Inner wall",
        "; stop printing object, unique label id: 17",
        "T1",
        "G1 X1 E1\nG1 X12.4 E1",
    ],
)
def test_interruptions_block_second_plate(tmp_path, cut):
    p = project(tmp_path, 2)
    (tmp_path / "plate_2.gcode").write_text(gcode(cut))
    companion(p)
    with pytest.raises(InterruptedWall, match=r"Plate 2, angle, layer 2.*inner wall"):
        verify_walls(p, tmp_path)


def test_missing_plate_is_not_a_pass(tmp_path):
    p = project(tmp_path, 2)
    file = tmp_path / "result.json"
    data = json.loads(file.read_text())
    data["sliced_plates"].pop()
    file.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="all project plates"):
        verify_walls(p, tmp_path)


def test_first_layer_seam_and_missing_last_layer(tmp_path):
    p = project(tmp_path)
    f = tmp_path / "plate_1.gcode"
    f.write_text(gcode("G1 E-1", 1))
    companion(p)
    with pytest.raises(InterruptedWall, match="layer 1"):
        verify_walls(p, tmp_path)
    f.write_text(gcode().rsplit("; CHANGE_LAYER", 1)[0])
    companion(p)
    with pytest.raises(ValueError, match="incomplete Studio layers"):
        verify_walls(p, tmp_path)


def test_missing_or_incorrect_label_and_absolute_extrusion(tmp_path):
    p = project(tmp_path)
    for text in [
        gcode().replace("17", "18"),
        gcode().replace("M83", "M82"),
        gcode().replace("; OBJECT_ID: 17", ""),
    ]:
        (tmp_path / "plate_1.gcode").write_text(text)
        companion(p)
        with pytest.raises(ValueError, match="label"):
            verify_walls(p, tmp_path)


def test_runs_do_not_link_labels():
    data = gcode("; start printing object, unique label id: 18\n; FEATURE: Inner wall")
    layer = list(layers(data.splitlines(), {"17", "18"}))[1]
    assert len(layer.runs["17"][-1][1]) == 2 and len(layer.runs["18"][0][1]) == 2


def test_rounded_rotated_and_separate_roots():
    # Two unequal arms. The first inside corner has a 1 mm fillet.
    loop = [0j, 12 + 0j, 12 + 10j, 9 + 10j]
    loop.extend(
        8 + 4j + complex(math.cos(t), -math.sin(t)) for t in (i * math.pi / 16 for i in range(9))
    )
    loop.extend([2 + 3j, 2 + 10j, 0 + 10j])
    for k in (0, 7):
        rotated = [p * 1j + 10 for p in (loop[k:] + loop[:k])]
        probes = list(automatic(rotated, 0.4))
        assert len(probes) == 2
        assert sorted(round(b.corner.imag, 2) for b in probes) == [2, 8.71]


def test_reverse_extrusion_and_duplicate_paths():
    bend = specified(2 + 0j, 0j, 2j, "left", 0.4)

    def path(d):
        return [3 - d * 1j, complex(-d, -d), -d + 3j]

    outer = ("Outer wall", path(0.2))
    assert continuous(bend, [outer, ("Inner wall", path(0.6)[::-1])], 0.4) is None
    assert "overlap" in continuous(bend, [outer, ("Inner wall", path(0.2))], 0.4)
    assert "inner" in continuous(bend, [outer, outer, ("Gap infill", path(0.6))], 0.4)
    assert "outer" in continuous(bend, [("Inner wall", path(0.6))], 0.4)


def test_wall_arcs_and_invalid_radius():
    points = list(arc((1, 0), (0, 1), {"I": -1}, False))
    assert points[-1] == (0, 1) and all(math.isclose(math.hypot(*p), 1) for p in points)
    with pytest.raises(ValueError):
        list(arc((1, 0), (0, 4), {"I": -1}, False))
