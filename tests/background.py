"""Run in background Blender with factory startup, never in a working file."""

import base64
import json
import os
import sys
import tempfile
from pathlib import Path

import bpy

assert bpy.app.background and not bpy.data.filepath
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fit_allowances import check_fit_allowances
from print_parts import check_parts

from model_to_print_mcp.blender import core


def run(action, **kwargs):
    encoded = base64.b64encode(json.dumps((action, kwargs)).encode())
    reply = core.run_request(encoded)
    assert reply["ok"], reply
    return reply["data"]


def rejects(action, **kwargs):
    try:
        run(action, **kwargs)
    except AssertionError as exc:
        assert "'ok': False" in str(exc), str(exc)
        return
    raise AssertionError("Expected refusal: " + action)


def cube(name, xyz, dims):
    bpy.ops.mesh.primitive_cube_add(size=1, location=xyz)
    ob = bpy.context.object
    ob.name = name
    ob.dimensions = dims
    bpy.context.view_layer.update()
    return ob


def bracket(target):
    part = cube("Bracket", (40, 12, 20), (20, 12, 4))
    key = core.object_id(part)
    a = run("check", target=target, ids=[key])
    assert a["passed"] and a["parts"][key]["dimensions_mm"] == [20, 12, 4]
    part.name = "Still the same"
    cube("Ignore me", (90, 90, 90), (1, 1, 1))
    assert run("check", target=target, ids=[key])["parts"][key]["name"] == part.name
    old = {key: a["parts"][key]["fingerprint"]}
    mod = part.modifiers.new("Bevel", "BEVEL")
    mod.width = 0.05
    try:
        core.snapshot([key], old)
    except ValueError:
        pass
    else:
        raise AssertionError("same bounds modifier edit missed")
    part.modifiers.remove(mod)
    parent = bpy.data.objects.new("Parent", None)
    bpy.context.scene.collection.objects.link(parent)
    part.parent = parent
    parent.location.x = 3
    assert run("check", target=target, ids=[key])["parts"][key]["fingerprint"] != old[key]
    import bmesh

    bm = bmesh.new()
    bm.from_mesh(part.data)
    bm.faces.remove(next(iter(bm.faces)))
    bm.to_mesh(part.data)
    bm.free()
    bad = run("check", target=target, ids=[key])
    assert not bad["passed"] and bad["parts"][key]["issues"]["boundary_edges"] == 4
    bpy.data.objects.remove(part, do_unlink=True)
    cube("Still the same", (40, 12, 20), (20, 12, 4))
    rejects("check", target=target, ids=[key])
    s = bpy.context.scene
    s.unit_settings.scale_length = 1
    rejects("check", target=target, ids=[key])
    s.unit_settings.scale_length = 0.001
    bpy.context.window.scene = bpy.data.scenes.new("Wrong")
    rejects("check", target=target, ids=[key])
    bpy.context.window.scene = s
    print("PASS existing, changed, missing face, replaced, units, scene")


def sweep(target, moving, fixed, **motion):
    ids = [moving, *fixed]
    report = run("check", target=target, ids=ids)
    assert report["passed"], report
    expected = {i: p["fingerprint"] for i, p in report["parts"].items()}
    kwargs = {
        "target": target,
        "moving": moving,
        "fixed": fixed,
        "axis": "X",
        "travel_mm": 16,
        "step_mm": 1,
        "expected": expected,
        **motion,
    }
    start = run("inspect")
    r = run("motion", **kwargs)
    assert run("inspect") == start
    if not motion:
        assert len(r["samples"]) == 17
    return r


def fit_probes(target, cap, rail, full):
    # Break symmetry without changing the design allowance. At +0.10 Y the
    # two flank offsets are 0.15 and 0.35. The 1:2 slope gives 0.30 lift.
    carriage = core.resolve([cap])[0]
    carriage.location.y = 0.10
    stop = cube("Exit only", (-2.5, 5.5, 4), (1, 1, 1))
    probe = {
        "removal": {"axis": "X", "offsets": list(range(-1, -20, -1))},
        "side_positive": {"axis": "Y", "offsets": [0.14, 0.16]},
        "side_negative": {"axis": "-Y", "offsets": [0.34, 0.36]},
        "lift": {"axis": "Z", "offsets": [0.29, 0.31]},
    }
    key = core.object_id(stop)
    try:
        test = sweep(target, cap, [rail, key], **full, probes=probe, capture=True)
        assert test["passed"] and len(test["samples"]) == 27  # Primary travel only
        measured = test["probe_samples"]
        for name in ("side_positive", "side_negative", "lift"):
            a, b = [s["overlap_mm3"][rail] for s in measured[name]]
            assert a <= 1e-4 < b, (name, a, b)
        blocks = [s["mm"] for s in measured["removal"] if s["overlap_mm3"][key] > 1e-4]
        assert blocks == list(range(-8, -18, -1)), blocks
        assert set(test["_view"]["parts"]) == {cap, rail, key}
    finally:
        core.remove_object(stop)
        carriage.location.y = 0
        bpy.context.view_layer.update()
    print("PASS shifted slide, independent play probes and exit-only stop")


