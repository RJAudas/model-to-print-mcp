"""Opt-in Lab host. Run with Blender --python, never modify add-on preferences."""

import atexit
import json
import os
import sys
import threading
from pathlib import Path
from uuid import uuid4

import bpy


def main():
    sys.path.insert(0, os.environ["BLENDER_LAB_ADDON"])
    try:
        from blender_mcp_addon import mcp_to_blender_server as bridge
    finally:
        sys.path.pop(0)

    if not bpy.app.online_access:
        raise RuntimeError("The pinned Lab bridge requires online access.")
    if bpy.app.background:
        key = os.environ["MODEL_TO_PRINT_HOST_ID"]
        record = Path(os.environ["MODEL_TO_PRINT_READY"])
        if sys.argv[-3:-1] == ["--", "--new-design"]:
            path = Path(sys.argv[-1])
            if bpy.data.filepath or path.exists() or path.parent != record.parent:
                raise RuntimeError("Expected a fresh private design destination.")
            bpy.ops.wm.read_factory_settings(use_empty=True)
            units = bpy.context.scene.unit_settings
            units.system = "METRIC"
            units.scale_length = 0.001
            units.length_unit = "MILLIMETERS"
            if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(path)):
                raise RuntimeError("Could not initialize the private design.")
    else:
        key = os.environ["MODEL_TO_PRINT_HOST_ID"] = uuid4().hex
        folder = Path(os.environ["MODEL_TO_PRINT_STATE"]) / "instances"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        record = folder / (key + ".json")

    bridge.start("127.0.0.1", 0)
    # Lab v1.0.3 start() has no return value. Read the port after bind/listen.
    port = bridge._state.sock.getsockname()[1]
    temp = record.with_suffix(".tmp")
    temp.write_text(json.dumps({"pid": os.getpid(), "port": port, "host": key}), encoding="utf8")
    temp.replace(record)
    if not bpy.app.background:
        atexit.register(record.unlink, missing_ok=True)

        def poll():
            bridge.poll()
            return 0.1

        bpy.app.timers.register(poll, persistent=True)
        return

    # Only the launching client holds the write end. EOF also covers a crash.
    done = threading.Event()

    def wait_for_close():
        try:
            sys.stdin.buffer.read(1)
        finally:
            done.set()

    threading.Thread(target=wait_for_close, daemon=True).start()
    try:
        while not done.is_set():
            bridge.poll_blocking(0.1)
    finally:
        bridge.stop()


if __name__ == "__main__":
    main()
