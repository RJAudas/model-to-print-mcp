"""Background Blender exercises of the live dispatch with disposable unrigged meshes."""

import base64
import json
import math
import zlib
from pathlib import Path

import bpy
from mathutils import Vector

from model_to_print_mcp.blender.core import object_id


def chain(name, *points, parent=None):
    return {"name": name, "joints_mm": points, "parent": parent}


def look(run, target, meshes, **kwargs):
    args = {
        "model_ids": [object_id(o) for o in meshes],
        "prop_ids": [],
        "guides": [],
        "show_bones": False,
        "contacts": [],
        "keep_clear": [],
        "tolerance_mm": 0.01,
        "views": [],
        "focus_mm": None,
        "span_mm": None,
    }
    return run("inspect_pose", target=target, **(args | kwargs))


def bind(run, target, temp, models, chains, contacts, boxes=(), bindings=()):
    return run(
        "rig_model",
        target=target,
        recovery=temp,
        model_ids=list(map(object_id, models)),
        chains=chains,
        bindings=bindings,
        contacts=contacts,
        keep_clear=boxes,
    )


def edit(run, target, temp, state, *moves):
    return run(
        "pose_model",
        target=target,
        recovery=temp,
        rig_id=state["rig_id"],
        pose_revision=state["pose_revision"],
        moves=moves,
    )


def rest(obj):
    return [v.co.copy() for v in obj.data.vertices]


def posed(obj):
    bpy.context.view_layer.update()
    current = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return [current.matrix_world @ v.co for v in current.data.vertices]


def check_grips(run, rejects, target, temp, cube):
    # Round-trip a dense sculpt without labels or vertex groups.
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=56, radius=0.5)
    digit = bpy.context.object
    path = str(Path(temp) / "digit.stl")
    bpy.ops.wm.stl_export(filepath=path, export_selected_objects=True)
    bpy.data.objects.remove(digit, do_unlink=True)
    bpy.ops.wm.stl_import(filepath=path, use_scene_unit=False)
    digit = bpy.context.object
    digit.location = (3, 0, 2)
    thumb = cube("Thumb", (-0.5, 0, 0), (1, 1, 1))
    hilt = cube("Hilt", (1, 0, 0), (2, 2, 1))
    bpy.context.view_layer.update()
    hands = [thumb, digit]
    chains = [
        chain("hand", (-2, 0, 0), (-1, 0, 0)),
        chain("thumb", (-1, 0, 0), (0, 0, 0), parent="hand"),
        chain("index", (3, 0, 0), (3, 0, 2), parent="hand"),
    ]
    guides = look(
        run,
        target,
        hands,
        prop_ids=[object_id(hilt)],
        guides=chains,
        views=["front"],
        sections=[{"axis": "Z", "at_mm": 2.02}],
    )
    contour = guides["sections"][1]["contours"][0]
    assert contour["closed"] and abs(contour["center_mm"][0] - 3) < 0.001
    image = guides["_pictures"][0]
    assert (
        len(image["guides"]) == 3 and len(zlib.decompress(base64.b64decode(image["rgb"]))) == 480000
    )
    contacts = [{"bone": b, "prop_id": object_id(hilt)} for b in ("thumb", "index")]
    before = rest(digit)
    state = bind(run, target, temp, hands, chains, contacts)
    assert Path(temp, state["recovery"]).is_file()
    rejects(
        "rig_model",
        target=target,
        recovery=temp,
        model_ids=[object_id(thumb)],
        chains=chains,
        bindings=[],
        contacts=[],
        keep_clear=[],
    )
    fit = look(run, target, hands)["fit"]
    assert [c["status"] for c in fit["contacts"]] == ["touching", "gap"], fit
    # An invalid later reach must roll back the first turn too.
    rejects(
        "pose_model",
        target=target,
        recovery=temp,
        rig_id=state["rig_id"],
        pose_revision=state["pose_revision"],
        moves=[
            {"bone": "index", "axis": [0, 1, 0], "degrees": -15},
            {"bone": "thumb", "tip_mm": [0, 0, 0], "chain_length": 3},
        ],
    )
    assert look(run, target, hands)["pose_revision"] == state["pose_revision"]
    missing = look(run, target, hands, contacts=[{"bone": "missing", "prop_id": object_id(hilt)}])[
        "fit"
    ]
    assert not missing["verified"] and missing["contacts"][-1]["status"] == "unverified"
    stationary = posed(thumb)
    move = {"bone": "index", "axis": [0, 1, 0], "degrees": -90, "until_contact": "index"}
    moved = edit(run, target, temp, state, move)
    assert -90 < moved["applied"][0]["degrees"] < -30, moved
    assert rest(digit) == before and posed(thumb) == stationary
    rejects(
        "pose_model",
        target=target,
        recovery=temp,
        rig_id=state["rig_id"],
        pose_revision=state["pose_revision"],
        moves=[move],
    )
    fit = look(run, target, hands, focus_mm=[1, 0, 0], span_mm=5, views=["right"])["fit"]
    assert fit["verified"] and all(c["gap_mm"] < 0.01 for c in fit["contacts"]), fit
    # Overcurl through the top of the hilt. An unrelated good grip cannot hide it.
    edit(run, target, temp, moved, {"bone": "index", "axis": [0, 1, 0], "degrees": -12})
    bad = look(run, target, hands)["fit"]
    assert not bad["verified"] and bad["contacts"][1]["status"] == "intersecting", bad
    print("PASS dense import, labeled preview, measured thumb and closing digit, penetration")


