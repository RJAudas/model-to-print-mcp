"""Check the maker's review policy and the server boundary it relies on."""

from pathlib import Path

import pytest
from test_policy import StandIn, run

from model_to_print_mcp.validation.session import Session


def test_design_review_is_the_default_before_any_slice():
    skill = Path(__file__).parents[2] / "skills/model-to-print/SKILL.md"
    text = skill.read_text(encoding="utf8")
    paragraphs = [" ".join(p.split()) for p in text.split("\n\n")]

    # Keep each instruction with the condition that triggers it. UAT checks agent behavior.
    def together(*terms):
        assert any(all(term in p for term in terms) for p in paragraphs), terms

    together("printing by default", "another purpose", "review before slicing")
    together("`review_required=true`", "new print designs", "revisions", "reconnecting")
    together("approve slicing", "`export_stl`", "background", "before approval")
    together("requests changes", "mesh", "motion", "Return to review")
    together("`review.revision` as `approved_revision`", "never authorizes printing")
    together("`studio_project.path`", "editable 3MF", "Arachne", "wall checks")


def test_approval_cannot_cross_between_two_checked_designs(tmp_path, monkeypatch):
    # A replacement collection can leave both jobs live on the same Blender target.
    for key in ("STATE", "OUTPUT", "STUDIO", "PROFILES"):
        monkeypatch.delenv("BLENDER_PRINT_" + key, raising=False)
        monkeypatch.setenv("MODEL_TO_PRINT_" + key, str(tmp_path / key))
    lab = StandIn()
    lab.fail_motion = False
    session = Session(lab)
    run(session.inspect())

    def reviewed_pair(moving, fixed):
        mesh = run(session.check("test", [moving, fixed], review_required=True))
        job = mesh["job_id"]
        sweep = run(
            session.sample(job, moving=moving, fixed=[fixed], axis="X", travel_mm=2, step_mm=1)
        )
        assert sweep["passed"] and sweep["review"]["review_required"]
        return job, sweep["review"]["revision"]

    original, first = reviewed_pair("1", "2")
    # Model a part added after the initial three-object inspection.
    lab.parts["4"] = dict(lab.parts["2"], id="4", name="Item 4", fingerprint="v4")
    revised, latest = reviewed_pair("3", "4")
    for job, approval in ((revised, None), (revised, first), (original, latest)):
        with pytest.raises(ValueError, match="Missing or stale approval"):
            run(session.export(job, "slide", approved_revision=approval))
    assert "stage" not in lab.calls
    assert not (tmp_path / "OUTPUT").exists()
