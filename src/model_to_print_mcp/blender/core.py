"""This module runs in Blender, both interactively and during geometry tests."""

import base64
import hashlib
import json
import math
import os
import struct
import time
import uuid
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector


def token(*fields):
    return hashlib.sha256(json.dumps(fields, allow_nan=False).encode()).hexdigest()[:32]


def identity():
    c = bpy.context
    s = c.scene
    units = s.unit_settings
    path = os.path.normcase(os.path.realpath(bpy.data.filepath)) if bpy.data.filepath else ""
    scene_key = token(path, s.name)
    target = token(
        scene_key, os.getpid(), s.session_uid, c.view_layer.name, units.system, units.scale_length
    )
    return {
        "target_id": target,
        "scene_key": scene_key,
        "pid": os.getpid(),
        "file": path,
        "scene": s.name,
        "view_layer": c.view_layer.name,
        "mode": c.mode,
        "system": units.system,
        "scale": units.scale_length,
        "blender": bpy.app.version_string,
        "background": bpy.app.background,
    }


def check_target(target, *, allow_pose=False):
    info = identity()
    if info["target_id"] != target:
        raise ValueError("Scene, instance or units changed. Inspect again.")
    if not info["file"] or not Path(info["file"]).is_file():
        raise ValueError("Save the Blender project before using print tools.")
    if info["system"] != "METRIC" or abs(info["scale"] - 0.001) > 1e-9:
        raise ValueError("Use a metric scene with one unit per mm (scale 0.001).")
    if info["mode"] != "OBJECT" and not (allow_pose and info["mode"] == "POSE"):
        raise ValueError("Switch to Object Mode.")
    return info


def object_id(obj):
    return str(obj.session_uid)


def inspect():
    info = identity()
    layer = bpy.context.view_layer
    graph = bpy.context.evaluated_depsgraph_get()
    objects = []
    for obj in layer.objects:
        factor = info["scale"] * 1000 if info["system"] == "METRIC" else None
        objects.append(
            {
                "id": object_id(obj),
                "name": obj.name,
                "type": obj.type,
                "selected": obj.select_get(view_layer=layer),
                "pose_rig": obj.get("mtp_rig", "") if obj.type == "ARMATURE" else "",
                "armature_id": object_id(arm) if (arm := obj.find_armature()) else None,
                "dimensions_mm": world_dimensions(obj.evaluated_get(graph), factor)
                if factor
                else None,
                "slide": obj.get("print_slide_id", ""),
                "role": obj.get("print_slide_role", ""),
                "assembly": obj.get("print_kit", ""),
                "piece": obj.get("print_piece", ""),
                "temporary_support_for": obj.get("print_support_for", ""),
            }
        )
    return dict(info, objects=objects, count=len(objects))


def run_request(encoded):
    try:
        action, args = json.loads(base64.b64decode(encoded))
        if action == "inspect":
            result = inspect()
        else:
            check_target(args.pop("target"), allow_pose=action in ("inspect_pose", "pose_model"))
            result = operations()[action](**args)
        return {"ok": True, "data": result}
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}


def world_dimensions(obj, factor):
    if obj.type != "MESH":
        return None
    if not obj.data.vertices:
        return None
    matrix = obj.matrix_world
    lo, hi = bounds([matrix @ v.co for v in obj.data.vertices])
    return [round((b - a) * factor, 5) for a, b in zip(lo, hi)]


def resolve(ids):
    bpy.context.view_layer.update()
    objects = {object_id(o): o for o in bpy.context.view_layer.objects}
    if not ids or len(set(ids)) != len(ids) or not set(ids) <= objects.keys():
        raise ValueError("Missing, duplicate or replaced part. Inspect again.")
    chosen = [objects[i] for i in ids]
    for o in chosen:
        if (
            o.type != "MESH"
            or o.library
            or o.data.library
            or o.is_instancer
            or o.instance_type != "NONE"
        ):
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
        return [[0.0] * 3, [0.0] * 3]
    return [[fn(axis) for axis in zip(*points)] for fn in (min, max)]


