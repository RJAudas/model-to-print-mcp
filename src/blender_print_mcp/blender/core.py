"""This module runs in Blender, both interactively and during geometry tests."""
import base64
import hashlib
import json
import os
from pathlib import Path

import bpy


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
                        "dimensions_mm": [v*factor for v in obj.dimensions] if factor else None})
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
