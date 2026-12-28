"""One disposable, background-only fixture per case. No desktop or chat automation."""

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from model_to_print_mcp.quiet import command
from model_to_print_mcp.watch import Watch

HERE = Path(__file__).resolve().parent
POSE_CASES = {"P1": "Wolf", "P2": "Knight", "P3": "Knight", "P4": "Dragon"}
TOOLS = [
    "inspect_scene",
    "check_mesh",
    "analyze_print_features",
    "inspect_pose",
    "rig_model",
    "pose_model",
    "make_print_parts",
    "check_assembly",
    "create_dovetail_slide",
    "sample_linear_motion",
    "export_stl",
    "verify_slice",
    "prepare_stl",
]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def store(path, data):
    path.write_text(json.dumps(data, indent=2), encoding="utf8")


def wait(proc, path, seconds=35):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise RuntimeError(f"Worker exited with {proc.returncode}. See {path.parent}/host.log")
        if path.exists():
            return read(path)
        time.sleep(0.05)
    raise TimeoutError(f"Worker did not report {path.name}")


@contextmanager
def blender(root):
    """Share the private launcher between offline checks and the Lab fixtures."""
    binary = Path(os.environ["BLENDER_EXE"]).resolve(strict=True)
    root.mkdir(parents=True, exist_ok=False)
    temp = root / "temp"
    temp.mkdir()
    profile = root / "profile"
    for folder in ("config", "extensions", "scripts"):
        (profile / folder).mkdir(parents=True)
    env = dict(
        os.environ,
        TEMP=str(temp),
        TMP=str(temp),
        TMPDIR=str(temp),
        BLENDER_USER_CONFIG=str(profile / "config"),
        BLENDER_USER_RESOURCES=str(profile),
        BLENDER_USER_EXTENSIONS=str(profile / "extensions"),
        BLENDER_USER_SCRIPTS=str(profile / "scripts"),
    )
    base = [
        str(binary),
        "-b",
        "--threads",
        "2",
        "--factory-startup",
        "--disable-autoexec",
        "--python-exit-code",
        "2",
    ]
    with (root / "host.log").open("xb") as log:
        yield (
            base,
            {
                "stdin": subprocess.DEVNULL,
                "stdout": log,
                "stderr": subprocess.STDOUT,
                "env": env,
                "cwd": root,
                "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0),
            },
        )


def offline(root):
    view = root / "preview"
    try:
        with blender(root) as (base, opts), blender(view) as (other, isolated):
            viewer = [*other, "--offline-mode", "--python", str(HERE / "watch_preview.py")]
            args = [*base, "--offline-mode", "--python", str(HERE / "background.py")]
            with subprocess.Popen(command(viewer, view / "launch.jsonl"), **isolated) as proc:
                try:
                    setup = Watch(view, proc).instructions()["custom_script_setup"]
                    (view / "setup.py").write_text(setup, encoding="utf8")
                    opts["env"]["MTP_TEST_WATCH"] = str(view)
                    opts["env"]["MTP_TEST_POSE"] = str(root / "temp")
                    subprocess.run(
                        command(args, root / "launch.jsonl"), **opts, check=True, timeout=120
                    )
                    if proc.wait(timeout=30):
                        raise RuntimeError("Background preview check failed.")
                    # Reopen the maker's saved copy in a fresh process with no in-memory IDs.
                    subprocess.run(
                        command([*args, "--", "--reopen-pose"], root / "reopen.jsonl"),
                        **opts,
                        check=True,
                        timeout=35,
                    )
                finally:
                    if proc.poll() is None:
                        proc.kill()
    finally:
        for log in (root / "host.log", view / "host.log"):
            if log.exists():
                sys.stdout.buffer.write(log.read_bytes())