def check_shell_contacts(run, target, temp):
    # Two disconnected 2 mm cubes in each mesh. The midpoint of the combined
    # bounds lies in empty space, and every vertex is on a Y or Z boundary.
    from model_to_print_mcp.blender.core import new_object, prism

    vertices, faces = prism([(-1, -1), (1, -1), (1, 1), (-1, 1)], -6, 2)
    offset = len(vertices)
    vertices += [(x + 10, y, z) for x, y, z in vertices]
    faces += [tuple(i + offset for i in face) for face in faces]
    group = bpy.context.scene.collection
    model = new_object("Pads", group, vertices, faces)
    prop = new_object("Ledges", group, vertices, faces)
    bind(
        run,
        target,
        temp,
        [model],
        [chain("hand", (-6, 0, 0), (6, 0, 0))],
        [{"bone": "hand", "prop_id": object_id(prop)}],
    )
    for shift, status, contact, verified in (
        (2, "clear", "touching", True),
        (0.5, "intersecting", "unverified", False),
        (2.5, "clear", "gap", False),
    ):
        prop.location.x = shift
        fit = look(run, target, [model])["fit"]
        assert fit["collisions"][0]["status"] == status, fit
        assert fit["contacts"][0]["status"] == contact and fit["verified"] is verified, fit
    print("PASS separated shells distinguish flush contact, penetration and a gap")


def check_stance(run, target, temp):
    from pose_fixture import wolf

    animal = wolf()
    rock = bpy.data.objects["Rock"]
    paths = [
        chain("body", [-15, 0, 22], [12, 0, 22]),
        chain("neck", [12, 0, 22], [19, 0, 34], [29, 0, 34], parent="body"),
        chain("tail", [-14, 0, 24], [-28, 0, 17], [-37, 0, 8], parent="body"),
    ]
    checks, pins = [], []
    moves = [{"bone": "body", "shift_mm": [0, 0, -4]}]
    for x in (-14, 14):
        for y in (-5, 5):
            h = 1.5 if x < 0 else 3.5
            name = "leg" + str(len(checks))
            knee = [x + (-3 if x > 0 else 3), y, 12]
            paths.append(chain(name, [x, y, 22], knee, [x, y, h], [x + 2, y, h], parent="body"))
            moves.append(
                {
                    "bone": name + ".2",
                    "chain_length": 2,
                    "tip_mm": [x, y, h],
                    "bend_toward_mm": knee,
                }
            )
            moves.append({"bone": name + ".3", "chain_length": 1, "tip_mm": [x + 2, y, h]})
            pins.append(
                {
                    "model_id": object_id(animal),
                    "bone": name + ".3",
                    "region": {"low_mm": [x - 4, y - 3, h - 2], "high_mm": [x + 4, y + 3, h + 1]},
                }
            )
            checks.append({"bone": name + ".3", "prop_id": object_id(rock)})
    state = bind(run, target, temp, [animal], paths, checks, bindings=pins)
    result = edit(run, target, temp, state, *moves)
    assert max(a.get("remaining_mm", 0) for a in result["applied"]) < 0.002, result
    assert abs(result["controls"]["body"]["head_mm"][2] - 18) < 0.001
    vertices = posed(animal)
    for x in (-14, 14):
        for y in (-5, 5):
            low = min(v.z for v in vertices if abs(v.x - x) < 4 and abs(v.y - y) < 3)
            assert abs(low - (0 if x < 0 else 2)) < 0.0001
    fit = look(run, target, [animal])["fit"]
    assert fit["verified"] and len(fit["contacts"]) == 4, fit
    rock.location.z -= 0.4
    fresh = look(run, target, [animal])["fit"]
    assert not fresh["verified"] and fresh["contacts"][1]["gap_mm"] > 0.38, fresh
    print("PASS four independent reaches, uneven contacts, displaced rock")


