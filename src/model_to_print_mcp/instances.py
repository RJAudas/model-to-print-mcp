"""Resolve trusted Blender projects and own one live reservation per MCP connection."""

import asyncio
import json
import os
import subprocess
import tempfile
from contextlib import AsyncExitStack, ExitStack, asynccontextmanager
from pathlib import Path
from uuid import uuid4

from .blender.lease import Busy, reserve, stamp
from .quiet import command
from .settings import state_directory
from .standalone import regular


def alive(pid):
    if os.name == "nt":
        import win32api
        import win32con
        import win32event

        try:
            handle = win32api.OpenProcess(win32con.SYNCHRONIZE, False, pid)
        except win32api.error as exc:
            if exc.winerror == 87:  # ERROR_INVALID_PARAMETER, PID no longer exists
                return False
            raise
        try:
            return win32event.WaitForSingleObject(handle, 0) == win32event.WAIT_TIMEOUT
        finally:
            handle.Close()
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def projects():
    """Only enumerate ordinary files directly inside an operator-selected directory."""
    folder = Path(os.environ["MODEL_TO_PRINT_PROJECTS"])
    if (
        not folder.is_absolute()
        or not folder.name
        or ".." in folder.parts
        or str(folder).startswith(("\\\\", "//"))
    ):
        raise ValueError("Use a trusted local MODEL_TO_PRINT_PROJECTS directory.")
    if os.name == "nt":
        import win32file

        if win32file.GetDriveType(folder.anchor) == win32file.DRIVE_REMOTE:
            raise ValueError("Use a local project directory.")
    for parent in [*reversed(folder.parents), folder]:
        regular(parent, directory=True)
    choices = []
    for path in folder.iterdir():
        if path.suffix.lower() == ".blend":
            regular(path, directory=False)
            choices.append(path)
    return choices


def endpoints(automatic):
    ports = {}
    if automatic:
        for record in (state_directory() / "instances").glob("*.json"):
            data = json.loads(record.read_bytes())
            if alive(data["pid"]):
                ports[data["port"]] = data
    if not automatic or "BLENDER_MCP_PORT" in os.environ:
        ports.setdefault(int(os.getenv("BLENDER_MCP_PORT", "9876")), None)
    return ports


def matches(info, *, project=None, scene=None, pid=None):
    return (
        (project is None or os.path.normcase(Path(info["file"]).name) == os.path.normcase(project))
        and (scene is None or info["scene"] == scene)
        and (pid is None or info["pid"] == pid)
    )


def select(live, saved, *, project=None, scene=None, pid=None):
    """Prefer live edits. Never resolve a busy or ambiguous live match by loading a copy."""
    if project is not None and (not project or Path(project).name != project):
        raise ValueError("Use the Blender filename without a path.")
    files = [p for p in saved if project is None or Path(project) == Path(p.name)]
    opened = [item for item in live if matches(item, project=project)]
    if opened:
        choices = [s for s in opened if matches(s, scene=scene, pid=pid)]
        if len(choices) == 1:
            if project and files and not pid and Path(choices[0]["file"]) not in files:
                raise ValueError(
                    "Ambiguous project. A different live file has this name. "
                    f"Specify pid {choices[0]['pid']} for {choices[0]['file']} "
                    "or disconnect it before loading the saved project."
                )
            return choices[0]
        if choices:
            names = [(s["blender"], s["pid"], s["file"], s["scene"]) for s in choices]
            raise ValueError(f"Ambiguous project. Specify project, scene or pid from {names}.")
        raise ValueError("The live Blender project does not match the requested scene or pid.")
    if pid is not None or not files:
        raise ValueError("No matching live Blender instance or trusted project.")
    if len(files) > 1:
        raise ValueError(
            f"Ambiguous project. Specify project from {sorted(p.name for p in files)}."
        )
    return files[0]


@asynccontextmanager
async def dedicated(path):
    """A factory profile, ephemeral loopback listener and private shutdown pipe."""
    binary = Path(os.getenv("BLENDER_EXE", ""))
    addon = Path(os.getenv("BLENDER_LAB_ADDON", ""))
    if not (
        binary.is_absolute()
        and binary.is_file()
        and addon.is_absolute()
        and (addon / "blender_mcp_addon/cli.py").is_file()
    ):
        raise ValueError("Configure BLENDER_EXE and the pinned BLENDER_LAB_ADDON.")
    with tempfile.TemporaryDirectory(prefix="model-to-print-") as folder:
        root = Path(folder)
        ready = root / "ready.json"
        receipt = root / "launch.jsonl"
        env = dict(
            os.environ,
            TEMP=folder,
            TMP=folder,
            TMPDIR=folder,
            MODEL_TO_PRINT_READY=str(ready),
            MODEL_TO_PRINT_HOST_ID=uuid4().hex,
            BLENDER_USER_RESOURCES=folder,
        )
        for key in ("CONFIG", "SCRIPTS", "EXTENSIONS"):
            target = root / key.lower()
            target.mkdir()
            env["BLENDER_USER_" + key] = str(target)
        script = Path(__file__).with_name("blender") / "host.py"
        args = [
            str(binary),
            "-b",
            "--threads",
            "2",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "2",
            "--online-mode",
            *([str(path)] if path is not None else []),
            "--python",
            str(script),
        ]
        if path is None:
            blank = root / "New design.blend"
            args.extend(["--", "--new-design", str(blank)])
        with (root / "host.log").open("xb") as log:
            proc = await asyncio.create_subprocess_exec(
                *command(args, receipt),
                cwd=root,
                env=env,
                stdin=subprocess.PIPE,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            try:
                async with asyncio.timeout(35):
                    while not ready.is_file():
                        if proc.returncode is not None:
                            raise ConnectionError("Dedicated Blender failed to start.")
                        await asyncio.sleep(0.05)
                record = json.loads(ready.read_bytes())
                pid = proc.pid
                if os.name == "nt":
                    pid = json.loads(receipt.read_bytes().splitlines()[0])["pid"]
                if record["pid"] != pid or record["host"] != env["MODEL_TO_PRINT_HOST_ID"]:
                    raise ConnectionError("Unexpected dedicated Blender process.")
                if path is None:
                    record["file"] = blank
                yield record
            finally:
                proc.stdin.close()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=8)
                except TimeoutError:
                    proc.kill()
                    await proc.wait()


