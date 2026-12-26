"""Ordered installation checks on temporary world-space geometry."""

import itertools
import json
import math
import time
from contextlib import ExitStack

from mathutils import Vector
from mathutils.bvhtree import BVHTree

if "run_request" not in globals():
    from .core import overlap, resolve, snapshot, temporary_solids
    from .parts import boolean, direction, frame, scratch, snap_shape


def passage_probe(trees, path):
    """Nearest surface along the requested centerline, including internal seams."""
    centers = list(map(Vector, path["centers_mm"]))
    closest = None
    count = 0
    for a, b in itertools.pairwise(centers):
        n = max(1, math.ceil((a - b).length / path["step_mm"]))
        if count + n + 1 > 4096:
            raise ValueError("Use at most 4096 passage samples.")
        for i in range(n + 1):
            center = a.lerp(b, i / n)
            count += 1
            for key, tree in trees.items():
                point, normal, _, distance = tree.find_nearest(center)
                if point is None:
                    raise ValueError("Uncertain passage geometry.")
                if (center - point).dot(normal) < 0:
                    distance = -distance
                if not closest or distance < closest["radius_mm"]:
                    closest = {"radius_mm": distance, "at_mm": list(center), "obstacle": key}
    margin = closest["radius_mm"] - path["diameter_mm"] / 2
    return dict(
        **closest,
        samples=count,
        radial_margin_mm=margin,
        passed=margin >= 0,
        scope="Sampled spherical envelope only. Check rolling and handling physically.",
    )


def joint_checks(joint, tree):
    origin, x, y, z = frame(joint)
    half = joint["width_mm"] / 2
    length = joint["depth_mm"]
    snap = joint["kind"] == "snap"
    breadth = half if joint["kind"] == "peg" else (joint["breadth_mm"] or 2 * half) / 2
    point = origin + z * length * 0.4
    gaps = {}
    for name, vector, width in (
        ("left", -x, half),
        ("right", x, half),
        ("bottom", -y, breadth),
        ("top", y, breadth),
    ):
        hit = tree.ray_cast(point, vector)[3]
        gaps[name] = None if hit is None else round(hit - width, 5)
    end = tree.ray_cast(point, z)[3]
    gaps["end"] = None if end is None else round(end - length * 0.6, 5)
    # A distant wall beyond an open or oversized pocket is not a mating face.
    target = {side: joint["gap_mm"] for side in gaps}
    if snap:
        target["left"] += joint["hook_mm"]
    passed = all(g is not None and g > 0 and abs(g - target[k]) <= 0.001 for k, g in gaps.items())
    report = {
        "kind": joint["kind"],
        "origin_mm": list(origin),
        "measured_gaps_mm": gaps,
        "nominal_gap_mm": joint["gap_mm"],
    }
    if snap:
        # The stem must clear the lip, while the hook extends behind it.
        lip = tree.ray_cast(origin + x * (half + joint["hook_mm"]) + z * (length * 0.7), -z)[3]
        right, left = gaps["right"], gaps["left"]
        engagement = None if right is None else joint["hook_mm"] - right
        passed = (
            passed
            and engagement > 0
            and left >= joint["hook_mm"]
            and lip is not None
            and 0 < lip < length * 0.7
        )
        report.update(
            engagement_mm=engagement,
            measured_lip_gap_mm=lip,
            modeled_tip_bend_mm=joint["hook_mm"],
            release_requested=bool(joint["release_mm"]),
        )
    return dict(report, passed=passed)