def check_knight(run, target, temp):
    from pose_fixture import knight

    model = knight()
    sword = bpy.data.objects["Sword"]
    paths = [chain("body", (0, 0, 27), (0, 0, 50), (0, 0, 64))]
    contacts, moves = [], []
    for sign, side in ((-1, "left"), (1, "right")):
        z = 40 + sign * 5
        paths.append(
            chain(
                side,
                (sign * 10, 0, 48),
                (sign * 12, -5, 35),
                (sign * 6, -14, z),
                (sign * 5, -18, z),
                parent="body",
            )
        )
        palm = side + ".3"
        for i in range(4):
            h = z + 1.8 * (i - 1.5)
            name = side + str(i)
            paths.append(
                chain(name, (sign * 5, -18, h), (sign * 5, -21, h), (sign * 5, -25, h), parent=palm)
            )
            contacts.append({"bone": name + ".2", "prop_id": object_id(sword)})
            moves.extend(
                [
                    {"bone": name, "axis": [0, 0, 1], "degrees": -sign * 36},
                    {
                        "bone": name + ".2",
                        "axis": [0, 0, 1],
                        "degrees": -sign * 70,
                        "until_contact": name + ".2",
                    },
                ]
            )
        thumb = side + "Thumb"
        paths.append(
            chain(thumb, (sign * 5, -15, z + 2.5), (sign * 0.3, -16, z + 3.5), parent=palm)
        )
        contacts.append({"bone": thumb, "prop_id": object_id(sword)})
        moves.append(
            {"bone": thumb, "axis": [0, 0, 1], "degrees": sign * 60, "until_contact": thumb}
        )
    state = bind(run, target, temp, [model], paths, contacts)
    final = edit(run, target, temp, state, *moves)
    fit = look(run, target, [model])["fit"]
    assert fit["verified"] and len(fit["contacts"]) == 10, fit
    # A separate import has the same curled fingers and no rig. Place that grip
    # onto the hilt from an offset without straightening any of the digits.
    evaluated = model.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = bpy.data.meshes.new_from_object(evaluated)
    posed_model = bpy.data.objects.new("Curled", mesh)
    bpy.context.scene.collection.objects.link(posed_model)
    posed_model.vertex_groups.clear()
    posed_model.location.x = 12
    bpy.context.view_layer.update()

    def offset(p):
        return [p[0] + 12, *p[1:]]

    paths = [
        chain(name, offset(control["head_mm"]), offset(control["tip_mm"]), parent=control["parent"])
        for name, control in final["controls"].items()
    ]
    existing = bind(run, target, temp, [posed_model], paths, contacts)
    edit(run, target, temp, existing, {"bone": "body", "shift_mm": [-12, 0, 0]})
    refit = look(run, target, [posed_model])["fit"]
    assert refit["verified"], refit
    print("PASS both hands and all ten digits on a separate hilt")


def check_dragon(run, target, temp):
    from pose_fixture import dragon

    model = dragon()
    peak = bpy.data.objects["Mountain"]
    paths = [
        chain("body", (-10, -23, 11), (10, -23, 11)),
        chain("neck", (10, -23, 11), (21, -23, 12), (31, -23, 18), (40, -23, 25), parent="body"),
        chain("head", (40, -23, 25), (51, -23, 25), parent="neck.3"),
        chain(
            "tail", (-10, -23, 11), (-20, -23, 11), (-30, -23, 11), (-44, -23, 11), parent="body"
        ),
    ]
    checks, pins, moves = [], [], []

    def pin(bone, lo, hi):
        pins.append(
            {"model_id": object_id(model), "bone": bone, "region": {"low_mm": lo, "high_mm": hi}}
        )

    pin("head", [37, -30, 18], [56, -16, 40])
    for x, side in ((-8, "back"), (8, "front")):
        foot, claw = side + "Foot", side + "Claw"
        paths.extend(
            [
                chain(foot, (x, -23, 11), (x, -29, 2), parent="body"),
                chain(claw, (x, -23, 11), (x, -21, 4), parent="body"),
            ]
        )
        pin(foot, [x - 4, -33, -1], [x + 6, -25, 5])
        pin(claw, [x - 3, -24, 1], [x + 3, -16, 6])
        checks.extend([{"bone": name, "prop_id": object_id(peak)} for name in [foot, claw]])
        moves.append({"bone": claw, "axis": [1, 0, 0], "degrees": 50, "until_contact": claw})
    for name, angle in (
        ("tail", -34),
        ("tail.2", -28),
        ("tail.3", -24),
        ("neck", 32),
        ("neck.2", 28),
        ("neck.3", 22),
        ("head", -18),
    ):
        moves.append({"bone": name, "axis": [0, 0, 1], "degrees": angle})
    opening = {"low_mm": [-4, -4, 51], "high_mm": [4, 4, 60]}
    state = bind(run, target, temp, [model], paths, checks, [opening], pins)
    original = posed(model)
    result = edit(run, target, temp, state, *moves)
    review = look(run, target, [model])
    assert review["fit"]["verified"], review["fit"]
    assert result["controls"]["tail.3"]["tip_mm"][1] > -4
    assert result["controls"]["head"]["tip_mm"][1] > -4
    current = posed(model)
    mouth = [i for i, p in enumerate(original) if p.x > 43 and p.z > 18]
    assert len(mouth) > 100
    for i in mouth:
        assert (
            abs((current[i] - current[mouth[0]]).length - (original[i] - original[mouth[0]]).length)
            < 0.0001
        )
    print("PASS wrapped dragon, outside feet, inside claws, mouth alignment and clear opening")
    return result


