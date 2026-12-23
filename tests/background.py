"""Run in background Blender with factory startup, never in a working file."""
import base64
import json
import tempfile
import sys
from pathlib import Path

import bpy

assert bpy.app.background and not bpy.data.filepath
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
from blender_print_mcp.blender import core


def run(action, **kwargs):
    encoded=base64.b64encode(json.dumps((action,kwargs)).encode())
    reply=core.run_request(encoded)
    assert reply["ok"],reply
    return reply["data"]


def rejects(action, **kwargs):
    try:
        run(action,**kwargs)
    except AssertionError as exc:
        assert "'ok': False" in str(exc),str(exc)
        return
    raise AssertionError("Expected refusal: "+action)


def cube(name,xyz,dims):
    bpy.ops.mesh.primitive_cube_add(size=1,location=xyz)
    ob=bpy.context.object
    ob.name=name
    ob.dimensions=dims
    bpy.context.view_layer.update()
    return ob


def bracket(target):
    part=cube("Bracket",(40,12,20),(20,12,4))
    key=core.object_id(part)
    a=run("check",target=target,ids=[key])
    assert a["passed"] and a["parts"][key]["dimensions_mm"]==[20,12,4]
    part.name="Still the same"
    cube("Ignore me",(90,90,90),(1,1,1))
    assert run("check",target=target,ids=[key])["parts"][key]["name"]==part.name
    old={key:a["parts"][key]["fingerprint"]}
    mod=part.modifiers.new("Bevel","BEVEL")
    mod.width=.05
    try:
        core.snapshot([key],old)
    except ValueError:
        pass
    else:
        raise AssertionError("same bounds modifier edit missed")
    part.modifiers.remove(mod)
    parent=bpy.data.objects.new("Parent",None)
    bpy.context.scene.collection.objects.link(parent)
    part.parent=parent
    parent.location.x=3
    assert run("check",target=target,ids=[key])["parts"][key]["fingerprint"]!=old[key]
    import bmesh
    bm=bmesh.new()
    bm.from_mesh(part.data)
    bm.faces.remove(next(iter(bm.faces)))
    bm.to_mesh(part.data)
    bm.free()
    bad=run("check",target=target,ids=[key])
    assert not bad["passed"] and bad["parts"][key]["issues"]["boundary_edges"]==4
    bpy.data.objects.remove(part,do_unlink=True)
    cube("Still the same",(40,12,20),(20,12,4))
    rejects("check",target=target,ids=[key])
    s=bpy.context.scene
    s.unit_settings.scale_length=1
    rejects("check",target=target,ids=[key])
    s.unit_settings.scale_length=.001
    bpy.context.window.scene=bpy.data.scenes.new("Wrong")
    rejects("check",target=target,ids=[key])
    bpy.context.window.scene=s
    print("PASS existing, changed, missing face, replaced, units, scene")


def main():
    scene=bpy.context.scene
    scene.name="SlideDemo"
    scene.unit_settings.system="METRIC"
    scene.unit_settings.scale_length=.001
    with tempfile.TemporaryDirectory() as temp:
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(temp)/"fixture.blend"))
        target=run("inspect")["target_id"]
        bracket(target)


if __name__=="__main__":
    main()
