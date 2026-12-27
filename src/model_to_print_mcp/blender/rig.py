"""Blender-native rigging and incremental pose edits. Also runs in Lab's bundled namespace."""

import itertools
import json
import math
import uuid
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

if "run_request" not in globals():
    from .core import object_id, resolve, token


def skeleton(chains):
    """Expand each landmark path in parent order, detecting collisions before mutation."""
    segments = {}
    for chain in chains:
        parent = chain.get("parent")
        if parent and parent not in segments:
            raise ValueError(f"Define parent {parent} first.")
        points = chain["joints_mm"]
        for i, (head, tail) in enumerate(itertools.pairwise(points)):
            name = chain["name"] + (f".{i + 1}" if i else "")
            if name in segments or len(segments) >= 256:
                raise ValueError("Use unique control names and at most 256 bones.")
            if (Vector(head) - Vector(tail)).length < 0.0001:
                raise ValueError(f"{name} needs two distinct joints.")
            segments[name] = (head, tail, parent)
            parent = name
    return segments


def pose_backup(folder):
    path = Path(folder) / ("before-pose-" + uuid.uuid4().hex + ".blend")
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(
        filepath=str(path), copy=True, check_existing=False
    ):
        raise ValueError("Could not save the recovery copy.")
    return path.name


def rig_state(rig):
    bpy.context.view_layer.update()
    world = rig.matrix_world
    controls = {}
    frames = []
    for bone in rig.pose.bones:
        frame = world @ bone.matrix
        frames.append((bone.name, [tuple(row) for row in frame], bone.length))
        controls[bone.name] = {
            "head_mm": list(world @ bone.head),
            "tip_mm": list(world @ bone.tail),
            "parent": bone.parent.name if bone.parent else None,
        }
    return {
        "rig": rig["mtp_rig"],
        "rig_id": object_id(rig),
        "controls": controls,
        "pose_revision": token(rig["mtp_rig"], frames),
    }


def pose_members(rig):
    """Blender remaps object references on load and rename, unlike session IDs."""
    models = [rig.get(f"mtp_mesh_{i}") for i in range(rig["mtp_count"])]
    if not all(
        m
        and m.name in bpy.context.view_layer.objects
        and any(
            mod.type == "ARMATURE" and mod.object == rig and mod.show_viewport
            for mod in m.modifiers
        )
        for m in models
    ):
        raise ValueError("Rig members changed or binding disabled. Inspect the scene.")
    return models


def pose_rig(models):
    rigs = {
        m.object
        for obj in models
        for m in obj.modifiers
        if m.type == "ARMATURE" and m.object and m.object.get("mtp_rig")
    }
    if not rigs:
        return None
    if len(rigs) != 1:
        raise ValueError("Inspect one rig at a time.")
    rig = rigs.pop()
    if rig.name not in bpy.context.view_layer.objects or set(models) - set(pose_members(rig)):
        raise ValueError("Inspect one complete character. Give other objects as props.")
    return rig


def pose_contacts(rig):
    checks = []
    for i, name in enumerate(json.loads(rig["mtp_contacts"])):
        obj = rig.get(f"mtp_prop_{i}")
        if not obj or obj.name not in bpy.context.view_layer.objects:
            raise ValueError(f"Missing contact target for {name}. Inspect the scene.")
        checks.append({"bone": name, "prop_id": object_id(obj)})
    return checks


