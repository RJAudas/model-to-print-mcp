"""Offline Blender viewer. Only the disposable inspection file is ever opened."""

import atexit
import json
import shutil
import sys
from contextlib import suppress
from pathlib import Path

import bpy


def viewports():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                yield window, area, area.spaces.active.region_3d


def capture_view(view):
    # All RNA references become invalid on load. Keep only ordinary values.
    return (
        tuple(view.view_rotation),
        tuple(view.view_location),
        view.view_distance,
        view.view_perspective,
    )


def load_copy(clean, working, first):
    views = [] if first else [capture_view(view) for _, _, view in viewports()]
    # Sibling files keep the same base directory for relative asset paths.
    shutil.copyfile(clean, working)
    result = bpy.ops.wm.open_mainfile(filepath=str(working), load_ui=False, use_scripts=False)
    if "FINISHED" not in result:
        raise RuntimeError("Could not open the inspection copy.")
    for i, (window, area, view) in enumerate(viewports()):
        if i < len(views):
            rotation, pivot, distance, perspective = views[i]
            view.view_perspective = perspective
            view.view_rotation = rotation
            view.view_location = pivot
            view.view_distance = distance
        elif not bpy.app.background:
            region = next(r for r in area.regions if r.type == "WINDOW")
            with bpy.context.temp_override(window=window, area=area, region=region):
                bpy.ops.view3d.view_all()
        # Let Blender update matrices at draw time. A timer (or headless
        # process) need not have an active GPU context for RegionView3D.update.
        area.tag_redraw()


class Viewer:
    def __init__(self, folder):
        self.folder = folder
        self.stage = 0
        self.label = "Waiting for the first milestone"
        self.paused = False
        self.resuming = False
        self.error = ""

    def toggle(self):
        if self.paused:
            # Reload even when the current stage is still the latest one.
            self.resuming = True
        else:
            self.paused = True

    def refresh(self):
        if self.paused and not self.resuming:
            return False
        index = self.folder / "milestones.json"
        if not index.exists():
            return False
        labels = json.loads(index.read_bytes())
        # Show early stages even when several arrived between timer ticks.
        number = len(labels) if self.resuming else self.stage + 1
        if number > len(labels):
            return False
        clean = self.folder / f"stage-{number}.blend"
        load_copy(clean, self.folder / "Inspection.blend", first=self.stage == 0)
        self.label = labels[number - 1]
        self.paused = self.resuming = False
        # The current clean milestone is needed for a same-stage Resume.
        for old in range(max(1, self.stage), number):
            with suppress(OSError):
                (self.folder / f"stage-{old}.blend").unlink(missing_ok=True)
        self.stage = number
        return True

    def tick(self):
        try:
            if self.refresh():
                self.error = ""
                return 1.25
        except (OSError, ValueError, RuntimeError) as exc:
            self.error = str(exc)
            self.paused = True
            self.resuming = False
            print(f"Model to Print preview: {exc}", flush=True)
            for _, area, _ in viewports():
                area.tag_redraw()
        return 0.2


class MTP_OT_toggle_watch(bpy.types.Operator):
    bl_idname = "wm.mtp_toggle_watch"
    bl_label = "Pause or Resume Preview"
    bl_description = "Pause to inspect a copy. Resume discards edits and loads the latest design"

    def execute(self, context):
        viewer.toggle()
        context.area.tag_redraw()
        return {"FINISHED"}


def draw_watch(self, context):
    row = self.layout.row(align=True)
    row.enabled = bool(viewer.stage or viewer.error) and not viewer.resuming
    row.operator(
        MTP_OT_toggle_watch.bl_idname,
        text="Resume" if viewer.paused else "Pause",
        icon="PLAY" if viewer.paused else "PAUSE",
    )
    state = "Paused" if viewer.paused else "Watching"
    row.label(text=f"{state}  ·  {viewer.label}")
    if viewer.error:
        row.label(text=viewer.error, icon="ERROR")
    elif viewer.paused:
        row.label(text="Resume discards edits")
    self.layout.separator()


def start(folder):
    global viewer
    viewer = Viewer(folder)
    bpy.data.batch_remove(list(bpy.data.objects))
    bpy.context.preferences.view.show_splash = False
    bpy.context.preferences.view.smooth_view = 0
    bpy.context.preferences.filepaths.save_version = 0
    bpy.utils.register_class(MTP_OT_toggle_watch)
    bpy.types.VIEW3D_HT_header.prepend(draw_watch)
    bpy.app.timers.register(viewer.tick, persistent=True)
    ready = folder / "ready"
    ready.touch()
    atexit.register(ready.unlink, missing_ok=True)
    return viewer


if __name__ == "__main__":
    start(Path(sys.argv[sys.argv.index("--") + 1]))