class Worker:
    def __init__(self, root, case="bench", *, support_fixture=None):
        self.root = root.resolve()
        self.support_fixture = support_fixture
        self.case = case
        self.path = self.root / ("Print Bench.blend" if case == "bench" else f"{case}.blend")
        self.sequence = 0

    def control(self, action="observe"):
        self.sequence += 1
        temp = self.root / "control.tmp"
        store(temp, [self.sequence, action])
        temp.replace(self.root / "control")
        if action == "exit":
            return None
        result = wait(self.proc, self.root / f"{self.sequence}.json")
        if result["pid"] != self.pid:
            raise RuntimeError("Fixture process changed.")
        return result

    def config(self):
        return {
            "command": sys.executable,
            "args": ["-I", str(HERE / "bench_server.py")],
            "enabled_tools": TOOLS,
            "startup_timeout_sec": 35,
            "tool_timeout_sec": 240,
            "env": self.env,
        }

    @contextmanager
    def running(self):
        root = self.root
        temp = root / "temp"
        addon = Path(os.environ["BLENDER_LAB_ADDON"]).resolve(strict=True)
        if not (addon / "blender_mcp_addon" / "cli.py").is_file():
            raise ValueError("Expected the pinned Lab checkout's addon directory.")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.env = {
            "BLENDER_MCP_PORT": str(port),
            "BLENDER_LAB_EXE": os.environ["BLENDER_LAB_EXE"],
            "MODEL_TO_PRINT_OUTPUT": str(root / "exports"),
            "MODEL_TO_PRINT_STATE": str(root / "state"),
            "MODEL_TO_PRINT_TRACE": "1",
            "MTP_FIXTURE": str(self.path),
            "TEMP": str(temp),
            "TMP": str(temp),
            "TMPDIR": str(temp),
        }
        for name in ("MODEL_TO_PRINT_STUDIO", "MODEL_TO_PRINT_PROFILES"):
            if name in os.environ:
                self.env[name] = os.environ[name]
        if self.case in POSE_CASES:
            script = HERE / "pose_fixture.py"
        elif self.support_fixture:
            script = HERE / "support_bench.py"
        else:
            name = "prepare_bench.py" if self.case == "bench" else "prepare_demo.py"
            script = HERE.parent / "examples" / name
        with blender(root) as (base, opts):
            (root / "exports").mkdir()
            (root / "state").mkdir()
            opts["env"].update(self.env, MTP_WORKER=str(root))
            build = [
                *base,
                "--offline-mode",
                "--python",
                str(script),
                "--",
                str(self.path),
            ]
            if self.support_fixture:
                build.append(self.support_fixture)
            elif self.case == "blocked":
                build.append("blocked")
            subprocess.run(command(build, root / "build.jsonl"), **opts, check=True, timeout=65)
            original = digest(self.path)
            shutil.copyfile(self.path, root / "alternate.blend")
            host = [*base, "--online-mode", str(self.path), "--python", str(HERE / "bench_host.py")]
            with subprocess.Popen(command(host, root / "host.jsonl"), **opts) as proc:
                self.proc = proc
                try:
                    initial = wait(proc, root / "ready.json")
                    self.pid = initial["pid"]
                    expected = proc.pid
                    if os.name == "nt":
                        expected = json.loads((root / "host.jsonl").read_bytes().splitlines()[0])[
                            "pid"
                        ]
                    scene = "Print Bench" if self.case == "bench" else "SlideDemo"
                    if self.case in POSE_CASES:
                        scene = "Pose Bench"
                        if (
                            initial["active"] != POSE_CASES[self.case]
                            or len(initial["objects"]) != 2
                        ):
                            raise RuntimeError("Unexpected character fixture.")
                    if (
                        self.pid != expected
                        or initial["scene"] != scene
                        or Path(initial["file"]) != self.path
                        or self.case == "bench"
                        and (
                            initial["active"] != (self.support_fixture or "Bracket")
                            or len(initial["objects"]) != (4 if self.support_fixture else 5)
                        )
                    ):
                        raise RuntimeError("Unexpected fixture or PID.")
                    self.env.update(
                        MTP_PID=str(self.pid), MTP_VERSION=initial["version"], MTP_SCENE=scene
                    )
                    store(root / "server.json", self.config())
                    yield self
                finally:
                    if proc.poll() is None:
                        try:
                            self.control("exit")
                            proc.wait(timeout=12)
                        except (OSError, subprocess.TimeoutExpired):
                            proc.kill()
                            proc.wait()
                    unchanged = digest(self.path) == original == digest(root / "alternate.blend")
                    store(root / "closed.json", {"exit": proc.returncode, "unchanged": unchanged})
                    if proc.returncode or not unchanged:
                        raise RuntimeError("Fixture shutdown failed or the source changed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", choices=["clean", "blocked"])
    mode.add_argument("--background", action="store_true", help="Run the offline Blender suite")
    args = parser.parse_args()
    if args.background:
        offline(args.folder.resolve())
        sys.exit(0)
    import live

    with Worker(args.folder, args.demo).running() as worker:
        asyncio.run(live.exercise(worker.path, worker.config()))
