"""Live copy-based part construction. Bundled with core.py by lab.program."""

import base64
import json
import math
import struct
import uuid
from contextlib import contextmanager
from pathlib import Path

import bpy
from mathutils import Euler, Vector

if "run_request" not in globals():
    from .core import check, measure, new_object, object_id, prism, remove_object, snapshot


def feature_mesh(part):
    reports, shapes = snapshot([part])
    info = reports[part]
    if not info["triangles"] or any(info["issues"].values()) or info["volume_mm3"] <= 0:
        raise ValueError("Feature analysis requires closed, consistently wound geometry.")
    vertices, _, triangles = shapes[part]
    # Match bed.facets' layout without exporting, changing selection or calling Studio.
    data = bytearray(84 + 50 * len(triangles))
    struct.pack_into("<I", data, 80, len(triangles))
    for i, (a, b, c) in enumerate(triangles):
        struct.pack_into("<9f", data, 96 + 50 * i, *vertices[a], *vertices[b], *vertices[c])
    return {"part": info, "geometry": base64.b64encode(data).decode("ascii")}


def direction(axis):
    v = Vector((0, 0, 0))
    v["XYZ".index(axis[-1])] = -1 if axis.startswith("-") else 1
    return v


def frame(joint):
    z, x = direction(joint["axis"]), direction(joint["side"])
    return Vector(joint["origin_mm"]), x, z.cross(x), z


def extrusion(origin, x, y, z, outline, start, end):
    if end <= start:
        raise ValueError("Inverted extrusion.")
    area = sum(a * d - b * c for (a, b), (c, d) in zip(outline, [*outline[1:], outline[0]]))
    if abs(area) < 1e-8:
        raise ValueError("The outline must enclose an area.")
    vertices, faces = prism(outline if area > 0 else outline[::-1], start, end - start)
    return [tuple(origin + u * x + v * y + w * z) for w, u, v in vertices], faces


def profile_shape(spec):
    matrix = Euler(tuple(math.radians(a) for a in spec["rotation_deg"])).to_matrix()
    # Float32 sin/cos residuals on quarter turns produce sliver faces at a
    # coplanar joint. Keep exact cardinal input exact through the Boolean.
    if all(a % 90 == 0 for a in spec["rotation_deg"]):
        for row in matrix:
            row[:] = [round(c) for c in row]
    return extrusion(
        Vector(spec["origin_mm"]), *matrix.col, spec["outline_mm"], 0, spec["depth_mm"]
    )


def rectangle(left, right, bottom, top):
    return [(left, bottom), (right, bottom), (right, top), (left, top)]


def box(joint, left, right, bottom, top, start, end):
    return extrusion(*frame(joint), rectangle(left, right, bottom, top), start, end)


def snap_shape(joint, bend=0, embed=0):
    """Anchored bending approximation. The tip and hook move together."""
    origin, x, y, z = frame(joint)
    half = joint["width_mm"] / 2
    breadth = (joint["breadth_mm"] or joint["width_mm"]) / 2
    length = joint["depth_mm"]
    hook = joint["hook_mm"]
    root = [(half, -embed)] if embed else []
    left = [(-half, -embed)] if embed else []
    for i in range(9 if bend else 2):
        t = i / 8 if bend else i
        shift = bend * t * t * (3 - t) / 2
        root.append((half - shift, t * length * 0.7))
        left.append((-half - shift, t * length * 0.7))
    tip = [(half + hook - bend, length * 0.7), (half - bend, length), (-half - bend, length)]
    return extrusion(origin, x, z, -y, root + tip + left[::-1], -breadth, breadth)


def mating_shapes(joint):
    half = joint["width_mm"] / 2
    b = (joint["breadth_mm"] or joint["width_mm"]) / 2
    length, gap = joint["depth_mm"], joint["gap_mm"]
    embed = min(0.2, length / 4)
    if joint["kind"] == "snap":
        hook = joint["hook_mm"]
        pocket = box(joint, -half - hook - gap, half + gap, -b - gap, b + gap, -embed, length + gap)
        opening = box(
            joint,
            half,
            half + hook + gap + (joint["release_mm"] or 0),
            -b - gap,
            b + gap,
            0.7 * length - gap,
            length + gap,
        )
        return snap_shape(joint, embed=embed), [pocket, opening]

    def section(extra):
        if joint["kind"] == "peg":
            return [
                (
                    (half + extra) * math.cos(i * math.pi / 12),
                    (half + extra) * math.sin(i * math.pi / 12),
                )
                for i in range(24)
            ]
        return rectangle(-half - extra, half + extra, -b - extra, b + extra)

    return (
        extrusion(*frame(joint), section(0), -embed, length),
        [extrusion(*frame(joint), section(gap), -embed, length + gap)],
    )


@contextmanager
def scratch(shape):
    obj = new_object("_joint", bpy.context.scene.collection, *shape)
    try:
        yield obj
    finally:
        remove_object(obj)


