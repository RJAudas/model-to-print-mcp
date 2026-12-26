"""Exercise the evidence behind the maker guidance. Agent choices need separate UAT."""

import json
from pathlib import Path

import pytest
from test_policy import StandIn, job, run
from wall_case import companion, gcode, project

from model_to_print_mcp.validation.session import Session
from model_to_print_mcp.validation.slice import SliceError
from model_to_print_mcp.validation.walls import InterruptedWall, WallBend, verify_walls


def test_recovery_guidance_pairs_evidence_with_the_next_check():
    skill = Path(__file__).parents[2] / "skills/model-to-print/SKILL.md"
    recovery = skill.read_text(encoding="utf8").split("## Finish safely")[1].split("\n## ")[0]
    # Keep each action with its signal in the recovery table.
    for signal, terms in [
        ("first_blocked_mm", ("obstacle", "overlap_mm3", "revision")),
        ("Wall continuity interrupted", ("first-layer", "seam", "pose", "specified clearance")),
        ("Wall continuity unverified", ("inconclusive_mm", "marks", "missing evidence")),
        ("Invalid slice", ("stop", "stage", "code", "fresh matching slice")),
    ]:
        row = next((line for line in recovery.splitlines() if signal in line), "")
        assert row, f"Missing recovery guidance for {signal}"
        for term in terms:
            assert term in row.lower()
    assert "rejected poses and reasons" in recovery and "Never retry a rejected pose" in recovery
    assert "unrelated gaps" in recovery and "every fixed obstacle" in recovery


def test_same_first_layer_with_interrupted_unverified_and_invalid_results(tmp_path):
    part = project(tmp_path)
    (tmp_path / "plate_1.gcode").write_text(gcode("G1 E-1", affected=1))
    companion(part)
    # The reported XY locates the bend. The inner wall retracts at (12.4, 22.4).
    with pytest.raises(InterruptedWall) as broken:
        verify_walls(part, tmp_path)
    location = "Plate 1, angle, layer 1, Z 0.2 mm, plate XY (13.000, 23.000) mm"
    assert location in str(broken.value)
    assert "Wall continuity interrupted" in str(broken.value) and "inner wall" in str(broken.value)

    # A second, unsampled mark keeps the measured fault but rules out a seam-only retry.
    mark = WallBend(
        before=(4.2, 3), corner=(3, 3), after=(3, 4.2), material_side="left", z_range_mm=(0, 0.02)
    )
    with pytest.raises(SliceError) as mixed:
        verify_walls(part, tmp_path, {"angle": [mark]})
    assert location in str(mixed.value) and "Wall continuity interrupted" in str(mixed.value)
    assert "Wall continuity unverified (No layer sampled a requested bend)" in str(mixed.value)

    # The same G-code cannot justify either finding for a rejected slice.
    (tmp_path / "result.json").write_text(json.dumps({"return_code": -18}))
    with pytest.raises(SliceError) as invalid:
        verify_walls(part, tmp_path)
    assert str(invalid.value) == "Studio rejected the slice (code -18)."


class StopOnPath(StandIn):
    async def call(self, action, **kw):
        if action != "motion":
            return await super().call(action, **kw)
        samples = []
        for mm in range(-1, 4):
            base = None if self.fail_motion and mm == 0 else 0
            stop = {1: 0.5, 2: 2}.get(mm, 0) if self.fail_motion else 0
            samples.append({"mm": mm, "overlap_mm3": {"2": base, "3": stop}})
        return {
            "parts": self.parts,
            "samples": samples,
            "first_blocked_mm": 1 if self.fail_motion else None,
            "inconclusive_mm": [0] if self.fail_motion else [],
            "passed": not self.fail_motion,
        }


def test_stop_only_collision_survives_a_new_mesh_job_and_session(tmp_path, monkeypatch):
    monkeypatch.delenv("BLENDER_PRINT_STATE", raising=False)
    monkeypatch.setenv("MODEL_TO_PRINT_STATE", str(tmp_path))
    lab = StopOnPath()
    original = Session(lab)
    run(original.inspect())
    sweep = {
        "moving": "1",
        "fixed": ["2", "3"],
        "axis": "-X",
        "reverse_mm": 1,
        "travel_mm": 3,
        "step_mm": 1,
    }
    result = run(original.sample(job(original), **sweep))
    assert not result["passed"] and result["inconclusive_mm"] == [0]
    assert result["first_blocked_mm"] == 1
    by_offset = {s["mm"]: s["overlap_mm3"] for s in result["samples"]}
    assert by_offset[1] == {"2": 0, "3": 0.5}  # Neither the earlier unknown nor the later peak.
    assert by_offset[0] == {"2": None, "3": 0}
    assert by_offset[-1] == by_offset[3] == {"2": 0, "3": 0}

    lab.parts["3"]["fingerprint"] = "stop moved outside travel"
    lab.fail_motion = False
    fresh = Session(lab)
    run(fresh.inspect())
    key = job(fresh)  # Only 1 and 2 are exports. The fixed stop is still required.
    for change in (
        {"fixed": ["2"]},
        {"axis": "X"},
        {"reverse_mm": 0},
        {"travel_mm": 2},
        {"step_mm": 2},
    ):
        with pytest.raises(ValueError, match="Repeat the original motion"):
            run(fresh.sample(key, **(sweep | change)))
    recovered = run(fresh.sample(key, **sweep))
    assert recovered["passed"]
    assert [s["mm"] for s in recovered["samples"]] == [-1, 0, 1, 2, 3]
