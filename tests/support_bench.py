"""Build a disposable support fixture in the isolated Print Bench worker."""

import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from print_parts import block

from model_to_print_mcp.blender.core import new_object
from model_to_print_mcp.blender.parts import boolean, profile_shape


def setup():
    if not bpy.app.background or bpy.data.filepath:
        raise RuntimeError("Use a fresh background Blender.")
    dest, selection = sys.argv[sys.argv.index("--") + 1 :]
    scene = bpy.context.scene
    scene.name = "Print Bench"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.001
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()

    def solid(name, *dims):
        return new_object(name, scene.collection, *profile_shape(block(*dims)))

    figure = solid("Figure", -25, 0, 0, 8, 6, 22)
    boolean(figure, profile_shape(block(-18, 0, 16, 17, 6, 4)), "UNION")
    boolean(figure, profile_shape(block(-24, 0.5, 21, 6, 5, 7)), "UNION")
    slot = solid("Open slot", 5, 0, 0, 14, 6, 15)
    boolean(slot, profile_shape(block(8, -1, 2, 8, 8, 10)), "DIFFERENCE")
    shell = solid("Vented housing", 25, 0, 0, 20, 20, 18)
    boolean(shell, profile_shape(block(28, 3, 3, 14, 14, 12)), "DIFFERENCE")
    boolean(shell, profile_shape(block(34, -1, 8, 1, 5, 1)), "DIFFERENCE")
    solid("Spacer", 0, 22, 0, 10, 10, 5)
    selected = scene.objects[selection]
    selected.select_set(True)
    bpy.context.view_layer.objects.active = selected
    bpy.context.view_layer.update()
    assert not Path(dest).exists()
    assert bpy.ops.wm.save_as_mainfile(filepath=dest) == {"FINISHED"}


if __name__ == "__main__":
    setup()
