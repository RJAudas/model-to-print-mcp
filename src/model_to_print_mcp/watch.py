"""Start an explicitly requested, independent Blender viewer for one build."""

import json
import os
import subprocess
import time
from pathlib import Path
from uuid import uuid4

from .settings import state_directory

BLENDER = Path(__file__).resolve().with_name("blender")


class Watch:
    def __init__(self, folder, process):
        self.folder = folder
        self.process = process

    def alive(self):
        return self.process.poll() is None

    def instructions(self):
        # Blender's bundled Python need not have the MCP package installed.
        helper = str(BLENDER / "core.py")
        return {
            "viewer_pid": self.process.pid,
            "custom_script_setup": (
                "from runpy import run_path\n"
                f"milestone = run_path({helper!r})['publisher']({str(self.folder)!r})"
            ),
            "usage": (
                "Built-in slides publish automatically. For custom Blender Python, run "
                "custom_script_setup once, then call milestone('Shell'), milestone('Lid'), "
                "etc. inside the build, including after the final detail. Use one writer. "
                "Pause and Resume are in the 3D Viewport header. Resume discards edits."
            ),
        }


def start(state):
    binary = Path(os.getenv("BLENDER_EXE", ""))
    if not binary.is_absolute() or not binary.is_file():
        raise ValueError("Set BLENDER_EXE to the trusted Blender executable to watch a build.")
    folder = state / "watch" / uuid4().hex
    folder.mkdir(parents=True, mode=0o700)
    env = dict(os.environ, BLENDER_USER_RESOURCES=str(folder))
    for name in ("CONFIG", "SCRIPTS", "EXTENSIONS"):
        path = folder / name.lower()
        path.mkdir()
        env["BLENDER_USER_" + name] = str(path)
    temp = folder / "temp"
    temp.mkdir()
    env.update(TMP=str(temp), TEMP=str(temp), TMPDIR=str(temp))
    # This is the requested interactive window. Never start Lab or register it
    # as a modeling target. Keep the MCP stdio pipes out of Blender.
    args = [
        str(binary),
        "--factory-startup",
        "--disable-autoexec",
        "--offline-mode",
        "--python-exit-code",
        "2",
        "--python",
        str(BLENDER / "viewer.py"),
        "--",
        str(folder),
    ]
    with (folder / "viewer.log").open("xb") as log:
        proc = subprocess.Popen(
            args,
            cwd=folder,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    deadline = time.monotonic() + 35
    while not (folder / "ready").exists():
        if proc.poll() is not None:
            raise RuntimeError(f"Preview startup failed. See {folder / 'viewer.log'}.")
        if time.monotonic() >= deadline:
            proc.terminate()
            proc.wait(timeout=5)
            raise RuntimeError(f"Preview startup timed out. See {folder / 'viewer.log'}.")
        time.sleep(0.1)
    return Watch(folder, proc)


if __name__ == "__main__":
    # Standalone custom builds can use the same viewer without a live Lab project.
    print(json.dumps(start(state_directory()).instructions(), indent=2))
