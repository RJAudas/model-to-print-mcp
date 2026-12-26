"""Synthetic fit checks. The Blender suite independently measures real intersections."""

import json
from pathlib import Path

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from test_policy import StandIn, run

from model_to_print_mcp import fit, server
from model_to_print_mcp.evidence import current
from model_to_print_mcp.validation.session import Session


class Assembly(StandIn):
    target = "a" * 32
    obstruction = False
    capture = True
    corrupt = None

    def __init__(self):
        super().__init__()
        self.fail_motion = False
        self.parts["1"]["name"] = "</script><script>alert(1)</script>"
        self.mesh = {}
        for i, p in self.parts.items():
            y = (int(i) - 1) * 3
            p.update(bounds_mm=[[0, y, 0], [2, y + 2, 2]], dimensions_mm=[2] * 3, triangles=4)
            self.mesh[i] = (
                [(0, y, 0), (2, y, 0), (0, y + 2, 0), (0, y, 2)],
                [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)],
            )

    async def call(self, action, **kw):
        r = await super().call(action, **kw)
        if action == "inspect":
            return dict(r, target_id=self.target)
        if action != "motion" or "probes" not in kw:
            return r
        samples = {}
        for name, p in kw["probes"].items():
            rows = []
            for distance in p["offsets"]:
                obstacle = self.obstruction and name == "removal" and distance in (-1, -2)
                limit = {"side_positive": 0.15, "side_negative": 0.35, "lift": 0.30}.get(name)
                hit = limit is not None and distance > limit
                rows.append({"mm": distance, "overlap_mm3": {"2": int(hit), "3": int(obstacle)}})
            samples[name] = rows
        if self.corrupt:
            self.corrupt(samples)
        if self.capture and (data := current.get()):
            data.model(
                {
                    "moving": "1",
                    "axis": "X",
                    "mm": 2,
                    "offset": [2, 0, 0],
                    "blocked": [],
                    "uncertain": False,
                    "parts": self.mesh,
                }
            )
        return dict(r, probe_samples=samples)


@pytest.fixture
def assembly(monkeypatch, tmp_path):
    monkeypatch.delenv("BLENDER_PRINT_STATE", raising=False)
    monkeypatch.setenv("MODEL_TO_PRINT_STATE", str(tmp_path / "state"))
    service = Session(Assembly())
    run(service.inspect())
    monkeypatch.setattr(server, "session", lambda ctx: service)
    return service


def check(s):
    return run(s.check(s.scene["target_id"], ["1", "2"], review_required=True))["job_id"]


REQUEST = {"moving": "1", "fixed": ["2", "3"], "axis": "X", "travel_mm": 2, "step_mm": 1}


def review(job, **options):
    args = {"job_id": job, **REQUEST, "fit_review": options}
    return run(server.mcp.call_tool("sample_linear_motion", args)).structuredContent


def snapshot(result):
    html = Path(result["fit_review"]["page"]).read_text(encoding="utf8")
    assert "<script>alert" not in html and 'type="range"' in html
    return json.loads(html.split('id="snapshot">')[1].split("</script>")[0])


def test_cut_scrub_and_review_identity(assembly):
    tool = next(t for t in run(server.mcp.list_tools()) if t.name == "sample_linear_motion")
    assert "fit_review" in tool.inputSchema["properties"] and "scrubber" in tool.description
    key = check(assembly)
    plain = run(assembly.sample(key, **REQUEST))
    assert "fit_review" not in plain and "exit" not in assembly.entries()[0]["motion"]
    result = review(key, nominal_gap_mm=0.25)
    assert result["passed"] and result["samples"] == plain["samples"]
    assert result["review"]["revision"] != plain["review"]["revision"]
    report = result["fit_review"]
    assert report["section"]["station_mm"] == 1
    assert report["section"]["axes"] == ["Y", "Z"]
    assert report["section"]["spans_mm"]["1"] == [1, 1]  # Overall extents are 2 × 2
    assert report["nominal_gap_per_side_mm"] == 0.25 and "printed fit" in report["scope"]
    assert [s["mm"] for s in report["removal_samples"]] == [0, -1, -2, -3]
    assert report["insertion"]["from_mm"] == -3 and report["removal"]["from_mm"] == 0
    for direction, distance in (("side_positive", 0.15), ("side_negative", 0.35), ("lift", 0.3)):
        p = report["play"][direction]
        assert p["last_clear_mm"] == distance
        assert p["first_overlap_mm"] == pytest.approx(distance + 0.05)
    data = snapshot(result)
    assert data["names"]["1"] == assembly.lab.parts["1"]["name"]
    assert data["fit"]["fixed"] == ["2", "3"] and data["fit"]["moving"] == "1"
    assert data["review"] == result["review"] and data["job"] == key
    assert data["travel"] == result["samples"]
    assert len(data["outlines"]["1"][0]) == 3
    before = assembly.lab.calls.copy()
    history = assembly.evidence.find(result["evidence"]["id"]).structuredContent
    assert history["historical"] and history["evidence"]["fit_review_page"] == report["page"]
    assert assembly.lab.calls == before

    assembly.lab.parts["3"]["fingerprint"] = "new stop"
    later = review(key, section_mm=0.5)
    assert later["fit_review"]["section"]["spans_mm"]["1"] == [1.5, 1.5]
    assert later["fit_review"]["page"] != report["page"] and snapshot(result) == data
    with pytest.raises(ValueError, match="stale approval"):
        run(assembly.export(key, "old", approved_revision=data["review"]["revision"]))
    assembly.lab.target = "b" * 32
    run(assembly.inspect())
    other = check(assembly)
    assert snapshot(review(other))["review"]["target_id"] == "b" * 32
    with pytest.raises(ValueError, match="stale approval"):
        run(assembly.export(other, "wrong", approved_revision=later["review"]["revision"]))
    assert "stage" not in assembly.lab.calls


