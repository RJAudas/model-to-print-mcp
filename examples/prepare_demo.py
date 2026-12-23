"""Build original synthetic parts in a fresh background process. Never overwrite a file."""

import sys
from pathlib import Path

import bpy

if not bpy.app.background or bpy.data.filepath or "--" not in sys.argv:
    raise SystemExit("Run in factory background mode with -- <new-file.blend> [blocked].")
args = sys.argv[sys.argv.index("--") + 1 :]
file = Path(args[0]).resolve()
if file.exists() or file.suffix.lower() != ".blend" or not file.parent.is_dir():
    raise ValueError("Choose a new .blend path in an existing directory.")
if args[1:] not in ([], ["blocked"]):
    raise ValueError("Optional second argument is 'blocked'.")
scene = bpy.context.scene
scene.name = "SlideDemo"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 0.001
scene.unit_settings.length_unit = "MILLIMETERS"
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()


def box(name, location, dimensions):
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = dimensions


# Existing meshes are intentionally independent of the add-on and generator.
box("Base", (0, 50, 3), (20, 20, 6))
box("Lid", (0, 50, 7), (20, 20, 1))
box("Lid stop", (13.5, 50, 7), (1, 1, 2))
if args[1:]:
    box("Stop", (18.5, 5.5, 4), (1, 1, 1))
box("Bracket", (90, 90, 5), (20, 12, 4))
bpy.ops.wm.save_as_mainfile(filepath=str(file), check_existing=False)