def bind_weights(obj, segments, pins):
    """Weight by distance to bone segments. Only blend across shared articulations."""
    mesh = obj.data
    xyz = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    mesh.vertices.foreach_get("co", xyz.ravel())
    world = np.asarray(obj.matrix_world)
    xyz = xyz @ world[:3, :3].T + world[:3, 3]
    names = list(segments)
    heads = np.array([seg[0] for seg in segments.values()], dtype=float)
    tails = np.array([seg[1] for seg in segments.values()], dtype=float)
    parents = np.array([names.index(p) if p else -1 for _, _, p in segments.values()])
    dirs = tails - heads
    lengths = np.linalg.norm(dirs, axis=1)
    groups = [obj.vertex_groups.new(name=name) for name in names]
    for start in range(0, len(xyz), 32768):
        pts = xyz[start : start + 32768]
        best = np.full(len(pts), np.inf)
        owner = np.zeros(len(pts), dtype=int)
        for i, axis in enumerate(dirs):
            delta = pts - heads[i]
            t = np.clip(np.einsum("ij,j->i", delta, axis) / lengths[i] ** 2, 0, 1)
            delta -= t[:, None] * axis
            dist = np.einsum("ij,ij->i", delta, delta)
            closer = dist < best
            owner[closer] = i
            best[closer] = dist[closer]
        # A joint blends with its direct parent, never a nearby finger or a folded tail.
        other = parents[owner]
        joint = heads[owner]
        limit = np.minimum(lengths[owner], lengths[other]) * 0.3
        nearest = np.linalg.norm(pts - joint, axis=1)
        for i, parent in enumerate(parents):
            if parent < 0:
                continue
            d = np.linalg.norm(pts - heads[i], axis=1)
            use = (owner == parent) & ((other < 0) | (d < nearest))
            nearest[use] = d[use]
            other[use] = i
            joint[use] = heads[i]
            limit[use] = min(lengths[parent], lengths[i]) * 0.3
        # Use depth along the bone so thick limbs can bend too.
        axial = np.abs(np.einsum("ij,ij->i", pts - joint, dirs[owner]) / lengths[owner])
        blend = np.where(
            (other >= 0) & (nearest < np.hypot(limit, np.sqrt(best) * 1.2)),
            np.clip(1 - axial / limit, 0, 1),
            0,
        )
        weight = np.rint(32 * blend).astype(int)
        for pin in pins:
            box = pin.get("region")
            mask = (
                np.all((pts >= box["low_mm"]) & (pts <= box["high_mm"]), axis=1)
                if box
                else slice(None)
            )
            owner[mask] = names.index(pin["bone"])
            weight[mask] = 0
        # Group writes by quantized weight instead of one RNA call per vertex.
        for ids, values in ((owner, 64 - weight), (other, weight)):
            keys = ids * 65 + values
            indices = np.argsort(keys)
            for batch in np.split(indices, np.flatnonzero(np.diff(keys[indices])) + 1):
                index, value = divmod(int(keys[batch[0]]), 65)
                if value:
                    groups[index].add((batch + start).tolist(), value / 64, "REPLACE")


def rig_model(model_ids, chains, bindings, contacts, keep_clear, recovery):
    models = resolve(model_ids)
    segments = skeleton(chains)
    if not segments or bpy.context.mode != "OBJECT":
        raise ValueError("Create the rig in Object Mode with at least one joint chain.")
    if any(p["model_id"] not in model_ids or p["bone"] not in segments for p in bindings):
        raise ValueError("A rigid binding needs a character mesh and a defined bone.")
    if any(c["bone"] not in segments or c["prop_id"] in model_ids for c in contacts):
        raise ValueError("Each contact needs a defined bone and a separate prop.")
    props = {key: resolve([key])[0] for key in {c["prop_id"] for c in contacts}}
    for obj in models:
        if (
            not obj.data.vertices
            or obj.data.users != 1
            or obj.find_armature()
            or any(m.type == "ARMATURE" for m in obj.modifiers)
            or set(obj.vertex_groups.keys()).intersection(segments)
        ):
            raise ValueError(f"{obj.name}: need a single-user unrigged mesh with free bone names.")
    backup = pose_backup(recovery)
    layer = bpy.context.view_layer
    active = layer.objects.active
    selected = list(bpy.context.selected_objects)
    data = bpy.data.armatures.new("Pose controls")
    rig = bpy.data.objects.new("Pose controls", data)
    try:
        bpy.context.scene.collection.objects.link(rig)
        rig["mtp_rig"] = uuid.uuid4().hex
        rig["mtp_count"] = len(models)
        rig["mtp_contacts"] = json.dumps([c["bone"] for c in contacts])
        rig["mtp_clear"] = json.dumps(keep_clear)
        for i, c in enumerate(contacts):
            rig[f"mtp_prop_{i}"] = props[c["prop_id"]]
        for obj in selected:
            obj.select_set(False)
        rig.show_in_front = True
        data.display_type = "STICK"
        rig.select_set(True)
        layer.objects.active = rig
        bpy.ops.object.mode_set(mode="EDIT")
        try:
            for name, (head, tail, parent) in segments.items():
                bone = data.edit_bones.new(name)
                bone.head, bone.tail = head, tail
                if parent:
                    bone.parent = data.edit_bones[parent]
        finally:
            bpy.ops.object.mode_set(mode="OBJECT")
        for i, obj in enumerate(models):
            rig[f"mtp_mesh_{i}"] = obj
            bind_weights(obj, segments, [p for p in bindings if p["model_id"] == object_id(obj)])
            modifier = obj.modifiers.new(name="Editable pose", type="ARMATURE")
            modifier.object = rig
            modifier.use_deform_preserve_volume = True
        result = rig_state(rig)
        rig.select_set(False)
        return dict(result, recovery=backup, model_ids=model_ids)
    except Exception:
        for obj in models:
            for mod in list(obj.modifiers):
                if mod.type == "ARMATURE" and mod.object == rig:
                    obj.modifiers.remove(mod)
            for name in reversed(segments):
                if group := obj.vertex_groups.get(name):
                    obj.vertex_groups.remove(group)
        bpy.data.objects.remove(rig, do_unlink=True)
        bpy.data.armatures.remove(data)
        raise
    finally:
        layer.objects.active = active
        for obj in selected:
            obj.select_set(True)


