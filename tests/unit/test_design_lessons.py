"""Check the maker's worked choices and their isolated delivery without a chat."""

import re
import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from model_to_print_mcp.validation.bends import automatic, section_depth
from model_to_print_mcp.validation.orientation import section_review, spans

TESTS = Path(__file__).resolve().parents[1]
SKILL = TESTS.parent / "skills/model-to-print"


def decisions(lesson):
    """Use the documented designs as inputs to the existing section checks."""
    text = (SKILL / f"references/{lesson}.md").read_text(encoding="utf8")
    rows = [line.strip("|").split("|") for line in text.splitlines() if line.startswith("|")]
    choices = {}
    for condition, action, *dimensions in rows[2:]:
        values = " ".join(dimensions).replace("−", "-")
        numbers = re.findall(r"-?\d+\.?\d*", values)
        choices[condition.strip()] = action.strip(), tuple(map(float, numbers))
    return choices


def edges(points):
    return list(zip(points, points[1:] + points[:1]))


def test_fit_uses_the_faces_that_reach_the_mouth():
    choices = decisions("fit-datums")
    # Transverse Y against longitudinal X. An offset tongue with a wider foot.
    tongue = edges([(-8, 0), (8, 0), (8, 4), (7, 4), (7, 24), (-3, 24), (-3, 4), (-8, 4)])
    for mouth, expected in [(7, "Follow the guide faces"), (5, "Recess the mouth for the foot")]:
        action, limits = choices[f"Mouth at X = {mouth}"]
        assert action == expected
        # The two constant sections meet at X = 4. Both ends of travel bound the sweep.
        cuts = [spans(tongue, mouth - offset, True)[0] for offset in (0, 2)]
        assert limits == (min(a for a, b in cuts), max(b for a, b in cuts))
    for station in (8, 20):
        for offset in (0, 2):
            assert spans(tongue, station - offset, True) == [(-3, 7)]


def jaw_profile(left, right):
    points = [
        (left, 0), (8, 0), (8, 3), (6, 3), (6, 1), (right, 1),
        (0.6, 2), (0.6, 3), (0, 3), (0, 2), (left, 1),
    ]
    return edges(points)


def test_root_brace_preserves_the_occupied_side():
    choices = decisions("load-root")
    original = jaw_profile(0, 0.6)
    assert section_review(original, 5)["shoulders"][0]["root_widths_mm"] == [0.6, 2]
    outside, outer_limits = choices["Outside free, channel occupied"]
    inside, inner_limits = choices["Outside fixed, recess free below contact"]
    assert outside == "Extend the backing and brace outward"
    assert inside == "Taper inward into the recess"
    assert outer_limits[1] == 0.6 and inner_limits[0] == 0
    for limits in (outer_limits, inner_limits):
        profile = jaw_profile(*limits)
        (joint,) = section_review(profile, 5)["shoulders"]
        assert joint["root_widths_mm"] == [2, 2]
        assert spans(profile, 2, True) == spans(original, 2, True)


def bend_depths(x, y, left, bottom):
    corners = [(left, bottom), (16, bottom), (16, y), (x, y), (x, 12), (left, 12)]
    loop = [complex(a, b) for a, b in corners]
    (bend,) = automatic(loop, 0.4)
    before, _, after = bend.gates
    return [section_depth([loop], gate, bend.side) for gate in (before, after)]


def test_bend_keeps_material_on_both_legs():
    choices = decisions("bend-walls")
    assert bend_depths(0.72, 0.72, 0, 0) == pytest.approx([0.72, 0.72])
    shift, movable = choices["Relief movable"]
    extend, fixed = choices["Relief fixed, outside free"]
    assert shift == "Shift the relief away from the turn" and movable[2:] == (0, 0)
    assert extend == "Extend both outside edges" and fixed[:2] == (0.72, 0.72)
    for corners in (movable, fixed):
        assert bend_depths(*corners) == pytest.approx([3, 3])


@pytest.fixture
def worker_client(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(TESTS))
    import session_uat

    source = shutil.copytree(SKILL, tmp_path / "source")
    monkeypatch.setattr(session_uat, "SKILL", source / "SKILL.md")
    client = Mock(spec=session_uat.Client)
    client.worker = SimpleNamespace(root=tmp_path / "worker")
    client.worker.root.mkdir()
    client.project = tmp_path / "shared"
    client.project.mkdir()
    return session_uat, client


def test_worker_delivers_only_linked_lessons(worker_client):
    uat, client = worker_client
    (uat.SKILL.parent / "references/answers.md").write_text("excluded")
    directory = client.worker.root / "skills"
    copy = directory / "model-to-print"
    skill = {"name": "model-to-print", "enabled": True, "path": str(copy / "SKILL.md")}
    client.request.side_effect = [None, None, {"data": [{"skills": [skill]}]}]
    uat.Client.preflight(client, True)
    client.request.assert_any_call("skills/extraRoots/set", extraRoots=[str(directory)])
    entry = copy / "SKILL.md"
    assert entry.read_bytes() == uat.SKILL.read_bytes()
    links = re.findall(r"\[([^]]+)\]\((references/[^)]+)\)", entry.read_text(encoding="utf8"))
    assert {label for label, _ in links} == {"Fit v1", "Root v1", "Bend v1"}
    expected = {copy / relative for _, relative in links}
    assert {p for p in directory.rglob("*") if p.is_file()} == expected | {entry}
    hashes = uat.read(client.worker.root / "lesson-hashes.json")
    for label, relative in links:
        lesson = copy / relative
        assert lesson.read_text(encoding="utf8").startswith(f"# {label} ")
        assert hashes[lesson.name] == uat.digest(lesson) == uat.digest(uat.SKILL.parent / relative)
    assert not list(client.project.iterdir())


def test_missing_lesson_stops_only_the_enabled_worker(worker_client):
    uat, client = worker_client
    (uat.SKILL.parent / "references/load-root.md").unlink()
    client.request.side_effect = [None, None, {"data": [{"skills": []}]}]
    uat.Client.preflight(client, False)
    client.request.assert_any_call("skills/extraRoots/set", extraRoots=[])
    assert not (client.worker.root / "skills").exists()
    assert not (client.worker.root / "lesson-hashes.json").exists()
    client.request.reset_mock(side_effect=True)
    with pytest.raises(FileNotFoundError, match="load-root.md"):
        uat.Client.preflight(client, True)
    assert client.request.call_count == 1
