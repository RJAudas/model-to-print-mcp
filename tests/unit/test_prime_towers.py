"""Plate-local Studio wipe towers and independent wall evidence."""

import json
from zipfile import ZipFile

import pytest
from wall_case import companion, gcode, project

from model_to_print_mcp.standalone import check_slice
from model_to_print_mcp.studio import validate_slice
from model_to_print_mcp.studio_run import stage_errors
from model_to_print_mcp.validation.placement import UnverifiedPlacement, footprints
from model_to_print_mcp.validation.slice import SliceError
from model_to_print_mcp.validation.walls import InterruptedWall, verify_walls

MARK = {"before": [4.2, 3], "corner": [3, 3], "after": [3, 4.2], "material_side": "left"}
FIRST = dict(MARK, z_range_mm=[0, 0.2])
TOWER = {"id": 1000, "name": "wipe_tower", "bbox": [29, 20, 35, 32]}


def with_tower(source, plate=1, *, tower=TOWER, first=False, studio=False):
    def add(files):
        key = f"Metadata/plate_{plate}.json"
        data = json.loads(files[key])
        rows = data["bbox_objects"]
        rows.insert(0 if first else len(rows), tower)
        files[key] = json.dumps(data)

    companion(source, alter=add, studio=studio)


def test_existing_and_managed_slices_use_local_tower_on_its_own_plate(tmp_path, monkeypatch):
    source = project(tmp_path, plates=2, studio=True)
    result = tmp_path / "result.json"
    data = json.loads(result.read_bytes())
    data["sliced_plates"].reverse()
    result.write_text(json.dumps(data))
    with_tower(source, 2, first=True, studio=True)
    marks = {"part-2.stl": [FIRST, MARK]}
    records = [
        {"path": f"part-{i}.stl", "triangles": 12, "dimensions_mm": [16, 12, 0.8]} for i in (1, 2)
    ]
    before = {f: f.read_bytes() for f in tmp_path.iterdir()}
    monkeypatch.setenv("MODEL_TO_PRINT_INPUT", str(tmp_path))
    reports = check_slice(source.name, ".", marks)["wall_bends"]
    assert reports == verify_walls(
        source,
        tmp_path,
        marks,
        archive_path=tmp_path / "slice.3mf",
        validate=lambda plates: validate_slice(tmp_path, records, plates),
    )
    assert [r["part"] for r in reports] == ["part-1.stl", "part-2.stl"]
    plain, marked = reports
    assert "prime_tower" not in plain
    assert marked["plate"] == 2 and marked["status"] == "verified"
    assert marked["prime_tower"] == {"bbox_mm": TOWER["bbox"], "clearance_mm": 3}
    assert marked["locations"] == [{"plate_xy_mm": [13, 23], "first_layer": 1, "last_layer": 4}]
    assert marked["automatic_status"] == "verified" and marked["automatic_checks"] == 4
    assert marked["requested_checks"] == 5
    assert marked["requested_results"] == [
        {"mark": 1, "status": "verified", "checks": 1, "first_layer": 1, "last_layer": 1},
        {"mark": 2, "status": "verified", "checks": 4, "first_layer": 1, "last_layer": 4},
    ]
    assert before == {f: f.read_bytes() for f in tmp_path.iterdir()}


def test_clearance_to_each_printable_rectangle_and_named_printable(tmp_path):
    source = project(tmp_path)
    plate = {"id": 1, "objects": [{"name": "angle"}, {"name": "second"}]}
    rows = [
        {"name": "angle", "bbox": [10, 20, 26, 32]},
        TOWER,
        {"name": "second", "bbox": [38, 36, 48, 50]},
    ]

    def read():
        companion(
            source,
            alter=lambda files: files.update(
                {"Metadata/plate_1.json": json.dumps({"bbox_objects": rows})}
            ),
        )
        with ZipFile(tmp_path / "slice.3mf") as archive:
            return footprints(archive, plate)

    evidence = read()
    assert set(evidence.parts) == {"angle", "second"}
    gaps = evidence.clearances(plate)
    assert gaps["angle"]["clearance_mm"] == 3
    assert gaps["second"]["clearance_mm"] == 5
    rows[2]["bbox"] = [34, 31, 48, 50]
    with pytest.raises(UnverifiedPlacement, match="Plate 1, second.*prime tower"):
        read().clearances(plate)
    rows.pop()
    plate["objects"][1]["name"] = "wipe_tower"
    evidence = read()
    assert evidence.parts["wipe_tower"] == TOWER["bbox"] and not evidence.clearances(plate)