def save_head_edit(run, rejects, target, folder, state):
    model = bpy.data.objects["Dragon"]
    rig = model.find_armature()
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="POSE")
    head = rig.pose.bones["head"]
    head.rotation_mode = "XYZ"
    head.rotation_euler.y += 0.32
    bpy.context.view_layer.update()
    rejects("check", target=target, ids=[object_id(model)])
    rejects(
        "pose_model",
        target=target,
        recovery=str(folder),
        rig_id=state["rig_id"],
        pose_revision=state["pose_revision"],
        moves=[{"bone": "tail.3", "axis": [0, 0, 1], "degrees": 5}],
    )
    original = rest(model)
    current = posed(model)
    markers = {
        i: list(current[i]) for i, p in enumerate(original) if p.x > 38 or p.x < -39 or p.z < 4
    }
    record = {"rig": state["rig"], "head": [list(row) for row in head.matrix], "markers": markers}
    (folder / "maker-edit.json").write_text(json.dumps(record), encoding="utf8")
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "maker-edit.blend"), copy=True)


def reopen_pose(run, folder):
    expected = json.loads((folder / "maker-edit.json").read_text(encoding="utf8"))
    bpy.ops.wm.open_mainfile(filepath=str(folder / "maker-edit.blend"), use_scripts=False)
    target = run("inspect")["target_id"]
    model = bpy.data.objects["Dragon"]
    rig = model.find_armature()
    head = rig.pose.bones["head"]
    baseline = look(run, target, [model], views=["front", "three_quarter"], show_bones=True)
    assert baseline["rig"] == expected["rig"] and baseline["fit"]["verified"], baseline["fit"]
    mode = bpy.context.mode
    edit(run, target, str(folder), baseline, {"bone": "tail.3", "axis": [0, 0, 1], "degrees": -14})
    assert bpy.context.mode == mode
    assert all(
        abs(a - b) < 1e-5
        for row, prior in zip(head.matrix, expected["head"])
        for a, b in zip(row, prior)
    )
    assert len([o for o in bpy.context.scene.objects if o.get("mtp_rig") == expected["rig"]]) == 1
    current = posed(model)
    original = rest(model)
    for index, before in expected["markers"].items():
        i = int(index)
        delta = (current[i] - Vector(before)).length
        assert delta > 1 if original[i].x < -39 else delta < 0.0001, (i, delta)
    review = look(run, target, [model])
    assert review["fit"]["verified"] and len(review["fit"]["contacts"]) == 4, review["fit"]
    # A second reserved volume enclosing the tail tip must not be reported clear.
    tip = Vector(review["controls"]["tail.3"]["tip_mm"])
    extent = Vector((3, 3, 3))
    blocked = look(
        run,
        target,
        [model],
        keep_clear=[{"low_mm": list(tip - extent), "high_mm": list(tip + extent)}],
    )["fit"]
    assert not blocked["verified"] and blocked["keep_clear"][-1]["status"] == "intersecting", (
        blocked
    )
    if bpy.context.mode != "POSE":
        bpy.context.view_layer.objects.active = rig
        rig.select_set(True)
        bpy.ops.object.mode_set(mode="POSE")
    head.rotation_euler.y += math.radians(5)
    bpy.context.view_layer.update()
    assert any(
        abs(a - b) > 0.01
        for row, prior in zip(head.matrix, expected["head"])
        for a, b in zip(row, prior)
    )
    bpy.ops.object.mode_set(mode="OBJECT")
    print("PASS Pose Mode edit, save/reopen, local tail bend, mouth, claws and opening")


def check_poses(run, rejects, temp, cube, handoff=None):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"
    bpy.context.scene.unit_settings.scale_length = 0.001
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(temp) / "character.blend"))
    target = run("inspect")["target_id"]
    check_grips(run, rejects, target, temp, cube)
    check_shell_contacts(run, target, temp)
    check_stance(run, target, temp)
    check_knight(run, target, temp)
    state = check_dragon(run, target, temp)
    folder = Path(handoff or temp)
    save_head_edit(run, rejects, target, folder, state)
    if not handoff:
        reopen_pose(run, folder)