def slide(target, temp):
    args = {
        "target": target,
        "rail_mm": 36,
        "carriage_mm": 10,
        "gap_mm": 0.25,
        "collection": "Slide",
        "recovery": temp,
    }
    r = run("create", **args)
    assert "milestones" not in r
    assert (Path(temp) / r["recovery"]).exists()
    assert Path(bpy.data.filepath).name == "fixture.blend"
    rejects("create", **args)
    rail, cap = r["rail_id"], r["carriage_id"]
    assert r["parts"][rail]["dimensions_mm"] == [36, 16, 6]
    assert r["parts"][cap]["dimensions_mm"] == [10, 14, 6.5]
    clean = sweep(target, cap, [rail])
    assert clean["passed"], clean
    check_fit_allowances(rail, cap)
    full = r["full_travel"]
    assert full == {"axis": "X", "reverse_mm": 5, "travel_mm": 21}
    fit_probes(target, cap, rail, full)
    both = sweep(target, cap, [rail], **full, step_mm=0.25)
    assert both["passed"] and both["peak_mm3"] == 0
    assert [s["mm"] for s in both["samples"]] == [i / 4 for i in range(-20, 85)]
    assert both["parts"] == clean["parts"]
    partial = sweep(target, cap, [rail], **full, step_mm=4)
    assert [s["mm"] for s in partial["samples"]] == [-5, -4, 0, 4, 8, 12, 16, 20, 21]
    decimal = sweep(target, cap, [rail], reverse_mm=2.1, travel_mm=151.2, step_mm=0.3)
    assert [s["mm"] for s in decimal["samples"]] == [i * 3 / 10 for i in range(-7, 505)]
    rejects(
        "motion",
        target=target,
        moving=cap,
        fixed=[rail],
        expected={i: p["fingerprint"] for i, p in clean["parts"].items()},
        **full,
        step_mm=0.05,
    )
    out = Path(temp) / "pair"
    out.mkdir()
    before = run("inspect")
    expected = {i: p["fingerprint"] for i, p in clean["parts"].items()}
    run("stage", target=target, ids=[rail, cap], expected=expected, directory=str(out))
    assert run("inspect") == before
    from model_to_print_mcp.validation.orientation import orient
    from model_to_print_mcp.validation.stl import verify

    for i in (rail, cap):
        assert verify(out / f"part-{i}.stl", clean["parts"][i])["triangles"] == 28
    for i, dims, area, widths in (
        (rail, [16, 6, 36], 64, [6]),
        (cap, [14, 6.5, 10], 56, [1.625, 1.625]),
    ):
        result = orient(out / f"part-{i}.stl", clean["parts"][i], None)
        assert result["dimensions_mm"] == dims
        orientation = result["orientation"]
        assert orientation["end_face_mm2"] == area and orientation["bed_face"] == "-X"
        assert orientation["shoulders"][0]["root_widths_mm"] == widths
        assert orientation["shoulders"][0]["flat_joint_areas_mm2"] == [w * dims[2] for w in widths]
    assert run("inspect") == before and sweep(target, cap, [rail])["passed"]
    carriage = core.resolve([cap])[0]
    carriage["print_slide_role"] = "rail"
    stale = Path(temp) / "stale"
    stale.mkdir()
    rejects("stage", target=target, ids=[rail, cap], expected=expected, directory=str(stale))
    assert not list(stale.iterdir())
    assert run("check", target=target, ids=[cap])["parts"][cap]["fingerprint"] != expected[cap]
    carriage["print_slide_role"] = "carriage"
    stop = core.object_id(cube("Stop", (18.5, 5.5, 4), (1, 1, 1)))
    bad = sweep(target, cap, [rail, stop])
    assert not bad["passed"] and bad["first_blocked_mm"] == 4, bad
    for i, step in enumerate(bad["samples"]):
        assert abs(step["overlap_mm3"][stop] - int(4 <= i <= 13)) < 1e-4
        assert step["overlap_mm3"][rail] < 1e-4
    blocked = sweep(target, cap, [rail, stop], **full)
    assert blocked["first_blocked_mm"] == 4 and not blocked["passed"]
    core.resolve([stop])[0].location.x = 1.5
    assert sweep(target, cap, [rail, stop])["passed"]
    reverse = sweep(target, cap, [rail, stop], **full)
    assert reverse["first_blocked_mm"] == -5 and not reverse["passed"]
    for length in (15, 15.0005, 50):
        pair = run("create", **dict(args, rail_mm=length, collection=f"Slide{length}"))
        plan = pair["full_travel"]
        test = sweep(target, pair["carriage_id"], [pair["rail_id"]], **plan)
        sign = 1 if plan["axis"] == "X" else -1
        positions = [sign * s["mm"] for s in test["samples"]]
        assert test["passed"] and positions.count(0) == 1
        assert min(positions) == -5
        assert max(positions) == pair["parts"][pair["rail_id"]]["dimensions_mm"][0] - 15
    print("PASS generated, 17 samples, contacts, obstruction, cleanup")