def measure(obj, graph, *, face_slots=None):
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
        slide = obj.get("print_slide_id", "")
        role = obj.get("print_slide_role", "")
        digest = token(vertices, faces, triangles, [tuple(row) for row in matrix], slide, role)
        kit = obj.get("print_kit", "")
        piece = obj.get("print_piece", "")
        unchanged = obj.get("print_built") == digest
        if kit:
            digest = token(digest, kit, piece, obj.get("print_recipe"), unchanged)
        report = {
            "id": object_id(obj),
            "name": obj.name,
            "fingerprint": digest,
            "assembly": kit,
            "piece": piece,
            "as_built": unchanged,
            "bounds_mm": [lo, hi],
            "dimensions_mm": [b - a for a, b in zip(lo, hi)],
            "volume_mm3": volume,
            "components": count,
            "issues": issues,
            "triangles": len(triangles),
            "slide": slide,
            "role": role,
            "passed": bool(triangles) and volume > 1e-7 and count == 1 and not any(issues.values()),
        }
        if face_slots is not None and evaluated.material_slots:
            # Keep appearance separate from geometry, motion and as-built identity.
            assigned = [mesh.polygons[t.polygon_index].material_index for t in mesh.loop_triangles]
            used = sorted(set(assigned))
            slots = evaluated.material_slots
            materials = [slots[i].material if i < len(slots) else None for i in used]
            report["material_slots"] = [
                {"material_slot": i, "name": mat.name if mat else None}
                for i, mat in zip(used, materials)
            ]
            report["material_fingerprint"] = token(
                report["material_slots"],
                [m.session_uid if m else None for m in materials],
                assigned,
            )
            face_slots[report["id"]] = assigned
        return report, (vertices, faces, triangles)
    finally:
        bm.free()
        evaluated.to_mesh_clear()


def snapshot(ids, expected=None, *, face_slots=None):
    objects = resolve(ids)
    graph = bpy.context.evaluated_depsgraph_get()
    parts = {}
    shapes = {}
    for obj in objects:
        key = object_id(obj)
        parts[key], shapes[key] = measure(obj, graph, face_slots=face_slots)
    if expected is not None:
        for key, prior in expected.items():
            if key not in parts or parts[key]["fingerprint"] != prior or not parts[key]["passed"]:
                raise ValueError("Stale or invalid part. Repeat mesh and required motion checks.")
    return parts, shapes


def preview(shapes):
    if sum(len(v) + len(t) for v, _, t in shapes.values()) > 12000:
        return None
    return {key: (vertices, triangles) for key, (vertices, _, triangles) in shapes.items()}


def check(ids, capture=False, assess=False):
    reports, shapes = snapshot(ids, face_slots={})
    if assess:
        for obj in resolve(ids):
            if obj.get("print_support_for"):
                raise ValueError("Check the permanent part. Temporary supports travel with it.")
        for key, (vertices, _, triangles) in shapes.items():
            # Avoid transferring a full feature mesh for a box or other clean part.
            axes = set()
            lo, hi = reports[key]["bounds_mm"]
            for tri in triangles:
                a, b, c = (Vector(vertices[i]) for i in tri)
                normal = (b - a).cross(c - a)
                for k, component in enumerate(normal):
                    if abs(component) <= normal.length / math.sqrt(2):
                        continue
                    bed = hi[k] if component > 0 else lo[k]
                    if max(abs(v[k] - bed) for v in (a, b, c)) > 0.001:
                        axes.add(("-" if component > 0 else "") + "XYZ"[k])
            reports[key]["overhang_axes"] = sorted(axes)
    result = {
        "parts": reports,
        "passed": all(r["passed"] for r in reports.values()),
        "untested": ["self-intersections", "wall thickness", "clearance", "printed fit"],
    }
    if capture and (parts := preview(shapes)):
        result["_view"] = {
            "parts": parts,
            "invalid": [k for k in parts if not reports[k]["passed"]],
        }
    return result


