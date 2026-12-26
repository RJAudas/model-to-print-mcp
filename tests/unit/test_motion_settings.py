"""Check saved per-object overrides against commands from the matching Studio plate."""

import asyncio
import json
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from wall_case import companion, gcode, project

from model_to_print_mcp.process import SETTINGS
from model_to_print_mcp.server import mcp
from model_to_print_mcp.standalone import check_slice
from model_to_print_mcp.validation.motion_settings import saved_value, wall_commands

SPEED = {"plate": 2, "part": "angle", "setting": "outer_wall_speed", "requested": 60}
ACCEL = {"plate": 2, "part": "angle", "setting": "outer_wall_acceleration", "requested": 4000}
CONFIG = "Metadata/model_settings.config"


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    """Both plates use label 17 and the same name. Only plate two has overrides."""
    monkeypatch.setenv("MODEL_TO_PRINT_INPUT", str(tmp_path))
    source = project(tmp_path, plates=2)
    with ZipFile(source) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    settings = json.loads(files[SETTINGS])
    settings.update(
        outer_wall_speed=["200", "500", "200"],
        outer_wall_acceleration=["7000"] * 3,
        inner_wall_speed="120",
        print_extruder_variant=[
            "Direct Drive Standard",
            "Direct Drive High Flow",
            "Direct Drive TPU",
        ],
        extruder_type=["Direct Drive"],
        nozzle_volume_type=["Standard"],
    )
    files[SETTINGS] = json.dumps(settings)
    config = ET.fromstring(files[CONFIG])
    cover = config.find("object[@id='2']")
    for row in (SPEED, ACCEL):
        ET.SubElement(cover, "metadata", key=row["setting"], value=str(row["requested"]))
    files[CONFIG] = ET.tostring(config)
    with ZipFile(source, "w") as archive:
        for name, payload in files.items():
            archive.writestr(name, payload)
    report = tmp_path / "result.json"
    data = json.loads(report.read_bytes())
    data["sliced_plates"].reverse()
    report.write_text(json.dumps(data))
    for plate, feed in [(1, 12000), (2, 3600)]:
        text = gcode().replace(
            "; FEATURE: Outer wall",
            f"G1 F84000\nM204 S25000\n; FEATURE: Outer wall\nG1 F{feed}\nM204 S7000",
        )
        text = text.replace(f"G1 F{feed}\nM204 S7000", "G1 F3000\nM204 S500", 1)
        text = text.replace("; FEATURE: Inner wall", "; FEATURE: Inner wall\nG1 F7200\nM204 S12000")
        (tmp_path / f"plate_{plate}.gcode").write_text("; outer_wall_acceleration = 4000\n" + text)
    companion(source)
    return tmp_path


def test_compare_verified_plates_through_mcp(inputs):
    def snapshot():
        return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in inputs.iterdir()}

    before = snapshot()
    request = {"project": "part.3mf", "slice_folder": "."}
    original = check_slice(**request)
    assert set(original) == {"wall_bends", "coverage"}
    request["motion_settings"] = [
        SPEED,
        ACCEL,
        dict(SPEED, plate=1, requested=200),
        dict(ACCEL, plate=1, requested=7000),
        dict(SPEED, setting="inner_wall_speed", requested=120),
    ]
    _, result = asyncio.run(mcp.call_tool("verify_slice", request))
    rows = result.pop("motion_settings")
    assert result == original
    assert snapshot() == before
    speed, accel, book_speed, book_accel, inner = rows
    assert all(row["saved_status"] == "match" for row in rows)
    assert [r["command_status"] for r in rows] == ["match", "different", "match", "match", "match"]
    assert speed["commanded_min"] == speed["commanded_max"] == speed["saved"] == 60
    assert speed["unit"] == "mm/s" and speed["global"] == book_speed["saved"] == 200
    assert accel["saved_source"] == "object" and book_accel["saved_source"] == "project"
    assert (accel["plate"], accel["part"], accel["setting"]) == (2, "angle", ACCEL["setting"])
    assert accel["requested"] == accel["saved"] == 4000 and accel["unit"] == "mm/s²"
    assert accel["global"] == accel["commanded_min"] == accel["commanded_max"] == 7000
    assert accel["matches_global_instead_of_override"]
    assert not book_accel["matches_global_instead_of_override"]
    first = accel["first_difference"]
    assert first["value"] == 7000 and first["layer"] == 2
    line = (inputs / "plate_2.gcode").read_text().splitlines()[first["line"] - 1]
    assert line == "G1 X10.2 Y20.2 E.2"
    assert inner["commanded_min"] == 120


def test_late_speed_change_and_unsaved_request_are_separate(inputs):
    path = inputs / "plate_2.gcode"
    path.write_text(path.read_text().replace("G1 Y26 E.2", "G1 Y26 E.2 F2700"))
    companion(inputs / "part.3mf")
    speed, accel = check_slice(
        "part.3mf", ".", motion_settings=[SPEED, dict(ACCEL, requested=7000)]
    )["motion_settings"]
    assert speed["saved_status"] == "match" and speed["command_status"] == "different"
    assert (speed["commanded_min"], speed["commanded_max"]) == (45, 60)
    assert speed["first_difference"]["value"] == 45
    assert accel["saved_status"] == "different" and accel["command_status"] == "match"