def boolean(obj, shape, operation):
    """Keep the evaluated result; never apply a modifier on a source object."""
    with scratch(shape) as tool:
        modifier = obj.modifiers.new("Part construction", "BOOLEAN")
        try:
            modifier.operation = operation
            modifier.solver = "EXACT"
            modifier.object = tool
            graph = bpy.context.evaluated_depsgraph_get()
            result = bpy.data.meshes.new_from_object(obj.evaluated_get(graph))
        finally:
            obj.modifiers.remove(modifier)
    old = obj.data
    obj.data = result
    if not old.users:
        bpy.data.meshes.remove(old)
    if not result.polygons:
        raise ValueError("Cut removed a complete part or missed the requested solid.")


def build_pieces(group, pieces, shapes, blanks, cuts, joints):
    def add(key, shape):
        if key in pieces:
            raise ValueError("Use distinct piece names.")
        pieces[key] = new_object(group.name + "-" + key, group, *shape)

    for key, shape in shapes.items():
        add(key, shape[:2])
    for blank in blanks:
        obj_key = blank["name"]
        add(obj_key, profile_shape(blank["solid"]))
        for field, op in (("add", "UNION"), ("subtract", "DIFFERENCE")):
            for profile in blank[field]:
                boolean(pieces[obj_key], profile_shape(profile), op)
    for cut in cuts:
        if cut["source"] not in pieces:
            raise ValueError("Unknown cut source.")
        obj = pieces[cut["source"]]
        volume = profile_shape(cut["volume"])
        add(
            cut["name"],
            (
                [tuple(v.co) for v in obj.data.vertices],
                [tuple(f.vertices) for f in obj.data.polygons],
            ),
        )
        boolean(pieces[cut["name"]], volume, "INTERSECT")
        boolean(obj, volume, "DIFFERENCE")
        for trim in cut["trim_insert"]:
            boolean(pieces[cut["name"]], profile_shape(trim), "DIFFERENCE")
    for joint in joints:
        a, b = joint["male"], joint["female"]
        if not {a, b} <= pieces.keys() or (joint["keeper"] and joint["keeper"] not in pieces):
            raise ValueError("Specify the male, female and any keeper by input ID or piece name.")
        tab, sockets = mating_shapes(joint)
        # Require actual material on both sides of the specified interface.
        graph = bpy.context.evaluated_depsgraph_get()
        initial = [measure(pieces[k], graph)[0]["volume_mm3"] for k in (a, b)]
        boolean(pieces[a], tab, "UNION")
        for pocket in sockets:
            boolean(pieces[b], pocket, "DIFFERENCE")
        graph = bpy.context.evaluated_depsgraph_get()
        after = [measure(pieces[k], graph)[0]["volume_mm3"] for k in (a, b)]
        if after[0] <= initial[0] + 1e-6 or after[1] >= initial[1] - 1e-6:
            raise ValueError("Joint missed its mating faces. Inspect the location and direction.")


def make_parts(sources, blanks, cuts, joints, collection, recovery):
    if bpy.data.collections.get(collection):
        raise ValueError("Collection exists. Choose a fresh name.")
    reports, shapes = snapshot(list(sources)) if sources else ({}, {})
    for k, info in reports.items():
        if info["fingerprint"] != sources[k] or any(info["issues"].values()):
            raise ValueError("Stale or invalid source. Analyze the current geometry again.")
        if info["slide"]:
            raise ValueError("Keep generated slide pairs and their travel requirements intact.")
    key = uuid.uuid4().hex
    backup = Path(recovery) / ("before-parts-" + key + ".blend")
    if backup.exists() or "FINISHED" not in bpy.ops.wm.save_as_mainfile(
        filepath=str(backup), copy=True, check_existing=False
    ):
        raise ValueError("Recovery copy failed. No pieces created.")
    group = bpy.data.collections.new(collection)
    pieces = {}
    try:
        bpy.context.scene.collection.children.link(group)
        build_pieces(group, pieces, shapes, blanks, cuts, joints)
        ids = {name: object_id(o) for name, o in pieces.items()}
        recipe = json.dumps({"keys": list(ids), "joints": joints})
        graph = bpy.context.evaluated_depsgraph_get()
        for name, obj in pieces.items():
            obj["print_built"] = measure(obj, graph)[0]["fingerprint"]
            obj["print_kit"] = key
            obj["print_piece"] = name
            obj["print_recipe"] = recipe
        result = check(list(ids.values()))
        if not result["passed"]:
            bad = [p["name"] for p in result["parts"].values() if not p["passed"]]
            raise ValueError(f"Invalid or disconnected solids: {bad}. Adjust cut or mating faces.")
        return {
            "collection": group.name,
            "piece_ids": ids,
            "joints": joints,
            "recovery": backup.name,
            "parts": result["parts"],
        }
    except Exception:
        for obj in pieces.values():
            remove_object(obj)
        bpy.data.collections.remove(group)
        raise
