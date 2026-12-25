"""Private inputs, process diagnostics and output lifetime for a Studio attempt."""

import json
import os
import shutil
import subprocess
import time
from contextlib import contextmanager, suppress
from pathlib import Path
from uuid import uuid4
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile
from zlib import error as CompressionError

from .settings import state_directory
from .validation.placement import UnverifiedPlacement, unverified
from .validation.slice import SliceError, positive_height, require_output
from .validation.walls import InterruptedWall


def valid_height(value):
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return False
    return positive_height(value)


def load_profiles(presets, work):
    """Use the exact validated mappings even if the configured files change later."""
    profiles = {}
    for kind in ("machine", "process", "filament"):
        try:
            name = f"{kind}.json"
            raw = (presets / name).read_bytes()
            data = json.loads(raw)
            if (
                not isinstance(data, dict)
                or data.get("type") != kind
                or not isinstance(data.get("name"), str)
                or not data["name"].strip()
                or data.get("inherits")
                or data.get("include")
                or kind == "process"
                and not valid_height(data.get("layer_height"))
            ):
                raise ValueError
            compatible = data.get("compatible_printers", [])
            if kind != "machine" and (
                not isinstance(compatible, list)
                or not all(isinstance(item, str) and item.strip() for item in compatible)
                or compatible
                and profiles["machine"]["name"] not in compatible
            ):
                raise ValueError
            profiles[kind] = data
            (work / name).write_bytes(raw)
        except (OSError, ValueError, RecursionError):
            raise SliceError(
                f"Check the resolved Studio {kind} profile and compatibility."
            ) from None
    return profiles


def run(studio, work, output, args, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise SliceError("Studio exceeded its slice budget.")
    since = output.stat().st_mtime_ns
    try:
        with (output / "stdout.log").open("xb") as out, (output / "stderr.log").open("xb") as err:
            result = subprocess.run(
                [
                    str(studio),
                    "--debug",
                    "2",
                    "--orient",
                    "0",
                    "--outputdir",
                    str(output),
                    *map(str, args),
                ],
                cwd=output,
                check=False,
                timeout=remaining,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                env=dict(os.environ, APPDATA=str(work), LOCALAPPDATA=str(work)),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
    except subprocess.TimeoutExpired:
        raise SliceError("Studio timed out.") from None
    except (OSError, subprocess.SubprocessError):
        raise SliceError("Could not run Studio.") from None
    if result.returncode:
        # Windows reports negative Studio exit codes as unsigned DWORDs.
        status = result.returncode
        if 2**31 <= status < 2**32:
            status -= 2**32
        reason = f"Studio exited with status {status}."
        try:
            require_output(output / "result.json", "Studio report", since)
            data = json.loads((output / "result.json").read_bytes())
            code = data.get("return_code") if isinstance(data, dict) else None
            if type(code) is int and code and code != status:
                reason += f" Studio reported code {code}."
        except (OSError, ValueError, RecursionError):
            pass
        raise SliceError(reason)
    # A logging error must not replace a rejection in result.json.
    with suppress(OSError):
        (output / "status.txt").write_text("Studio exited with status 0.", encoding="utf8")


def keep_failure(work, output, reason):
    """Persist only the failed inputs and Studio diagnostics outside temporary staging."""
    failure = state_directory() / "studio-failures" / uuid4().hex
    failure.mkdir(parents=True)
    status = output / "status.txt"
    if status.is_file() and not status.is_symlink():
        reason = status.read_text(encoding="utf8") + "\n" + reason
    (failure / "status.txt").write_text(reason, encoding="utf8")
    for folder, names in (
        (output, ("stdout.log", "stderr.log", "result.json", "project.json")),
        (work, ("machine.json", "process.json", "filament.json")),
    ):
        for name in names:
            source = folder / name
            if source.is_file() and not source.is_symlink():
                shutil.copyfile(source, failure / name)


@contextmanager
def attempt(work, stage, records):
    with stage_errors(work, stage, records) as output:
        output.mkdir()
        # Read the file system's clock before Studio creates any outputs.
        yield output, output.stat().st_mtime_ns


@contextmanager
def stage_errors(work, stage, records):
    output = work / stage
    try:
        yield output
    except InterruptedWall:
        raise  # Only this result can trigger a seam retry.
    except (
        OSError,
        ValueError,
        LookupError,
        TypeError,
        ArithmeticError,
        AttributeError,
        BadZipFile,
        ParseError,
        CompressionError,
        RuntimeError,
        EOFError,
    ) as exc:
        # Do not propagate arbitrary paths, profile values, or subprocess text to MCP.
        cause = exc.__cause__ if isinstance(exc, UnverifiedPlacement) else exc
        reason = (
            str(cause) if isinstance(cause, SliceError) else "Invalid or incomplete Studio output."
        )
        message = f"Studio {stage} failed. {reason}"
        try:
            keep_failure(work, output, f"{message}\n{type(exc).__name__}: {exc}")
        except (OSError, ValueError):
            message += " Could not save private diagnostics."
        if isinstance(exc, UnverifiedPlacement):
            names = [Path(p["path"]).name for p in records]
            affected = [name for name in names if name in exc.names]
            number = exc.number if exc.number.isdecimal() else None
            raise unverified(number, affected, message) from None
        raise SliceError(message) from None
