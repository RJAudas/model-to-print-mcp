"""Inside disposable background Blender only. Poll the pinned Lab bridge synchronously."""

import json
import os
import sys
from pathlib import Path

import bpy

root = Path(os.environ["MTP_WORKER"])
path = Path(os.environ["MTP_FIXTURE"])
if (
    not bpy.app.background
    or path.parent != root
    or Path(bpy.data.filepath) != path
    or not bpy.app.online_access
):
    raise RuntimeError("Wrong background test fixture.")

sys.path.insert(0, os.environ["BLENDER_LAB_ADDON"])
from blender_mcp_addon import mcp_to_blender_server as bridge


def observe():
    layer = bpy.context.view_layer
    layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    observations = {}
    if bpy.context.scene.name == "Pose Bench":
        for obj in layer.objects:
            current = obj.evaluated_get(graph)
            if obj.type == "ARMATURE":
                observations[obj.name] = {
                    b.name: list(b.head) + list(b.tail) for b in current.pose.bones
                }
            elif obj.type == "MESH":
                # Independent evaluation kept outside the client and its skill.
                points = [list(current.matrix_world @ v.co) for v in current.data.vertices]
                observations[obj.name] = points
    return {
        "posed": observations,
        "pid": os.getpid(),
        "file": bpy.data.filepath,
        "version": bpy.app.version_string,
        "scene": bpy.context.scene.name,
        "active": layer.objects.active.name if layer.objects.active else None,
        "objects": [
            {
                "name": o.name,
                "id": str(o.session_uid),
                "selected": o.select_get(),
                "position": list(o.location),
                "dims": list(o.evaluated_get(graph).dimensions),
            }
            for o in layer.objects
        ],
    }


def fixture(action):
    scene = bpy.context.scene
    if Path(bpy.data.filepath) != path or scene.name != "Print Bench":
        raise ValueError("Changed fixture.")
    if action == "support-copy":
        copy = root / "supports.blend"
        if copy.exists() or bpy.ops.wm.save_as_mainfile(filepath=str(copy), copy=True) != {
            "FINISHED"
        }:
            raise ValueError("Cannot save support evidence.")
    elif action == "move-post":
        next(o for o in scene.objects if o.get("print_support_for")).location.x += 0.5
    elif action == "move-stop":
        scene.objects["Lid stop"].location.x = 54.5
    elif action == "edit":
        scene.objects["Bracket"].dimensions.z = 5
    elif action == "switch":
        bpy.ops.wm.open_mainfile(filepath=str(root / "alternate.blend"), use_scripts=False)
    else:
        raise ValueError("Unknown fixture action.")


def publish(name):
    temp = root / "result.tmp"
    temp.write_text(json.dumps(observe()), encoding="utf8")
    temp.replace(root / name)


# Use the same socket loop as Lab's background command, interleaved with
# evaluator-only requests. Never register a fixture tool in the client.
bridge.start("127.0.0.1", int(os.environ["BLENDER_MCP_PORT"]))
try:
    publish("ready.json")
    commands = root / "control"
    while True:
        bridge.poll_blocking(0.1)
        if commands.exists():
            key, action = json.loads(commands.read_bytes())
            commands.unlink()
            if action == "exit":
                break
            if action != "observe":
                fixture(action)
            publish(f"{int(key)}.json")
finally:
    bridge.stop()