def test_unknown_values_cannot_match(inputs):
    path = inputs / "plate_2.gcode"
    before, marker, later = gcode().partition("; Z_HEIGHT: 0.4")
    path.write_text(before + marker + later.replace("G1 X25.8 E.2", "G1 X25.8 E.2 F3600", 1))
    companion(inputs / "part.3mf")
    speed, accel = check_slice(
        "part.3mf", ".", motion_settings=[SPEED, dict(ACCEL, setting="inner_wall_acceleration")]
    )["motion_settings"]
    assert speed["commanded_min"] == 60 and speed["unknown_moves"] == 1
    assert speed["command_status"] == "unknown"
    assert accel["saved"] is accel["commanded_max"] is None
    assert accel["saved_status"] == accel["command_status"] == "unknown"


@pytest.mark.parametrize("member", [SETTINGS, CONFIG, "repeated_key"])
def test_conflicting_saved_settings_cannot_match(inputs, member):
    source = inputs / "part.3mf"
    with ZipFile(source) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    with ZipFile(source, "w") as archive:
        if member == "repeated_key":
            files[SETTINGS] = b'{"outer_wall_speed":"70",' + files[SETTINGS][1:]
        for name, payload in files.items():
            if name == member:
                archive.writestr(name, payload.replace(b'"200"', b'"70"').replace(b'"60"', b'"70"'))
                with pytest.warns(UserWarning, match="Duplicate name"):
                    archive.writestr(name, payload)
            else:
                archive.writestr(name, payload)
    for path in inputs.iterdir():
        if path != source:
            path.touch()
    assert check_slice("part.3mf", ".")["wall_bends"]
    rows = [dict(SPEED, plate=1, requested=200), SPEED]
    if member == "repeated_key":
        book, cover = check_slice("part.3mf", ".", motion_settings=rows)["motion_settings"]
        assert book["saved_status"] == "unknown" and book["global"] is None
        assert cover["saved_status"] == "match" and cover["global"] is None
    else:
        with pytest.raises(ValueError, match="unique project and model settings"):
            check_slice("part.3mf", ".", motion_settings=rows)


def test_variant_without_unique_selection_is_unknown():
    assert saved_value(["200", "500", "200"], {}) is None
    variants = {
        "extruder_type": ["Direct Drive"],
        "nozzle_volume_type": ["High Flow"],
        "print_extruder_variant": ["Direct Drive Standard", "Direct Drive High Flow"],
    }
    assert saved_value(["200", "500"], variants) == 500
    assert saved_value("60", {}) == 60
    assert saved_value("100%", {}) is None


def test_modal_commands_across_objects_and_features():
    lines = """; CHANGE_LAYER
; CHANGE_LAYER
; start printing object, unique label id: 10
G1 X1 Y1 F600
M204 P4000 T9000
; FEATURE: Outer wall
G2 X3 I1 E.1
; WIPE_START
G1 X4 E.2
; WIPE_END
G1 E.2
G1 X4 E.2
; stop printing object
G1 X5 E.2
; OBJECT_ID: 22
G1 X6 E.2
; FEATURE: Inner wall
M204 T8000
G1 X7 E.2 F1200 ; F3600
G1 X8 E-.1
; CHANGE_LAYER
G1 X9 E.2"""
    assert list(wall_commands(lines.splitlines())) == [
        ("10", "Outer wall", 2, 7, 600, 4000),
        ("22", "Inner wall", 2, 19, 1200, 4000),
    ]


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [dict(SPEED, requested=True)],
        [dict(SPEED, requested=0)],
        [dict(SPEED, plate=0)],
        [dict(SPEED, setting="speed")],
        [dict(SPEED, requested=float("inf"))],
    ],
)
def test_invalid_motion_requests(rows):
    with pytest.raises(ToolError, match="motion_settings"):
        request = {"project": "a", "slice_folder": ".", "motion_settings": rows}
        asyncio.run(mcp.call_tool("verify_slice", request))


def test_refuse_unmatched_targets_and_mismatched_slice(inputs):
    for key in (dict(SPEED, plate=3), dict(SPEED, part="not here")):
        with pytest.raises(ValueError, match="Unknown motion target"):
            check_slice("part.3mf", ".", motion_settings=[key])
    with pytest.raises(ValueError, match="Duplicate motion setting"):
        check_slice("part.3mf", ".", motion_settings=[SPEED, SPEED])
    (inputs / "plate_1.gcode").write_text(gcode())
    with pytest.raises(ValueError, match="mismatched embedded G-code"):
        check_slice("part.3mf", ".", motion_settings=[SPEED])