def metadata(parts, exports):
    """Resolve role names against live IDs, which may change after a reopen."""
    kits = {}
    definitions = {}
    for obj, key in zip(resolve(exports), exports):
        p = parts[key]
        kit = p["assembly"]
        if not kit:
            continue
        roles = kits.setdefault(kit, {})
        if p["piece"] in roles:
            raise ValueError("Ambiguous duplicate assembly piece.")
        roles[p["piece"]] = key
        recipe = json.loads(obj["print_recipe"])
        if definitions.setdefault(kit, recipe) != recipe:
            raise ValueError("Mismatched joint definitions.")
        if not p["as_built"] and any(
            p["piece"] in (j["male"], j["female"]) for j in recipe["joints"]
        ):
            raise ValueError(
                "Joint geometry changed. Rebuild from the revised sources before review."
            )
    joints = []
    for kit, roles in kits.items():
        if set(roles) != set(definitions[kit]["keys"]):
            raise ValueError("Include every part in the generated assembly.")
        for spec in definitions[kit]["joints"]:
            joint = dict(spec)
            for field in ("male", "female", "keeper"):
                if joint[field]:
                    joint[field] = roles[joint[field]]
            joints.append(joint)
    return joints


def installation_offsets(length, step, snaps):
    n = math.ceil(length / step)
    if n > 512:
        raise ValueError("Use a larger step to stay within 512 comparisons.")
    offsets = {max(0, length - i * step) for i in range(n)} | {0}
    for snap in snaps:
        depth = snap["depth_mm"]
        offsets.update((depth, depth * 0.85, depth * 0.7, snap["gap_mm"], snap["gap_mm"] / 2))
    return sorted(offsets, reverse=True)


def bend_at(joint, distance, releasing):
    if releasing:
        return joint["hook_mm"]
    depth = joint["depth_mm"]
    return joint["hook_mm"] * max(
        0, min(1, distance / joint["gap_mm"], (depth - distance) / (depth * 0.3))
    )


def clear(vol):
    return vol is not None and 0 <= vol <= 1e-4


def check_step(step, installed, parts, shapes, trees, objects, joints, test):
    key = step["part"]
    mover = objects[key]
    axis = direction(step["axis"])
    connections = [j for j in joints if j["male"] == key and j["female"] in installed]
    reverse = [j for j in joints if j["female"] == key and j["male"] in installed]
    issues = []
    for j in connections + reverse:
        if j["female"] == key:
            if j["kind"] in ("snap", "slide"):
                issues.append("Seat the socket before installing the snap or captured slide.")
            elif direction(j["axis"]) != -axis:
                issues.append("Move the socket towards the mating feature along its axis.")
        elif j["axis"] != step["axis"]:
            issues.append("Install the male piece along its joint axis.")
        if j["keeper"] and j["keeper"] in installed:
            issues.append("Install the keeper after the slide.")
    # Start fully outside the installed bounds. Do not let callers shorten the test.
    start = max(Vector(p).dot(axis) for p in parts[key]["bounds_mm"])
    entry = min(Vector(p).dot(axis) for k in installed for p in parts[k]["bounds_mm"])
    length = max(1, start - entry + 1)
    snaps = [j for j in connections if j["kind"] == "snap"]
    offsets = installation_offsets(length, step["step_mm"], snaps)
    # Separate the flexible volume for this step only. The real printed
    # mesh, including the relaxed hook, remains an obstacle thereafter.
    with temporary_solids({key: shapes[key]}) as copy:
        body = copy[key]
        for snap in snaps:
            boolean(body, snap_shape(snap), "DIFFERENCE")

        def sample(distance, release):
            body.location = -axis * distance
            volumes = {k: test(body, objects[k]) for k in installed}
            with ExitStack() as stack:
                tabs = []
                for i, snap in enumerate(snaps):
                    shape = snap_shape(snap, bend_at(snap, distance, release))
                    tab = stack.enter_context(scratch(shape))
                    tab.location = body.location.copy()
                    volumes[f"tab {i} / backing"] = test(tab, body)
                    for k in installed:
                        volumes[f"tab {i} / {k}"] = test(tab, objects[k])
                    for j, previous in enumerate(tabs):
                        volumes[f"tab {i} / tab {j}"] = test(tab, previous)
                    tabs.append(tab)
            return volumes

        def sweep(series, release=False):
            for i, d in enumerate(series):
                volumes = sample(d, release)
                blocked = {k: v for k, v in volumes.items() if not clear(v)}
                if blocked:
                    return {
                        "passed": False,
                        "first_blocked_mm": d,
                        "overlap_mm3": blocked,
                        "samples": i + 1,
                    }
            return {"passed": True, "samples": len(series)}

        insertion = sweep(offsets)
        result = {
            "part": key,
            "installed": installed.copy(),
            "axis": step["axis"],
            "step_mm": step["step_mm"],
            "start_mm": length,
            "insertion": insertion,
            "issues": issues,
        }
        if any(s["release_mm"] for s in snaps) and not all(s["release_mm"] for s in snaps):
            issues.append("All catches on a removable part need release access.")
        elif snaps and all(s["release_mm"] for s in snaps):
            # The reverse disassembly step follows removal of later pieces.
            for snap in snaps:
                o, x, _, z = frame(snap)
                p = o + z * snap["depth_mm"] * 0.85 + x * (snap["width_mm"] / 2 + snap["hook_mm"])
                if any(trees[k].ray_cast(p, x)[0] is not None for k in installed + [key]):
                    issues.append("The snap release port is obstructed.")
            result["withdrawal"] = sweep(offsets[::-1], True)
        if step.get("access"):
            result["access"] = passage_probe(
                {k: trees[k] for k in installed + [key]}, step["access"]
            )
    for joint in connections:
        if keeper := joint["keeper"]:
            # The keeper must obstruct an actual exit, not just be named.
            try:
                for d in reversed(offsets):
                    mover.location = -axis * d
                    volume = test(mover, objects[keeper])
                    if volume is not None and volume > 1e-4:
                        result["capture_at_mm"] = d
                        break
                else:
                    issues.append("Keeper did not capture the slide at sampled positions.")
            finally:
                mover.location = (0, 0, 0)
    result["passed"] = not issues and all(
        result[k]["passed"] for k in ("insertion", "withdrawal", "access") if k in result
    )
    return result