def test_clearance_cannot_select_between_matching_archives(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_TO_PRINT_INPUT", str(tmp_path))
    source = project(tmp_path, plates=2)
    with_tower(source, 2, tower=dict(TOWER, bbox=[24, 29, 40, 36]))
    (tmp_path / "slice.3mf").rename(tmp_path / "overlap.3mf")
    clear = dict(TOWER, bbox=[30, 29, 40, 36])
    with_tower(source, 2, tower=clear)
    with pytest.raises(UnverifiedPlacement, match="Multiple sliced 3MFs"):
        check_slice(source.name, ".")

    # Only the clear archive now contains the current G-code.
    with (tmp_path / "plate_2.gcode").open("a") as stream:
        stream.write("\n; fresh")
    with_tower(source, 2, tower=clear)
    reports = check_slice(source.name, ".")["wall_bends"]
    assert reports[1]["prime_tower"]["clearance_mm"] == 4


@pytest.mark.parametrize(
    "box", [None, [1, 2, 3], [4, 1, 4, 2], [False, 0, 3, 3], [0, 1, 2, float("inf")]]
)
def test_invalid_tower_is_not_ignored(tmp_path, box):
    source = project(tmp_path)
    with_tower(source, tower=dict(TOWER, bbox=box))
    with pytest.raises(UnverifiedPlacement, match="Invalid prime tower"):
        verify_walls(source, tmp_path)


@pytest.mark.parametrize("fault", ["duplicate", "unknown", "missing", "label", "archive"])
def test_extra_tower_does_not_relax_identity_checks(tmp_path, fault):
    source = project(tmp_path)
    path = tmp_path / "plate_1.gcode"
    if fault == "label":
        path.write_text(gcode().replace("ID: 17", "ID: 1000"))

    def alter(files):
        key = "Metadata/plate_1.json"
        rows = json.loads(files[key])["bbox_objects"]
        if fault == "missing":
            rows.clear()
        rows.append(TOWER)
        if fault == "duplicate":
            rows.append(TOWER)
        if fault == "unknown":
            rows.append(dict(TOWER, name="wipe_tower_2"))
        files[key] = json.dumps({"bbox_objects": rows})

    companion(source, alter=alter)
    if fault == "archive":
        path.write_text(gcode() + "\n; another slice")
    with pytest.raises(UnverifiedPlacement):
        verify_walls(source, tmp_path)


@pytest.mark.parametrize("left", [25, 26])
def test_contact_or_overlap_precedes_any_wall_retry(tmp_path, monkeypatch, left):
    monkeypatch.setenv("MODEL_TO_PRINT_STATE", str(tmp_path / "state"))
    source = project(tmp_path, plates=2)
    (tmp_path / "plate_1.gcode").write_text(gcode("G1 E-1"))
    with_tower(source, 2, tower=dict(TOWER, bbox=[left, 20, 35, 32]))
    with (
        pytest.raises(UnverifiedPlacement, match="Plate 2, angle.*prime tower") as error,
        stage_errors(tmp_path, "reopen", [{"path": "angle"}]),
    ):
        verify_walls(source, tmp_path, {"angle": [FIRST]})
    assert "mark 1" not in str(error.value) and str(tmp_path) not in str(error.value)


def test_passing_marks_survive_an_automatic_interruption_and_mixed_refusal(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_TO_PRINT_STATE", str(tmp_path / "state"))
    source = project(tmp_path, plates=2)
    (tmp_path / "plate_2.gcode").write_text(gcode("G1 E-1"))
    with_tower(source, 2)
    with pytest.raises(InterruptedWall) as error:
        verify_walls(source, tmp_path, {"angle": [FIRST]})
    message = str(error.value)
    assert "Plate 1, angle. mark 1 verified (layer 1), automatic verified (4 checks)" in message
    assert (
        "Plate 2, angle. prime tower footprint clearance 3 mm, mark 1 verified (layer 1)" in message
    )
    assert "automatic interrupted (4 checks)" in message
    assert "Plate 2, angle, layer 2, Z 0.4 mm, plate XY (13.000, 23.000) mm, automatic" in message

    unsampled = dict(MARK, z_range_mm=[0, 0.01])
    with pytest.raises(SliceError) as error, stage_errors(tmp_path, "reopen", []):
        verify_walls(source, tmp_path, {"angle": [FIRST, MARK, unsampled]})
    message = str(error.value)
    assert "mark 1 verified (layer 1), mark 2 interrupted (layers 1-4)" in message
    assert "mark 3 unverified (no samples)" in message and "No layer sampled" in message
    assert "automatic interrupted" in message and str(tmp_path) not in message


def test_bad_mark_does_not_obscure_automatic_and_sibling_results(tmp_path):
    source = project(tmp_path)
    with_tower(source)
    # Move into the open quadrant, clear of both legs of the L.
    off_section = dict(MARK, corner=[3.04, 3.04])
    with pytest.raises(SliceError) as error:
        verify_walls(source, tmp_path, {"angle": [MARK, off_section]})
    message = str(error.value)
    assert "mark 1 verified (layers 1-4), mark 2 unverified (layers 1-4)" in message
    assert "automatic verified (4 checks)" in message
    assert "mark 2. Wall continuity unverified (mark does not match this solid section)" in message