def lid(target):
    # Independent existing parts: a hollow open box and a flat sliding cover.
    verts = [
        (x, y, z)
        for z, a in [(0, 10), (6, 10), (6, 9), (1, 9)]
        for x, y in [(-a, -a), (a, -a), (a, a), (-a, a)]
    ]
    faces = [(3, 2, 1, 0), (12, 13, 14, 15)]
    for base in (0, 4, 8):
        for i in range(4):
            a = base + i
            b = base + (i + 1) % 4
            faces.append((a, b, b + 4, a + 4))
    data = bpy.data.meshes.new("Existing")
    data.from_pydata(verts, [], faces)
    box = bpy.data.objects.new("Box", data)
    bpy.context.collection.objects.link(box)
    top = cube("Lid", (0, 0, 7), (20, 20, 1))
    stop = cube("Lid stop", (13.5, 0, 7), (1, 1, 2))
    fixed = [core.object_id(box), core.object_id(stop)]
    assert sweep(target, core.object_id(top), fixed)["first_blocked_mm"] == 4
    stop.location.x = 80
    assert sweep(target, core.object_id(top), fixed)["passed"]
    probes = {
        "removal": {"axis": "-X", "offsets": [10, 20, 21]},
        "side_positive": {"axis": "Y", "offsets": [1]},
        "side_negative": {"axis": "-Y", "offsets": [1]},
        "lift": {"axis": "Z", "offsets": [1]},
    }
    test = sweep(target, core.object_id(top), fixed, probes=probes)
    assert all(
        v == 0
        for series in test["probe_samples"].values()
        for s in series
        for v in s["overlap_mm3"].values()
    )
    print("PASS existing box, sliding lid, moved stop")


def switch_project(target, temp):
    # Save As preserves even the session IDs and evaluated geometry. The file
    # must still be part of the binding on both write paths.
    part = core.object_id(bpy.data.objects["Lid"])
    expected = {part: run("check", target=target, ids=[part])["parts"][part]["fingerprint"]}
    other = Path(temp) / "other.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(other))
    before = run("inspect")
    assert before["target_id"] != target and before["scene"] == "SlideDemo"
    assert run("check", target=before["target_id"], ids=[part])["passed"]
    out = Path(temp) / "wrong-project"
    out.mkdir()
    rejects("stage", target=target, ids=[part], expected=expected, directory=str(out))
    rejects(
        "create",
        target=target,
        rail_mm=36,
        carriage_mm=10,
        gap_mm=0.25,
        collection="Wrong",
        recovery=str(out),
    )
    assert not list(out.iterdir()) and run("inspect") == before
    print("PASS same parts and scene in another file, no redirected write")


def main():
    from poses import check_poses, reopen_pose

    if sys.argv[-1] == "--reopen-pose":
        reopen_pose(run, Path(os.environ["MTP_TEST_POSE"]))
        return
    scene = bpy.context.scene
    scene.name = "SlideDemo"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.001
    with tempfile.TemporaryDirectory() as temp:
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(temp) / "fixture.blend"))
        target = run("inspect")["target_id"]
        bracket(target)
        slide(target, temp)
        lid(target)
        check_parts(run, rejects, target, temp)
        switch_project(target, temp)
        if folder := os.environ.get("MTP_TEST_WATCH"):
            from watch_preview import build

            build(Path(folder), cube, run, sweep)
        check_poses(run, rejects, temp, cube, os.environ.get("MTP_TEST_POSE"))


if __name__ == "__main__":
    main()
