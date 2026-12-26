"""Cross-process leases shared by the MCP server and Blender's bundled Python."""

import hashlib
import os
from contextlib import ExitStack, contextmanager, suppress
from pathlib import Path
from uuid import uuid4


class Busy(Exception):
    pass


def lock(handle):
    handle.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (PermissionError, BlockingIOError) as exc:
        raise Busy("Another session owns this Blender instance or project.") from exc


@contextmanager
def locks(paths):
    # The OS releases each lock on close, including partial claims and crashes.
    # Never unlink shared lock files, which could leave two independently locked inodes.
    with ExitStack() as stack:
        for path in sorted(paths):
            lock(stack.enter_context(open(path, "a+b")))
        yield


def stamp(path):
    if not path:
        return None
    stat = os.stat(path)
    return [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns]


@contextmanager
def reserve(info, root=None):
    root = root or Path.home() / ".model-to-print-leases"
    root.mkdir(mode=0o700, exist_ok=True)
    keys = [f"pid-{info['pid']}"]
    if path := info["file"]:
        canonical = os.path.normcase(os.path.realpath(path))
        keys.append("path-" + hashlib.sha256(os.fsencode(canonical)).hexdigest())
        dev, inode, *_ = info["stamp"]
        if inode:
            keys.append(f"file-{dev}-{inode}")
    gates = [str(root / (key + ".operation")) for key in keys]
    ticket = root / (uuid4().hex + ".owner")
    with locks(root / (key + ".lock") for key in keys):
        # An interrupted MCP may still have a command running in Blender.
        with locks(gates):
            if stamp(info["file"]) != info["stamp"]:
                raise ConnectionError("The Blender project changed during inspection.")
        try:
            with ticket.open("xb") as stream:
                lock(stream)
                yield {"ticket": str(ticket), "gates": gates, "identity": info}
        finally:
            # A probe can still have the ticket open on Windows. An unlocked
            # leftover ticket is never accepted as proof.
            with suppress(PermissionError):
                ticket.unlink(missing_ok=True)


@contextmanager
def operation(claim):
    """Run in Blender, including for a request delayed past its client's death."""
    with locks(claim["gates"]):
        with open(claim["ticket"], "r+b") as stream:
            try:
                lock(stream)
            except Busy:
                pass  # Only the original MCP holds this unique ticket.
            else:
                raise ConnectionError("The session ended.")
        yield


def probe(identity):
    import bpy

    info = identity()
    # Blender clears the driver namespace on file load, even for the same path.
    info["load"] = bpy.app.driver_namespace.setdefault("_model_to_print_load", uuid4().hex)
    info["host"] = os.environ.get("MODEL_TO_PRINT_HOST_ID")
    info["stamp"] = stamp(info["file"])
    return info


def guarded(identity, run_request, encoded, claim):
    if claim is None:
        return {"ok": True, "data": probe(identity)}
    try:
        with operation(claim):
            if probe(identity) == claim["identity"]:
                if encoded is None:
                    return {"ok": True, "data": {}}
                return run_request(encoded)
    except (Busy, OSError):
        pass
    return {"ok": False, "stale": True}
