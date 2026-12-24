"""Create a disposable Print Bench in a fresh Blender background process."""

import sys
from pathlib import Path

import bpy
from mathutils import Vector


def prism(collection, name, outline, height, origin, color):
    n = len(outline)
    vertices = [(x, y, z) for z in (0, height) for x, y in outline]
    # These profiles are visible in full from their first vertex, including the L.
    faces = [(0, i + 1, i) for i in range(1, n - 1)]
    faces.extend((n, n + i, n + i + 1) for i in range(1, n - 1))
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, j + n, i + n))
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices, [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    obj.location = origin
    material = bpy.data.materials.new(name)
    material.diffuse_color = (*color, 1)
    data.materials.append(material)
    return obj


def parts(scene):
    walls = bpy.data.collections.new("Wall continuity")
    motion = bpy.data.collections.new("Motion and stop")
    scene.collection.children.link(walls)
    scene.collection.children.link(motion)

    def bracket(name, thickness, y, color):
        t = thickness
        profile = [(0, 0), (16, 0), (16, t), (t, t), (t, 12), (0, 12)]
        return prism(walls, name, profile, 4, (-27, y, 0), color)

    selected = bracket("Bracket", 3, -7, (0.05, 0.55, 0.32))
    bracket("Thin control", 0.72, 14, (0.8, 0.11, 0.06))

    # The lid spans X = 10.5–20.5 initially and 26.5–36.5 at the end.
    # With the stop at X = 24–25, the first overlapping 1 mm sample is +4 mm.
    profile = [(-5, -10), (5, -10), (5, 10), (-5, 10)]
    prism(motion, "Base", profile, 6, (15.5, 27, 0), (0.08, 0.2, 0.35))
    prism(motion, "Lid", profile, 1, (15.5, 27, 6.5), (0.13, 0.61, 0.95))
    square = [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]
    stop = prism(motion, "Lid stop", square, 1, (24.5, 27, 6.5), (1, 0.39, 0.016))
    stop.show_name = stop.show_in_front = True
    selected.select_set(True)
    bpy.context.view_layer.objects.active = selected
    bpy.context.view_layer.update()


def main():
    if not bpy.app.background or bpy.data.filepath or "--" not in sys.argv:
        raise SystemExit("Use factory background mode with -- <new-file.blend>.")
    (dest,) = sys.argv[sys.argv.index("--") + 1 :]
    path = Path(dest).resolve()
    if path.suffix.lower() != ".blend" or path.exists() or not path.parent.is_dir():
        raise ValueError("Choose a new .blend file in an existing directory.")
    scene = bpy.context.scene
    scene.name = "Print Bench"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.001
    scene.unit_settings.length_unit = "MILLIMETERS"
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    parts(scene)
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.shading.type = "SOLID"
            space.shading.color_type = "MATERIAL"
            view = space.region_3d
            view.view_distance = 92
            view.view_location = (4, 13, 2)
            view.view_perspective = "ORTHO"
            view.view_rotation = Vector((0.28, -0.68, 0.95)).to_track_quat("Z", "Y")
    if len(scene.objects) != 5 or bpy.ops.wm.save_as_mainfile(filepath=str(path)) != {"FINISHED"}:
        raise RuntimeError("Could not save the five-part bench.")


if __name__ == "__main__":
    main()