def operations():
    # Lab executes the concatenated bundle. Offline Blender imports the modules.
    if "make_parts" in globals():
        poses = {k: globals()[k] for k in ("inspect_pose", "rig_model", "pose_model")}
        extra = {
            k: globals()[k]
            for k in ("make_parts", "feature_mesh", "check_installation", "model_supports")
        }
    else:
        from .assembly import check_installation
        from .parts import feature_mesh, make_parts
        from .pose_review import inspect_pose as inspect_character
        from .rig import pose_model as pose
        from .rig import rig_model as bind
        from .supports import model_supports

        poses = {"inspect_pose": inspect_character, "rig_model": bind, "pose_model": pose}

        extra = {
            "make_parts": make_parts,
            "feature_mesh": feature_mesh,
            "check_installation": check_installation,
            "model_supports": model_supports,
        }
    return {
        "check": check,
        "create": create,
        "motion": motion,
        "stage": stage,
        **extra,
        **poses,
    }


def prism(profile, x0, length):
    n = len(profile)
    vertices = [(x, y, z) for x in (x0, x0 + length) for y, z in profile]
    faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    return vertices, faces


def new_object(name, collection, vertices, faces):
    mesh = bpy.data.meshes.new(name)
    obj = None
    try:
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        collection.objects.link(obj)
        return obj
    except Exception:
        if obj is not None:
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(mesh)
        raise


def remove_object(obj):
    data = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if not data.users:
        bpy.data.meshes.remove(data)


def publisher(folder):
    """One writer per build. A completed index entry makes a copy visible to the viewer."""
    root = Path(folder)
    index = root / "milestones.json"

    def milestone(label):
        try:
            if not (root / "ready").is_file():
                raise RuntimeError("The preview has closed.")
            labels = json.loads(index.read_bytes()) if index.exists() else []
            labels.append(str(label))
            path = root / f"stage-{len(labels)}.blend"
            bpy.context.view_layer.update()
            saved = bpy.ops.wm.save_as_mainfile(
                filepath=str(path), copy=True, check_existing=False, relative_remap=True
            )
            if "FINISHED" not in saved or not path.is_file():
                raise RuntimeError("Blender did not save the milestone.")
            temp = root / "milestones.tmp"
            temp.write_text(json.dumps(labels), encoding="utf8")
            temp.replace(index)
            return {"stage": len(labels), "label": labels[-1]}
        except (OSError, RuntimeError, ValueError) as exc:
            # An optional preview failure must not undo a successful design edit.
            print(f"Model to Print preview: {exc}")
            return {"error": str(exc)}

    return milestone


def create(rail_mm, carriage_mm, gap_mm, collection, recovery, watch_folder=None):
    if not (1 <= carriage_mm and carriage_mm + 5 <= rail_mm <= 1000 and 0.01 <= gap_mm <= 1):
        raise ValueError("Use a 0.01–1 mm gap and leave 5 mm of rail before the carriage.")
    if bpy.data.collections.get(collection):
        raise ValueError("Collection exists. Choose a new name.")
    key = uuid.uuid4().hex
    backup = Path(recovery) / ("before-slide-" + key + ".blend")
    if backup.exists() or "FINISHED" not in bpy.ops.wm.save_as_mainfile(
        filepath=str(backup), copy=True, check_existing=False
    ):
        raise ValueError("Recovery copy failed. No parts created.")
    # At a common Z the rail flank is y = 3 + (z-2)/2. Offset it horizontally.
    bottom = 2 + gap_mm
    top = 6 + gap_mm
    narrow = 3 + 1.5 * gap_mm
    wide = 5 + 1.5 * gap_mm
    rail = [(-8, 0), (8, 0), (8, 2), (3, 2), (5, 6), (-5, 6), (-3, 2), (-8, 2)]
    cap = [
        (-7, bottom),
        (-narrow, bottom),
        (-wide, top),
        (wide, top),
        (narrow, bottom),
        (7, bottom),
        (7, bottom + 6.5),
        (-7, bottom + 6.5),
    ]
    group = bpy.data.collections.new(collection)
    added = []
    publish = publisher(watch_folder) if watch_folder else None
    milestones = []
    try:
        bpy.context.scene.collection.children.link(group)
        for role, profile, x, length in (
            ("rail", rail, 0, rail_mm),
            ("carriage", cap, 5, carriage_mm),
        ):
            obj = new_object(collection + "-" + role, group, *prism(profile, x, length))
            added.append(obj)
            obj["print_slide_id"] = key
            obj["print_slide_role"] = role
            if publish and role == "rail":
                milestones.append(publish(f"{collection} rail"))
        ids = [object_id(o) for o in added]
        info = check(ids)
        if not info["passed"]:
            raise ValueError("Generated solids failed mesh checks.")
        # Offsets from the assembled pose for which the entire carriage is on the rail.
        rail_bounds = info["parts"][ids[0]]["bounds_mm"]
        cap_bounds = info["parts"][ids[1]]["bounds_mm"]
        left = cap_bounds[0][0] - rail_bounds[0][0]
        right = rail_bounds[1][0] - cap_bounds[1][0]
        # travel_mm must be positive even if the carriage starts at the right end.
        travel = (
            {"axis": "X", "reverse_mm": left, "travel_mm": right}
            if right >= 0.001
            else {"axis": "-X", "reverse_mm": right, "travel_mm": left}
        )
        if publish:
            milestones.append(publish(f"{collection} rail and carriage"))
        return {
            "collection": group.name,
            **({"milestones": milestones} if publish else {}),
            "rail_id": ids[0],
            "carriage_id": ids[1],
            "gap_mm": gap_mm,
            "full_travel": travel,
            "parts": info["parts"],
            "recovery": backup.name,
        }
    except Exception:
        for obj in added:
            remove_object(obj)
        bpy.data.collections.remove(group)
        raise


