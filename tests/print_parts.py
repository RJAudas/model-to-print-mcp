"""Offline Blender regressions. All fixtures are synthetic and disposable."""

from pathlib import Path

import bpy

from model_to_print_mcp.blender import core
from model_to_print_mcp.blender.parts import boolean, profile_shape
from model_to_print_mcp.validation.features import analyze
from model_to_print_mcp.validation.supports import targets


def block(x, y, z, dx, dy, dz):
    return {
        "origin_mm": [x, y, z],
        "rotation_deg": [0, 0, 0],
        "depth_mm": dz,
        "outline_mm": [[0, 0], [dx, 0], [dx, dy], [0, dy]],
    }


def blank(name, *dims):
    return {"name": name, "solid": block(*dims), "add": [], "subtract": []}


def install(run, target, r, order, **kwargs):
    ids = r["piece_ids"]
    return run(
        "check_installation",
        target=target,
        exports=list(ids.values()),
        expected={k: v["fingerprint"] for k, v in r["parts"].items()},
        base=ids[order[0]],
        steps=[{"part": ids[key], "axis": "-Z", "step_mm": 2} for key in order[1:]],
        fixed=[],
        passage=kwargs.get("passage"),
    )


def check_tower(run, rejects, target, temp):
    model = core.new_object(
        "Mesh", bpy.context.scene.collection, *profile_shape(block(-12, -12, 0, 24, 24, 26))
    )
    boolean(model, profile_shape(block(-10, -10, -1, 20, 20, 28)), "DIFFERENCE")
    # A flat underside spans the chamber. The top slopes toward the exit.
    ramp = {
        "origin_mm": [0, 3, 12],
        "rotation_deg": [90, 0, 0],
        "depth_mm": 6,
        "outline_mm": [[-11, 0], [11, 0], [11, 1.5], [-11, 3.5]],
    }
    boolean(model, profile_shape(ramp), "UNION")
    for x in (-11, 6):
        boolean(model, profile_shape(block(x, -3, 8, 5, 6, 5)), "UNION")
    key = core.object_id(model)
    # Round-trip a triangulated solid, then work exclusively on the live import.
    source = Path(temp) / "source"
    source.mkdir()
    original = run("check", target=target, ids=[key])["parts"][key]
    assert original["passed"], original
    run(
        "stage",
        target=target,
        ids=[key],
        expected={key: original["fingerprint"]},
        directory=str(source),
    )
    core.remove_object(model)
    bpy.ops.wm.stl_import(filepath=str(source / f"part-{key}.stl"), use_scene_unit=False)
    key = core.object_id(bpy.context.object)
    before = run("inspect")
    data = run("feature_mesh", target=target, part=key)
    review = analyze(data["part"], data["geometry"], 0.2)
    assert set(review["poses"]) == {"X", "-X", "Y", "-Y", "Z", "-Z"}
    region = review["poses"]["Z"]["regions"][0]
    assert region["kind"] == "possible_bridge" and region["spans"][0]["length_mm"] == 12, region
    assert region["support_access"] == "restricted", region
    assert before == run("inspect")
    params = {
        "target": target,
        "collection": "Separated",
        "recovery": temp,
        "blanks": [],
        "joints": [
            {
                "kind": "peg",
                "male": "Ramp",
                "female": key,
                "origin_mm": [x, 0, 12],
                "axis": "-Z",
                "side": "X",
                "width_mm": 2,
                "breadth_mm": None,
                "depth_mm": 2,
                "gap_mm": 0.2,
                "hook_mm": None,
                "release_mm": None,
                "keeper": None,
            }
            for x in (-8, 8)
        ],
        "cuts": [
            {
                "source": key,
                "name": "Ramp",
                "volume": block(-10, -4, 12, 20, 8, 4),
                "trim_insert": [block(-11, -4, 11, 1.2, 8, 5), block(9.8, -4, 11, 2, 8, 5)],
            }
        ],
    }
    fp = data["part"]["fingerprint"]
    rejects("make_parts", sources={key: "wrong"}, **params)
    assert before == run("inspect")
    result = run("make_parts", sources={key: fp}, **params)
    assert (Path(temp) / result["recovery"]).exists()
    assert run("check", target=target, ids=[key])["parts"][key]["fingerprint"] == fp
    assert abs(result["parts"][result["piece_ids"]["Ramp"]]["dimensions_mm"][0] - 19.6) < 0.001
    body = run("feature_mesh", target=target, part=result["piece_ids"][key])
    upright = analyze(body["part"], body["geometry"], 0.2)["poses"]["Z"]
    assert all(r["kind"] != "possible_bridge" for r in upright["regions"]), upright
    for y, expected in [(6, True), (0, False)]:
        passage = {"diameter_mm": 4, "step_mm": 1, "centers_mm": [[0, y, 30], [0, y, 0]]}
        checked = install(run, target, result, [key, "Ramp"], passage=passage)
        assert checked["passed"] is expected, checked
        assert len(checked["joints"]) == 2 and all(j["passed"] for j in checked["joints"])
    print("PASS fused bridge, access, bounded cut, stale source, unchanged original and dice path")


