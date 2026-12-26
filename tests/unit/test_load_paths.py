"""Worked load paths and the wall evidence needed before escalating a bridge trial."""

from functools import partial

import pytest
import wall_case
from bridge_case import CRITERIA, Studio, project

from model_to_print_mcp import bridge_trials
from model_to_print_mcp.bridge_trials import Review, assess
from model_to_print_mcp.slice_queue import slot
from model_to_print_mcp.validation.orientation import section_review

# Carriage end in YZ, relative to the opening, with a 0.25 mm horizontal gap per side.
CHANNEL = [
    (-7, 0),
    (-3.375, 0),
    (-5.375, 4),
    (5.375, 4),
    (3.375, 0),
    (7, 0),
    (7, 6.5),
    (-7, 6.5),
]


@pytest.mark.parametrize(
    "profile, length, contact, widths, joints, budgets",
    [
        (wall_case.PROFILE, 4, 75, [3], [12], [0.75]),
        (CHANNEL, 12, 56, [1.625, 1.625], [19.5, 19.5], [0.40625, 0.40625]),
    ],
)
def test_end_face_and_individual_roots(profile, length, contact, widths, joints, budgets):
    edges = list(zip(profile, profile[1:] + profile[:1]))
    section = section_review(edges, length)
    assert section["end_face_mm2"] == contact
    (shoulder,) = section["shoulders"]
    assert shoulder["root_widths_mm"] == widths
    assert shoulder["flat_joint_areas_mm2"] == joints
    assert shoulder["width_per_path_mm"] == budgets


@pytest.mark.parametrize(
    "wall, layer, move",
    [
        ("outer", 1, "G1 X12.8 Y22.8 E.2"),
        ("inner", 4, "G1 X12.4 Y22.4 E.2"),
    ],
)
def test_broken_turn_blocks_fourth_loop(tmp_path, monkeypatch, wall, layer, move):
    # Same 8 mm span and 5 mm limit as the successful four-loop trial in
    # test_bridge_trials. Interrupt just one wall on the selected part.
    monkeypatch.setattr(bridge_trials, "slot", partial(slot, root=tmp_path / "queue"))
    source = project(tmp_path / "source")
    destination = tmp_path / "selected"

    def cut(count, folder, result, files):
        path = folder / "plate_1.gcode"
        layers = path.read_text().split("; CHANGE_LAYER")
        assert layers[layer].count(move) == 1
        layers[layer] = layers[layer].replace(move, move + "\nG1 E-1")
        path.write_text("; CHANGE_LAYER".join(layers))

    studio = Studio(monkeypatch, [8], cut)
    report = assess(source, destination, Review(**CRITERIA))
    assert report["status"] == "maker_review"
    assert f"Plate 1, {CRITERIA['part']}, layer {layer}," in report["reason"]
    assert f"missing continuous {wall} wall" in report["reason"]
    assert studio.calls == [(3, 3, 3)]
    assert not destination.exists()
