"""Two real, offline Blender processes. No GUI or simulated user input."""

import hashlib
import sys
import time
from pathlib import Path
from runpy import run_path

import bpy


def wait(path):
    deadline = time.monotonic() + 30
    while not path.exists():
        if time.monotonic() > deadline:
            raise TimeoutError(path.name)
        time.sleep(0.03)


def build(folder, cube, run, sweep):
    """The fixture synchronizes assertions. Publishing itself never waits for a viewer."""
    wait(folder / "ready")
    milestone = run_path(str(folder / "setup.py"))["milestone"]
    target = run("inspect")["target_id"]
    source = Path(bpy.data.filepath)
    before = source.read_bytes()
    shell = cube("Case", (0, 50, 0), (20, 20, 6))
    start = time.monotonic()
    assert milestone("Shell")["stage"] == 1
    lid = cube("Cover", (0, 50, 4), (20, 20, 1))
    lid.modifiers.new("Round", "BEVEL").width = 0.04
    lid.data.materials.append(bpy.data.materials.new("Brass"))
    pin = cube("Pin", (13.5, 50, 4), (1, 1, 2))
    assert milestone("Lid")["stage"] == 2
    print("Two custom snapshots (seconds):", round(time.monotonic() - start, 3))
    ids = [str(o.session_uid) for o in (lid, shell, pin)]
    original = run("check", target=target, ids=ids)
    wait(folder / "paused")
    assert run("check", target=target, ids=ids) == original
    assert sweep(target, ids[0], ids[1:])["first_blocked_mm"] == 4
    cube("Latch", (0, 58, 5), (2, 2, 1))
    assert milestone("Latch")["stage"] == 3
    cube("Lock", (0, 60, 5), (2, 2, 1))
    assert milestone("Lock")["stage"] == 4
    (folder / "locked").touch()
    wait(folder / "resumed")
    cube("Detail", (10, 50, 6), (2, 2, 1))
    assert milestone("Detail")["stage"] == 5
    # Both generator milestones must survive a single fast call.
    slide = {
        "target": target,
        "rail_mm": 36,
        "carriage_mm": 10,
        "gap_mm": 0.25,
        "recovery": str(folder),
    }
    result = run("create", **slide, collection="Watched", watch_folder=str(folder))
    assert [m["stage"] for m in result["milestones"]] == [6, 7]
    # A viewer that closes mid-call cannot turn an edit into an uncertain write.
    closed = run("create", **slide, collection="Closed", watch_folder=str(folder / "closed"))
    assert all("error" in m for m in closed["milestones"])
    assert run("check", target=target, ids=[closed["rail_id"], closed["carriage_id"]])["passed"]
    assert source.read_bytes() == before and Path(bpy.data.filepath) == source
    assert run("check", target=target, ids=ids) == original
    print("PASS independent model, fit check and source file during inspection")


def inspect(folder):
    from model_to_print_mcp.blender import viewer

    follow = viewer.start(folder)

    def advance(number):
        deadline = time.monotonic() + 30
        while follow.stage < number or follow.resuming:
            follow.tick()
            assert not follow.error, follow.error
            assert time.monotonic() < deadline, number
            if follow.stage < number:
                time.sleep(0.03)
        assert follow.stage == number
        assert Path(bpy.data.filepath) == folder / "Inspection.blend"

    def check_lid():
        lid = bpy.data.objects["Cover"]
        assert not lid.hide_get() and abs(lid.modifiers["Round"].width - 0.04) < 1e-6
        assert lid.active_material.name == "Brass"
        assert bpy.data.objects["Pin"].location.x == 13.5

    def experiment():
        lid = bpy.data.objects["Cover"]
        lid.modifiers["Round"].width = 0.2
        lid.hide_set(True)
        bpy.data.objects["Pin"].location.x = 90

    advance(1)
    assert "Case" in bpy.data.objects and "Cover" not in bpy.data.objects
    advance(2)
    check_lid()
    clean = folder / "stage-2.blend"
    digest = hashlib.sha256(clean.read_bytes()).digest()
    follow.toggle()
    experiment()
    for _, _, view in viewer.viewports():
        view.view_rotation = (0.0, 1.0, 0.0, 0.0)
        view.view_location = (2.0, 50.0, 4.0)
        view.view_distance = 12.5
    viewpoint = [viewer.capture_view(v) for _, _, v in viewer.viewports()]
    assert viewpoint and viewpoint[0][2] == 12.5
    bpy.ops.wm.save_as_mainfile(filepath=bpy.data.filepath, check_existing=False)
    assert hashlib.sha256(clean.read_bytes()).digest() == digest
    follow.toggle()
    start = time.monotonic()
    advance(2)
    print("Reload (seconds):", round(time.monotonic() - start, 3))
    check_lid()
    assert [viewer.capture_view(v) for _, _, v in viewer.viewports()] == viewpoint
    follow.toggle()
    experiment()
    bpy.context.view_layer.objects.active = bpy.data.objects["Pin"]
    bpy.ops.object.mode_set(mode="EDIT")
    assert bpy.context.mode == "EDIT_MESH"
    (folder / "paused").touch()
    wait(folder / "locked")
    assert not follow.refresh() and follow.stage == 2
    assert bpy.data.objects["Pin"].location.x == 90 and bpy.data.objects["Cover"].hide_get()
    follow.toggle()
    advance(4)
    assert bpy.context.mode == "OBJECT"
    check_lid()
    assert [viewer.capture_view(v) for _, _, v in viewer.viewports()] == viewpoint
    assert "Lock" in bpy.data.objects and "Detail" not in bpy.data.objects
    (folder / "resumed").touch()
    advance(5)
    assert "Detail" in bpy.data.objects
    advance(6)
    assert len(bpy.data.collections["Watched"].objects) == 1
    advance(7)
    assert len(bpy.data.collections["Watched"].objects) == 2
    assert [viewer.capture_view(v) for _, _, v in viewer.viewports()] == viewpoint
    assert not follow.refresh()
    print("PASS ordered stages, pause, Save, same and latest Resume, subsequent updates")


if __name__ == "__main__":
    assert bpy.app.background and not bpy.data.filepath
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    inspect(Path.cwd())