@contextmanager
def temporary_solids(shapes):
    scratch = {}
    try:
        for k, (vertices, faces, _) in shapes.items():
            scratch[k] = new_object("_print_test", bpy.context.scene.collection, vertices, faces)
        yield scratch
    finally:
        for obj in scratch.values():
            remove_object(obj)


def overlap(mover, stop):
    modifier = mover.modifiers.new("Print intersection", "BOOLEAN")
    try:
        modifier.operation = "INTERSECT"
        modifier.solver = "EXACT"
        modifier.object = stop
        graph = bpy.context.evaluated_depsgraph_get()
        result = mover.evaluated_get(graph)
        bm = bmesh.new()
        try:
            bm.from_mesh(result.data)
            if not bm.faces:
                return 0.0
            if any(not e.is_manifold for e in bm.edges):
                return None
            vol = abs(bm.calc_volume(signed=True))
            return vol if math.isfinite(vol) else None
        finally:
            bm.free()
    finally:
        mover.modifiers.remove(modifier)


def motion(
    moving, fixed, axis, travel_mm, step_mm, expected, reverse_mm=0, capture=False, probes=None
):
    ids = [moving, *fixed]
    reports, shapes = snapshot(ids, expected)
    if not all(r["passed"] for r in reports.values()):
        raise ValueError("Each obstacle must also be a closed valid mesh.")
    # Count the stated decimal steps. Binary division can put 2.1 / 0.3 just above 7.
    step = Decimal(str(step_mm))
    backward = math.ceil(Decimal(str(reverse_mm)) / step)
    forward = math.ceil(Decimal(str(travel_mm)) / step)
    extra = sum(len(p["offsets"]) for p in (probes or {}).values())
    if (backward + forward + 1 + extra) * len(fixed) > 512:
        raise ValueError("Reduce the work to 512 or fewer pair comparisons.")

    def offset(direction, distance):
        vector = Vector((0, 0, 0))
        vector["XYZ".index(direction[-1])] = -distance if direction.startswith("-") else distance
        return vector

    def sample(direction, distance):
        # Always translate from the assembled pose, even after a sideways probe.
        objects[moving].location = offset(direction, distance)
        volumes = {}
        for obstacle in fixed:
            if time.monotonic() > end:
                raise ValueError("Motion timed out. No passing report.")
            volumes[obstacle] = overlap(objects[moving], objects[obstacle])
        return {"mm": distance, "overlap_mm3": volumes}

    samples = []
    first = None
    peak = 0.0
    uncertain = []
    end = time.monotonic() + 50
    with temporary_solids(shapes) as objects:
        # Anchor both legs at the live pose. Include each partial end step and zero once.
        for i in range(-backward, forward + 1):
            if i == -backward and backward:
                distance = -reverse_mm
            elif i == forward:
                distance = travel_mm
            else:
                distance = float(i * step)
            point = sample(axis, distance)
            volumes = point["overlap_mm3"]
            if None in volumes.values():
                uncertain.append(distance)
            positive = max((v for v in volumes.values() if v is not None), default=0)
            peak = max(peak, positive)
            if positive > 1e-4 and first is None:
                first = distance
            samples.append(point)
        measured = {
            name: [sample(p["axis"], mm) for mm in p["offsets"]]
            for name, p in (probes or {}).items()
        }
    result = {
        "parts": reports,
        "samples": samples,
        "first_blocked_mm": first,
        "peak_mm3": peak,
        "inconclusive_mm": uncertain,
        "passed": first is None and not uncertain,
        "scope": "Sampled volume only. Clearance, retention and physical fit untested.",
    }
    if probes:
        result["probe_samples"] = measured
    if capture and (parts := preview(shapes)):
        distance = first if first is not None else (uncertain[0] if uncertain else travel_mm)
        at = next(s["overlap_mm3"] for s in samples if s["mm"] == distance)
        result["_view"] = {
            "parts": parts,
            "moving": moving,
            "axis": axis,
            "mm": distance,
            "offset": list(offset(axis, distance)),
            "uncertain": distance in uncertain,
            "blocked": [k for k, v in at.items() if v is not None and v > 1e-4],
        }
    return result