class Router:
    """All callers are serialized by Session. Only an inspection can obtain a lease."""

    def __init__(self, factory, lease_root=None):
        self.factory = factory
        self.lease_root = lease_root
        self.lease = ExitStack()
        self.resources = AsyncExitStack()
        self.owner = AsyncExitStack()
        self.private = None
        self.claim = None
        self.bridge = None
        self.watcher = None

    async def discover(self, stack, port, record):
        if not 1 <= port <= 65535:
            raise ValueError("Invalid Lab port.")
        bridge = self.factory(port)
        stack.push_async_callback(bridge.close)
        info = await bridge.call("probe")
        if record and (info["host"] != record["host"] or info["pid"] != record["pid"]):
            raise ConnectionError("The registered Blender endpoint changed.")
        if not alive(info["pid"]):
            raise ConnectionError("The Blender instance exited.")
        return bridge, info

    async def choose(self, stack, selectors):
        automatic = "MODEL_TO_PRINT_PROJECTS" in os.environ
        live = []
        for port, record in endpoints(automatic).items():
            live.append(await self.discover(stack, port, record))
        saved = projects() if automatic else []
        choice = select([info for _, info in live], saved, **selectors)
        selected = None
        for bridge, info in live:
            if info is choice:
                selected = bridge
            else:
                await bridge.close()
        return selected, choice

    async def bind(self, selectors, *, new_design=False):
        async with AsyncExitStack() as host, AsyncExitStack() as stack:
            bridge, choice = (None, None) if new_design else await self.choose(stack, selectors)
            record = None
            if bridge is None:
                before = stamp(choice)
                record = await host.enter_async_context(dedicated(choice))
                if new_design:
                    choice = record["file"]
                    before = stamp(choice)
                bridge, info = await self.discover(stack, record["port"], record)
                if (
                    not info["background"]
                    or Path(info["file"]) != choice
                    or before != info["stamp"]
                    or not matches(info, **selectors)
                ):
                    raise ConnectionError(
                        "Dedicated Blender loaded an unexpected project or scene."
                    )
                choice = info
            # Keep the source bound until its replacement is ready and reserved.
            with ExitStack() as lease:
                try:
                    claim = lease.enter_context(reserve(choice, self.lease_root))
                except Busy as exc:
                    raise ValueError(str(exc)) from exc
                if new_design:
                    await self.call("validate")
                    await self.close()
                self.lease = lease.pop_all()
            self.claim = claim
            self.bridge = bridge
            if record is not None:
                self.private = record
                self.owner = host.pop_all()
            self.resources = stack.pop_all()
            self.watcher = asyncio.create_task(self.watch(choice["pid"]))

    async def watch(self, pid):
        while alive(pid):
            await asyncio.sleep(0.5)
        # Keep the failed binding until a request observes the loss.
        self.lease.close()

    async def call(self, action, **payload):
        source = payload.pop("new_design_from", None)
        if source is not None:
            if action != "inspect" or any(v is not None for v in payload.values()):
                raise ValueError("Use new_design_from alone after inspecting the unsaved scene.")
            current = self.claim and self.claim["identity"]
            if not current or current["file"] or current["target_id"] != source:
                raise ValueError("Expected the current unsaved scene's target_id.")
            await self.call("validate")
            await self.bind({}, new_design=True)
        elif self.claim is None:
            if action != "inspect":
                raise ConnectionError("Inspect the intended Blender project first.")
            await self.bind(payload)
        try:
            if self.watcher.done():
                raise ConnectionError("Blender exited.")
            if self.bridge is None:
                if action != "inspect":
                    raise ConnectionError("Inspect the private Blender project again.")
                bridge, info = await self.discover(
                    self.resources, self.private["port"], self.private
                )
                # Probing again can see a replacement on disk while Blender still
                # has the old scene in memory. Never adopt a new stamp here.
                if info != self.claim["identity"]:
                    raise ConnectionError(
                        "The private project changed since launch. "
                        "Start a fresh session for the new file."
                    )
                self.bridge = bridge
            if action == "inspect" and not matches(self.claim["identity"], **payload):
                await self.bridge.call("validate", claim=self.claim)
                raise ValueError("This session already owns a different Blender target.")
            data = await self.bridge.call(action, claim=self.claim, **payload)
        except ValueError:
            raise  # A normal modeling refusal leaves the target intact.
        except BaseException:
            if self.private and not self.watcher.done():
                # Keep the private process, its unsaved work and its original
                # reservation. Only an explicit inspection may reopen Lab.
                self.bridge = None
                await self.resources.aclose()
            else:
                await self.close()
            raise
        if action == "inspect":
            data["_leased"] = True
        return data

    async def close(self):
        if self.watcher is not None:
            self.watcher.cancel()
            await asyncio.gather(self.watcher, return_exceptions=True)
            self.watcher = None
        self.claim = None
        self.private = None
        async with self.owner, self.resources:
            self.lease.close()
