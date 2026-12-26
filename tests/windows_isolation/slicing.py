"""Run the pinned server's three local Studio stages on the same CLI as scripts."""

import json
import os
import queue
import re
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path


def submit(binary, folder, output, args, deadline):
    """Worker side. Only the staging directory name and the stage cross the boundary."""
    if str(binary) != os.environ["MODEL_TO_PRINT_STUDIO"] or "--slice" not in args:
        raise RuntimeError("Expected local slicing.")
    request = Path("slice-request")
    reply = Path("slice-result")
    temp = Path("slice-tmp")
    temp.write_text(json.dumps([folder.parent.name, output.name]))
    temp.replace(request)
    while time.monotonic() < deadline:
        if reply.exists():
            result = json.loads(reply.read_bytes())
            reply.unlink()
            (output / "stdout.log").write_text(result["stdout"], encoding="utf8")
            (output / "stderr.log").write_text(result["stderr"], encoding="utf8")
            if result["exitCode"]:
                raise RuntimeError("Background Studio failed.")
            return
        time.sleep(0.05)
    raise TimeoutError("Studio did not return a result.")


def command(client, exe, staging, stage):
    if not re.fullmatch(r"\.staging-[a-z0-9_]{8}", staging) or stage not in (
        "draft",
        "reopen",
        "rear",
    ):
        raise ValueError("Unknown Studio stage.")
    work = client / "exports" / staging
    folder = work / "studio"
    out = folder / stage
    if out.resolve(strict=True) != out:
        raise ValueError("Expected local staging folder.")
    cmd = [exe, "--datadir", "--sw-renderer", "--debug", "2", "--orient", "0", "--outputdir", out]
    if stage == "draft":
        (part,) = (work / "batch").glob("part-*.stl")
        if not re.fullmatch(r"part-[0-9]+\.stl", part.name):
            raise ValueError("Expected one selected part.")
        cmd += [
            "--load-settings",
            f"{folder / 'machine.json'};{folder / 'process.json'}",
            "--load-filaments",
            folder / "filament.json",
            "--arrange",
            "1",
            "--slice",
            "0",
            "--export-3mf",
            "draft.3mf",
            part,
        ]
    else:
        cmd += [
            "--arrange",
            "0",
            "--slice",
            "0",
            "--export-3mf",
            "slice.3mf",
            folder / f"{stage}.3mf",
        ]
    return list(map(str, cmd))


@contextmanager
def dispatcher(root, client, exe, port):
    from .session import app_args, protocol

    stop = threading.Event()
    errors = []

    def service():
        req = root / "modeling/slice-request"
        sequence = 0
        while not stop.wait(0.05):
            if not req.exists():
                continue
            sequence += 1
            stage = root / f"slice-{sequence}"
            stage.mkdir()
            try:
                data = json.loads(req.read_bytes())
                req.unlink()
                cmd = command(client, exe, *data)
                (stage / "command.json").write_text(json.dumps(cmd))
                args, _ = app_args(stage, client, None, port, "standard", exe)
                with protocol(args, client, stage / "app.log", mcp=False) as cli:
                    cli.request(
                        "initialize",
                        clientInfo={"name": "mtp_slice", "version": "1"},
                        capabilities={"experimentalApi": True},
                    )
                    cli.send({"method": "initialized"})
                    result = cli.request(
                        "command/exec",
                        cwd=str(client),
                        command=cmd,
                        timeoutMs=30000,
                        env={
                            k: str(client)
                            for k in ("APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR")
                        },
                    )
            except (
                ValueError,
                RuntimeError,
                OSError,
                subprocess.SubprocessError,
                queue.Empty,
            ) as exc:
                errors.append(exc)
                result = {"exitCode": 1, "stdout": "", "stderr": str(exc)}
            (stage / "result.json").write_text(json.dumps(result))
            temp = root / "modeling/return.tmp"
            temp.write_text(json.dumps(result))
            temp.replace(root / "modeling/slice-result")

    thread = threading.Thread(target=service, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(40)
    if errors:
        raise errors[0]