def check_joints(run, rejects, target, temp):
    for kind in ("peg", "seat", "slide", "snap"):
        snap = kind == "snap"
        joint = {
            "kind": kind,
            "male": "Insert",
            "female": "Base",
            "width_mm": 2,
            "breadth_mm": 3,
            "axis": "-Z",
            "side": "X",
            "depth_mm": 8,
            "gap_mm": 0.25,
            "origin_mm": [0, 0, 10],
            "keeper": "Roof" if kind == "slide" else None,
            "hook_mm": 0.7 if snap else None,
            "release_mm": 12 if snap else None,
        }
        pieces = [blank("Base", -8, -8, 0, 16, 16, 10), blank("Insert", -4, -4, 10, 8, 8, 3)]
        order = ["Base", "Insert"]
        if kind == "slide":
            pieces.append(blank("Roof", -6, -6, 13.5, 12, 12, 1))
            order.append("Roof")
        params = {
            "target": target,
            "collection": kind,
            "recovery": temp,
            "blanks": pieces,
            "sources": {},
            "cuts": [],
            "joints": [joint],
        }
        r = run("make_parts", **params)
        assert all(p["passed"] and p["as_built"] for p in r["parts"].values())
        checked = install(run, target, r, order)
        assert checked["passed"], checked
        assert checked["joints"][0]["measured_gaps_mm"]["right"] == 0.25, checked
        if snap:
            assert checked["steps"][0]["withdrawal"]["passed"]
            assert abs(checked["joints"][0]["engagement_mm"] - 0.45) < 1e-4
            blocked = run(
                "make_parts", **dict(params, collection="Blind", joints=[dict(joint, release_mm=1)])
            )
            release = install(run, target, blocked, order)
            assert not release["passed"] and "release port" in release["steps"][0]["issues"][0]
        if kind == "slide":
            assert "capture_at_mm" in checked["steps"][0]
            bad = install(run, target, r, ["Base", "Roof", "Insert"])
            assert not bad["passed"] and not bad["steps"][-1]["insertion"]["passed"]
        print("PASS", kind, "placement and installation")
    before = run("inspect")
    bad = dict(params, collection="Miss", joints=[dict(joint, origin_mm=[90, 0, 10])])
    rejects("make_parts", **bad)
    assert before == run("inspect") and not bpy.data.collections.get("Miss")


def check_starts(run, target):
    model = core.new_object(
        "Hanging", bpy.context.scene.collection, *profile_shape(block(0, 0, 0, 3, 6, 14))
    )
    boolean(model, profile_shape(block(2, 0, 11, 13, 6, 3)), "UNION")
    boolean(model, profile_shape(block(12, 0, 6, 3, 6, 6)), "UNION")
    data = run("feature_mesh", target=target, part=core.object_id(model))
    review = analyze(data["part"], data["geometry"], 0.2)
    poses = review["poses"]
    assert any(r["kind"] == "unsupported_start" for r in poses["Z"]["regions"]), poses
    assert not poses["Y"]["regions"]
    print("PASS unsupported start and clean rotated one-piece pose")


def check_sloped_support(run, target):
    # z = 10 + 0.5*x above the single automatic sample at (0, 0).
    ramp = {
        "origin_mm": [0, 2, 0],
        "rotation_deg": [90, 0, 0],
        "depth_mm": 4,
        "outline_mm": [[-4, 0], [-2, 0], [-2, 9], [2, 11], [2, 14], [-4, 14]],
    }
    model = core.new_object("Ramp", bpy.context.scene.collection, *profile_shape(ramp))
    key = core.object_id(model)
    data = run("feature_mesh", target=target, part=key)
    plan = targets(data["part"], data["geometry"], "Z", [], 0.2, 10)
    result = run(
        "model_supports",
        target=target,
        expected={key: data["part"]["fingerprint"]},
        plans={key: plan},
    )
    (post,) = result["plans"][key]["posts"]
    assert post["half_width_mm"] == 1 and post["remove_toward"] == "X"
    assert abs(post["target_z_mm"] - 9.88) < 1e-5
    (obj,) = core.resolve([post["id"]])
    vertices = [v.co for v in obj.data.vertices]
    assert abs(max(v.z for v in vertices) - 9.86) < 1e-5
    assert all(v.z < 10 + 0.5 * v.x for v in vertices)
    assert max(v.z for v in vertices if abs(v.x) > 0.9) < 9.5
    print("PASS sloped roof with a fitted breakaway tip and clear shoulders")


def check_parts(run, rejects, target, temp):
    check_starts(run, target)
    check_sloped_support(run, target)
    check_tower(run, rejects, target, temp)
    check_joints(run, rejects, target, temp)