def turn_bone(rig, bone, rotation):
    world = rig.matrix_world
    frame = world @ bone.matrix
    origin = frame.translation.copy()
    frame = rotation @ frame
    frame.translation = origin
    bone.matrix = world.inverted() @ frame
    bpy.context.view_layer.update()


def reach_tip(rig, bone, move):
    chain = [bone, *bone.parent_recursive][: move["chain_length"]]
    if len(chain) != move["chain_length"]:
        raise ValueError("The requested reach extends beyond the root.")
    world = rig.matrix_world
    target = Vector(move["tip_mm"])
    # A straight limb has no preferred bend plane. Solve the two-link triangle
    # explicitly so moving a paw toward the shoulder can still bend the knee.
    if move.get("bend_toward_mm") is not None and len(chain) != 2:
        raise ValueError("A bend direction requires a two-bone reach.")
    if len(chain) == 2:
        upper = chain[1]
        root, knee, tip = world @ upper.head, world @ bone.head, world @ bone.tail
        a, b = (knee - root).length, (tip - knee).length
        direction = target - root
        distance = max(abs(a - b), min(direction.length, a + b))
        if direction.length < 1e-6 or distance < 1e-6 or min(a, b) < 1e-6:
            raise ValueError("Choose a reach away from the limb root.")
        direction.normalize()
        pole = Vector(move["bend_toward_mm"]) if move.get("bend_toward_mm") else knee
        side = pole - root
        side -= direction * side.dot(direction)
        if side.length < 1e-6:
            side = direction.orthogonal()
        along = (a * a - b * b + distance * distance) / (2 * distance)
        offset = side.normalized() * math.sqrt(max(0, a * a - along * along))
        turn_bone(
            rig,
            upper,
            (knee - root).rotation_difference(direction * along + offset).to_matrix().to_4x4(),
        )
        joint = world @ bone.head
        desired = root + direction * distance - joint
        turn_bone(
            rig, bone, (world @ bone.tail - joint).rotation_difference(desired).to_matrix().to_4x4()
        )
        return
    for _ in range(24):
        for joint in chain:
            tip = world @ bone.tail
            if (target - tip).length <= 0.001:
                return
            origin = world @ joint.head
            a, b = tip - origin, target - origin
            if min(a.length, b.length) > 1e-7:
                turn_bone(rig, joint, a.rotation_difference(b).to_matrix().to_4x4())


def pose_model(rig_id, pose_revision, moves, recovery):
    rig = next((o for o in bpy.context.view_layer.objects if object_id(o) == rig_id), None)
    if not rig or rig.type != "ARMATURE" or not rig.get("mtp_rig") or rig.library:
        raise ValueError("Inspect the saved rig again.")
    if rig_state(rig)["pose_revision"] != pose_revision:
        raise ValueError("The pose changed. Inspect the current pose before editing.")
    models = pose_members(rig)
    contacts = pose_contacts(rig)
    bones = rig.pose.bones
    for move in moves:
        bone = bones.get(move["bone"])
        if not bone or ("shift_mm" in move and bone.parent):
            raise ValueError("Use an existing control. Only a root can shift.")
    backup = pose_backup(recovery)
    original = {b.name: b.matrix_basis.copy() for b in bones}
    applied = []
    try:
        for move in moves:
            bone = bones[move["bone"]]
            if "tip_mm" in move:
                reach_tip(rig, bone, move)
                error = (rig.matrix_world @ bone.tail - Vector(move["tip_mm"])).length
                applied.append({"bone": bone.name, "remaining_mm": error})
            elif "shift_mm" in move:
                matrix = bone.matrix.copy()
                matrix.translation += rig.matrix_world.inverted().to_3x3() @ Vector(
                    move["shift_mm"]
                )
                bone.matrix = matrix
                bpy.context.view_layer.update()
                applied.append(move)
            else:
                angle = math.radians(move["degrees"])
                axis = Vector(move["axis"]).normalized()
                if move.get("until_contact"):
                    if "run_request" not in globals():
                        from .pose_review import pose_stop_angle as solve
                    else:
                        solve = globals()["pose_stop_angle"]
                    angle = solve(rig, models, bone, axis, angle, move["until_contact"], contacts)
                turn_bone(rig, bone, Matrix.Rotation(angle, 4, axis))
                applied.append({"bone": bone.name, "degrees": math.degrees(angle)})
        return dict(
            rig_state(rig),
            recovery=backup,
            applied=applied,
            model_ids=list(map(object_id, models)),
            review="Call inspect_pose on the model to recheck all contacts and clearance.",
        )
    except Exception:
        for name, matrix in original.items():
            if bones[name].matrix_basis != matrix:
                bones[name].matrix_basis = matrix
        bpy.context.view_layer.update()
        raise