def check_installation(expected, exports, base, steps, fixed, passage):
    parts, shapes = snapshot(list(expected), expected)
    joints = metadata(parts, exports)
    trees = {k: BVHTree.FromPolygons(v, t, all_triangles=True) for k, (v, _, t) in shapes.items()}
    joint_reports = [
        dict(joint_checks(j, trees[j["female"]]), male=j["male"], female=j["female"])
        for j in joints
    ]
    installed = [*fixed, base]
    results = []
    comparisons = 0
    deadline = time.monotonic() + 50

    def test(a, b):
        nonlocal comparisons
        comparisons += 1
        if comparisons > 512 or time.monotonic() > deadline:
            raise ValueError("Assembly exceeded 512 comparisons or 50 seconds. No passing report.")
        return overlap(a, b)

    with temporary_solids(shapes) as objects:
        # Test the actual relaxed components, even if a temporary flex model is used later.
        seated = []
        for i, key in enumerate(exports):
            for other in [*fixed, *exports[:i]]:
                vol = test(objects[key], objects[other])
                if not clear(vol):
                    seated.append({"part": key, "obstacle": other, "overlap_mm3": vol})
        for step in steps:
            results.append(check_step(step, installed, parts, shapes, trees, objects, joints, test))
            installed.append(step["part"])
    path = passage_probe(trees, passage) if passage else None
    passed = not seated and all(r["passed"] for r in results + joint_reports)
    return {
        "parts": parts,
        "steps": results,
        "joints": joint_reports,
        "seated_conflicts": seated,
        "comparisons": comparisons,
        "passage": path,
        "passed": passed and (not path or path["passed"]),
        "scope": "Sampled geometry and assumed tab bend only. Check access separately where "
        "no probe was provided. Physical flex, retention, strength and wear untested.",
    }
