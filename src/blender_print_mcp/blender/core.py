"""This module runs in Blender, both interactively and during geometry tests."""
import base64
import hashlib
import json
import os
from pathlib import Path

import math
import time
import uuid
import struct
from contextlib import contextmanager

import bpy
import bmesh
from mathutils import Vector


def token(*fields):
    return hashlib.sha256(json.dumps(fields, allow_nan=False).encode()).hexdigest()[:32]


def identity():
    c = bpy.context
    s = c.scene
    units = s.unit_settings
    path = os.path.normcase(os.path.realpath(bpy.data.filepath)) if bpy.data.filepath else ""
    scene_key = token(path, s.name)
    target = token(scene_key, os.getpid(), s.session_uid, c.view_layer.name,
                   units.system, units.scale_length)
    return {"target_id": target, "scene_key": scene_key, "pid": os.getpid(),
            "file": path, "scene": s.name, "view_layer": c.view_layer.name,
            "mode": c.mode, "system": units.system, "scale": units.scale_length,
            "blender": bpy.app.version_string, "background": bpy.app.background}


def check_target(target):
    info = identity()
    if info["target_id"] != target:
        raise ValueError("Scene, instance or units changed. Inspect again.")
    if not info["file"] or not Path(info["file"]).is_file():
        raise ValueError("Save the Blender project before using print tools.")
    if info["system"] != "METRIC" or abs(info["scale"] - 0.001) > 1e-9:
        raise ValueError("Use a metric scene with one unit per mm (scale 0.001).")
    if info["mode"] != "OBJECT":
        raise ValueError("Switch to Object Mode.")
    return info


def object_id(obj):
    return str(obj.session_uid)


def inspect():
    info = identity()
    layer = bpy.context.view_layer
    objects = []
    for obj in layer.objects:
        factor = info["scale"] * 1000 if info["system"] == "METRIC" else None
        objects.append({"id": object_id(obj), "name": obj.name, "type": obj.type,
                        "selected": obj.select_get(view_layer=layer),
                        "dimensions_mm": world_dimensions(obj, factor) if factor else None})
    return dict(info, objects=objects, count=len(objects))


def run_request(encoded):
    try:
        action, args = json.loads(base64.b64decode(encoded))
        if action == "inspect":
            result = inspect()
        else:
            check_target(args.pop("target"))
            result = operations()[action](**args)
        return {"ok": True, "data": result}
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}


def world_dimensions(obj, factor):
    if obj.type != "MESH":
        return None
    points = [obj.matrix_world @ Vector(p) for p in obj.bound_box]
    return [round((max(axis)-min(axis))*factor, 6) for axis in zip(*points)]


def resolve(ids):
    objects = {object_id(o): o for o in bpy.context.view_layer.objects}
    if not ids or len(set(ids)) != len(ids) or not set(ids) <= objects.keys():
        raise ValueError("Missing, duplicate or replaced part. Inspect again.")
    chosen = [objects[i] for i in ids]
    for o in chosen:
        if o.type != 'MESH' or o.library or o.data.library or o.is_instancer or o.instance_type != "NONE":
            raise ValueError(f"{o.name}: choose a local mesh without instances.")
    return chosen


def components(bm):
    remaining = set(bm.verts)
    count = 0
    while remaining:
        count += 1
        queue = [remaining.pop()]
        while queue:
            v = queue.pop()
            for edge in v.link_edges:
                neighbor = edge.other_vert(v)
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    queue.append(neighbor)
    return count


def bounds(points):
    if not points:
        return [[0.0]*3, [0.0]*3]
    return [[fn(axis) for axis in zip(*points)] for fn in (min,max)]


def measure(obj, graph):
    """Inspect and snapshot exactly the evaluated world-space solid we will use."""
    evaluated = obj.evaluated_get(graph)
    mesh = evaluated.to_mesh()
    bm = bmesh.new()
    try:
        matrix = evaluated.matrix_world.copy()
        bm.from_mesh(mesh)
        bm.transform(matrix)
        bm.normal_update()
        vertices = [tuple(v.co) for v in bm.verts]
        faces = [tuple(f.vertices) for f in mesh.polygons]
        mesh.calc_loop_triangles()
        triangles = [tuple(t.vertices) for t in mesh.loop_triangles]
        if not all(math.isfinite(x) for v in vertices for x in v):
            raise ValueError("Non-finite coordinate.")
        lo, hi = bounds(vertices)
        volume = bm.calc_volume(signed=True) if bm.faces else 0
        issues = {
            "boundary_edges": sum(e.is_boundary for e in bm.edges),
            "non_manifold_edges": sum(not e.is_manifold for e in bm.edges),
            "inconsistent_edges": sum(e.is_manifold and not e.is_contiguous for e in bm.edges),
            "degenerate_faces": sum(f.calc_area() < 1e-9 for f in bm.faces),
            "tiny_edges": sum(e.calc_length() < 1e-7 for e in bm.edges),
        }
        count = components(bm)
        digest = token(vertices, faces, triangles, [tuple(row) for row in matrix])
        report = {"id":object_id(obj), "name":obj.name, "fingerprint":digest,
            "bounds_mm":[lo,hi], "dimensions_mm":[b-a for a,b in zip(lo,hi)],
            "volume_mm3":volume, "components":count, "issues":issues,
            "triangles":len(triangles), "slide":obj.get("print_slide_id", ""),
            "role":obj.get("print_slide_role",""),
            "passed":bool(triangles) and volume>1e-7 and count==1 and not any(issues.values())}
        return report,(vertices,faces,triangles)
    finally:
        bm.free()
        evaluated.to_mesh_clear()


def snapshot(ids, expected=None):
    objects=resolve(ids)
    graph=bpy.context.evaluated_depsgraph_get()
    parts={}
    shapes={}
    for obj in objects:
        key=object_id(obj)
        parts[key],shapes[key]=measure(obj, graph)
    if expected is not None:
        for key, prior in expected.items():
            if key not in parts or parts[key]["fingerprint"] != prior or not parts[key]["passed"]:
                raise ValueError("Stale or invalid part. Repeat mesh and required motion checks.")
    return parts,shapes


def check(ids):
    reports,_=snapshot(ids)
    return {"parts":reports, "passed":all(r["passed"] for r in reports.values()),
            "untested":["self-intersections","wall thickness","clearance","printed fit"]}


def operations():
    return {"check":check}

