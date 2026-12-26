"""Public input and revision policy. Real geometry is exercised in background Blender."""

from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError
from test_policy import StandIn, run

from model_to_print_mcp.parts import Joint
from model_to_print_mcp.validation.session import Session


class AssemblyLab(StandIn):
    def __init__(self):
        super().__init__()
        self.parts["1"]["assembly"] = "kit"
        self.blocked = False
        self.last_stage = None

    async def call(self, action, **kw):
        if action == "check_installation":
            self.calls.append(action)
            return {
                "parts": {k: self.parts[k].copy() for k in kw["expected"]},
                "passed": not self.blocked,
                "steps": [{"part": s["part"], "passed": not self.blocked} for s in kw["steps"]],
                "seated_conflicts": [],
                "joints": [],
                "passage": None,
            }
        if action == "stage":
            self.last_stage = kw
            raise ValueError("Reached private staging.")
        return await super().call(action, **kw)


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_TO_PRINT_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("MODEL_TO_PRINT_OUTPUT", str(tmp_path / "out"))
    instance = Session(AssemblyLab())
    run(instance.inspect())
    instance.features = AsyncMock(
        return_value={k: {"build_axis": "Z", "poses": {"Z": {"regions": []}}} for k in ("1", "2")}
    )
    return instance


def assembly(s, job):
    return run(
        s.assembly(job, "1", [{"part": "2", "axis": "-Z", "step_mm": 1}], ["3"], {}, None, 0.2)
    )


def test_permission_precedes_live_changes(service):
    with pytest.raises(ValueError, match="Ask before"):
        run(service.make_parts("test", {"1": "v1"}, [], [], [], "Copies", False))
    assert service.lab.calls == ["inspect"]
    assert not (service.state / "recovery").exists()


def test_review_covers_order_pose_and_external_obstacles(service):
    checked = run(service.check("test", ["1", "2"]))
    job = checked["job_id"]
    assert checked["assembly_required"] and checked["review"]["review_required"]
    with pytest.raises(ValueError, match="check_assembly"):
        run(service.export(job, "parts", approved_revision=checked["review"]["revision"]))
    first = assembly(service, job)
    final = assembly(service, job)
    revision = final["review"]["revision"]
    assert final["review"]["assembly"]["fixed"] == ["3"]
    assert final["review"]["assembly"]["build_axes"] == {"1": "Z", "2": "Z"}
    for stale in (None, first["review"]["revision"]):
        with pytest.raises(ValueError, match="approval"):
            run(service.export(job, "parts", approved_revision=stale))
    with pytest.raises(ValueError, match="pose changed"):
        run(service.export(job, "parts", approved_revision=revision, build_axes={"2": "X"}))
    assert service.lab.last_stage is None
    with pytest.raises(ValueError, match="private staging"):
        run(service.export(job, "parts", approved_revision=revision))
    assert service.lab.last_stage["expected"] == {"1": "v1", "2": "v2", "3": "v3"}
    assert service.lab.last_stage["ids"] == ["1", "2"]


def test_failed_or_incomplete_installation_retires_approval(service):
    job = run(service.check("test", ["1", "2"]))["job_id"]
    approved = assembly(service, job)["review"]["revision"]
    service.lab.blocked = True
    blocked = assembly(service, job)
    assert not blocked["passed"] and "review" not in blocked
    with pytest.raises(ValueError, match="check_assembly"):
        run(service.export(job, "parts", approved_revision=approved))
    with pytest.raises(ValueError, match="exactly once"):
        run(service.assembly(job, "1", [], [], {}, None, 0.2))
    service.lab.parts["2"]["fingerprint"] = "later"
    with pytest.raises(ValueError, match="Changed"):
        assembly(service, job)
    assert service.lab.last_stage is None


def test_slide_travel_does_not_replace_assembly_or_vice_versa(service):
    job = run(service.check("test", ["1", "2"]))["job_id"]
    motion = {"moving": "2", "fixed": ["1"], "axis": "X", "travel_mm": 2, "step_mm": 1}
    assert not run(service.sample(job, **motion))["passed"]
    approved = assembly(service, job)["review"]["revision"]
    with pytest.raises(ValueError, match="motion check"):
        run(service.export(job, "parts", approved_revision=approved))
    service.lab.fail_motion = False
    updated = run(service.sample(job, **motion))["review"]
    assert updated["assembly"]["fixed"] == ["3"] and updated["revision"] != approved
    with pytest.raises(ValueError, match="approval"):
        run(service.export(job, "parts", approved_revision=approved))


@pytest.mark.parametrize(
    "invalid",
    [
        {"hook_mm": 0.1},
        {"side": "-Z"},
        {"female": "tab"},
        {"hook_mm": None},
        {"kind": "slide", "keeper": None},
        {"kind": "slide", "keeper": "tab"},
    ],
)
def test_reject_inconsistent_joint_definitions(invalid):
    spec = {
        "kind": "snap",
        "male": "tab",
        "female": "body",
        "width_mm": 2,
        "depth_mm": 10,
        "origin_mm": (0, 0, 0),
        "axis": "Z",
        "side": "X",
        "gap_mm": 0.2,
        "hook_mm": 0.8,
    }
    with pytest.raises(ValidationError):
        Joint.model_validate(spec | invalid)