def staged_slots(path, vertices, triangles, assigned):
    """Match the actual STL facets, even if the writer changes triangle order."""
    by_face = {
        tuple(sorted(vertices[i] for i in tri)): slot
        for tri, slot in zip(triangles, assigned, strict=True)
    }
    if len(by_face) != len(triangles):
        raise ValueError("Duplicate triangles prevent an unambiguous material assignment.")
    result = []
    with path.open("rb") as stream:
        stream.seek(84)
        for _ in triangles:
            record = stream.read(50)
            if len(record) != 50:
                raise ValueError("Incomplete STL for face colors.")
            face = tuple(sorted(struct.unpack_from("<3f", record, k) for k in (12, 24, 36)))
            if face not in by_face:
                raise ValueError("STL facets do not match the checked material assignments.")
            result.append(by_face.pop(face))
    return result


def stage(ids, expected, directory, material_fingerprint=None, temporary=()):
    """Freeze evaluated viewport geometry. No selection, unit or render dependencies."""
    slots = {} if material_fingerprint is not None else None
    parts, shapes = snapshot(list(expected), expected, face_slots=slots)
    output = Path(directory)
    if not output.is_dir() or any(output.iterdir()):
        raise ValueError("Invalid staging directory.")
    records = []
    for key in ids:
        vertices, _faces, triangles = shapes[key]
        painted = slots is not None and key not in temporary
        if painted and parts[key].get("material_fingerprint") != material_fingerprint:
            raise ValueError("Face materials changed. Repeat the mesh check.")
        # Triangulate exactly as the evaluated viewport did.
        group = bpy.data.collections.new("_print_staging")
        obj = None
        try:
            bpy.context.scene.collection.children.link(group)
            obj = new_object("_part", group, vertices, triangles)
            bpy.context.view_layer.update()
            path = output / ("part-" + key + ".stl")
            result = bpy.ops.wm.stl_export(
                filepath=str(path),
                check_existing=False,
                collection=group.name,
                export_selected_objects=False,
                apply_modifiers=False,
                evaluation_mode="DAG_EVAL_VIEWPORT",
                ascii_format=False,
                use_scene_unit=False,
                global_scale=1.0,
                forward_axis="Y",
                up_axis="Z",
            )
            if "FINISHED" not in result:
                raise ValueError("STL export did not complete.")
            record = {"id": key, "name": parts[key]["name"]}
            if painted:
                record["face_slots"] = staged_slots(path, vertices, triangles, slots[key])
            records.append(record)
        finally:
            if obj is not None:
                remove_object(obj)
            bpy.data.collections.remove(group)
    return {"files": records}