def test_exit_only_stop_blocks_review_and_plain_recheck(assembly):
    key = check(assembly)
    before = review(key)
    assembly.lab.obstruction = True
    result = review(key)
    report = result["fit_review"]
    assert not result["passed"] and result["first_blocked_mm"] is None
    assert report["removal"]["first_blocked_mm"] == -1
    assert report["insertion"]["first_blocked_mm"] == -2
    assert not snapshot(result)["review"]["revision"]
    assert "review" not in result and "revision" not in result["evidence"]
    with pytest.raises(ValueError, match="motion check"):
        run(assembly.export(key, "stale", approved_revision=before["review"]["revision"]))
    other = Session(assembly.lab)
    run(other.inspect())
    new_key = check(other)
    for change in (None, fit.FitReview(exit_side="forward"), fit.FitReview(exit_step_mm=2)):
        with pytest.raises(ValueError, match="exit_side"):
            run(other.sample(new_key, **REQUEST, fit_review=change))
    with pytest.raises(ValueError, match="motion check"):
        run(other.export(new_key, "bypass"))
    assembly.lab.obstruction = False
    passed = run(other.sample(new_key, **REQUEST, fit_review=fit.FitReview()))
    assert passed["review"]["revision"] != before["review"]["revision"]
    assert passed["fit_review"]["page"] is None


def test_fit_budget_and_signed_axes(assembly):
    options = fit.FitReview(probe_limit_mm=0.12, exit_step_mm=0.75)
    req = dict(REQUEST, axis="-Z")
    # 243 primary + four exit + three times three play samples, against two parts.
    probes = fit.plan(options, req, assembly.lab.parts, 243)
    assert probes["lift"]["axis"] == "Y"
    assert probes["side_negative"] == {"axis": "-X", "offsets": [0.05, 0.10, 0.12]}
    assert probes["removal"] == {"axis": "-Z", "offsets": [-0.75, -1.5, -2.25, -3]}
    with pytest.raises(ValueError, match="512"):
        fit.plan(options, req, assembly.lab.parts, 244)
    with pytest.raises(ValueError, match="perpendicular"):
        fit.plan(fit.FitReview(lift_axis="Z"), req, assembly.lab.parts, 3)
    key = check(assembly)
    with pytest.raises(ToolError, match="512"):
        review(key, probe_limit_mm=10000, probe_step_mm=0.001)
    assert "motion" not in assembly.lab.calls
    assert "exit" not in assembly.entries()[0]["motion"]
    assert review(key)["passed"]


def test_reverse_axis_and_nonexported_stop_define_exit(assembly):
    assembly.lab.parts["3"]["bounds_mm"] = [[-8, 6, 0], [7, 8, 2]]
    req = dict(REQUEST, axis="-X")
    for side, end in (("forward", 11), ("reverse", -8)):
        options = fit.FitReview(exit_side=side, lift_axis="Y", exit_step_mm=3)
        probes = fit.plan(options, req, assembly.lab.parts, 3)
        assert probes["removal"]["offsets"][-1] == end
        assert probes["side_positive"]["axis"] == "Z"
        assert probes["lift"]["axis"] == "Y"


def test_blocked_zero_has_no_play_or_approval(assembly, monkeypatch):
    key = check(assembly)
    prior = assembly.lab.call

    async def interference(action, **kw):
        reply = await prior(action, **kw)
        if action == "motion":
            reply["samples"][0]["overlap_mm3"]["2"] = 1
            reply.update(passed=False, first_blocked_mm=0)
        return reply

    monkeypatch.setattr(assembly.lab, "call", interference)
    result = review(key)
    assert not result["passed"] and "review" not in result
    assert all(
        p["last_clear_mm"] is None and p["first_overlap_mm"] == 0
        for p in result["fit_review"]["play"].values()
    )


@pytest.mark.parametrize(
    "damage",
    [
        lambda rows: rows.pop("lift"),
        lambda rows: rows["removal"].pop(),
        lambda rows: rows["side_positive"][0].update(mm=0.04),
        lambda rows: rows["lift"][0]["overlap_mm3"].pop("3"),
        lambda rows: rows["side_negative"][0]["overlap_mm3"].update({"2": float("nan")}),
    ],
)
def test_incomplete_probe_invalidates_prior_pass(assembly, damage):
    key = check(assembly)
    assert review(key)["passed"]
    assembly.lab.corrupt = damage
    failure = run(
        server.mcp.call_tool(
            "sample_linear_motion",
            {
                "job_id": key,
                **REQUEST,
                "fit_review": {},
            },
        )
    )
    assert failure.isError and "fit probe" in failure.structuredContent["error"]
    assert "review" not in failure.structuredContent
    assert not assembly.job(key)["motion"]


def test_limit_unknown_and_unavailable_display(assembly):
    key = check(assembly)
    report = review(key, probe_limit_mm=0.1, section_mm=50)["fit_review"]
    assert report["nominal_gap_per_side_mm"] is None
    assert all(
        p["limit_reached"] and p["first_overlap_mm"] is None for p in report["play"].values()
    )
    assert not report["page"] and "unavailable" in report
    assembly.lab.capture = False
    assembly.lab.corrupt = lambda rows: rows["lift"][1]["overlap_mm3"].update({"3": None})
    failed = review(key)
    lift = failed["fit_review"]["play"]["lift"]
    assert not failed["passed"] and "review" not in failed
    assert lift["last_clear_mm"] == 0.05 and lift["inconclusive_mm"] == [0.1]
    assert not failed["fit_review"]["page"]
