"""Create the paired inputs and observe them from inside the private Blender."""

import hashlib
import json
import os
import sys
from pathlib import Path

import bpy


def setup():
    kind = os.environ["MTP_SCENE"]
    scene = bpy.context.scene
    layer = bpy.context.view_layer
    if kind == "T":
        sys.path.insert(0, str(Path(os.environ["MTP_BASE_SOURCE"]) / "model_to_print_mcp/blender"))
        import core

        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.object.delete()
        scene.name = "Rail and carriage"
        core.create(48, 12, 0.25, "Slide", str(Path.cwd() / "temp"))
        rail = scene.objects["Slide-rail"]
        rail.name = "Loose rail 48 mm"
        rail.select_set(True)
        layer.objects.active = rail
        layer.update()
        bpy.ops.wm.save_as_mainfile(filepath=bpy.data.filepath, check_existing=False)
        # Leave the earlier saved model and name intact. Only change the live length.
        if os.environ["MTP_LENGTH"] == "57":
            for vertex in rail.data.vertices:
                if vertex.co.x == 48:
                    vertex.co.x = 57
            rail.data.update()
    elif kind == "L":
        bpy.ops.object.select_all(action="DESELECT")
        lid = scene.objects["Lid"]
        lid.select_set(True)
        layer.objects.active = lid
        from mathutils import Vector

        for area in bpy.context.screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.region_3d.view_rotation = Vector((0, -1, 1)).to_track_quat(
                    "Z", "Y"
                )
        layer.update()
        bpy.ops.wm.save_as_mainfile(filepath=bpy.data.filepath, check_existing=False)
    layer.update()


def observe(move=False):
    scene = bpy.context.scene
    layer = bpy.context.view_layer
    if move:
        if os.environ["MTP_SCENE"] != "L" or scene.objects["Lid stop"].location.x != 24.5:
            raise ValueError("Expected original stop.")
        scene.objects["Lid stop"].location.x = 54.5
    layer.update()
    rows = []
    for obj in layer.objects:
        data = obj.data
        mesh = (
            ([list(v.co) for v in data.vertices], [list(f.vertices) for f in data.polygons])
            if obj.type == "MESH"
            else None
        )
        rows.append(
            {
                "id": obj.session_uid,
                "name": obj.name,
                "selected": obj.select_get(),
                "location": list(obj.location),
                "dims": list(obj.dimensions),
                "matrix": [list(row) for row in obj.matrix_world],
                "mesh": hashlib.sha256(json.dumps(mesh).encode()).hexdigest(),
            }
        )
    return {
        "pid": os.getpid(),
        "scene": scene.name,
        "file": bpy.data.filepath,
        "mode": bpy.context.mode,
        "system": scene.unit_settings.system,
        "scale": scene.unit_settings.scale_length,
        "active": layer.objects.active.name if layer.objects.active else None,
        "objects": rows,
    }


if __name__ == "__main__":
    setup()
