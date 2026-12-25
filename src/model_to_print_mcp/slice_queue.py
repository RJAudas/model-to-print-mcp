"""One cross-process Studio slot per local user, independent of the bridge journal."""

import time
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from pathlib import Path
from uuid import uuid4

from filelock import FileLock, Timeout

from .validation.slice import SliceError

cancelled = ContextVar("cancelled", default=None)


def check_cancelled():
    stop = cancelled.get()
    if stop is not None and stop.is_set():
        raise SliceError("Slice cancelled.")


@contextmanager
def slot(*, wait=80, root=None):
    """Hold a ticket for the entire batch. An exited process releases its lease."""
    root = root or Path.home() / ".model-to-print-queue"
    root.mkdir(exist_ok=True, mode=0o700)
    ticket = root / f"{time.time_ns():020d}-{uuid4().hex}.ticket"
    deadline = time.monotonic() + wait
    try:
        with FileLock(str(ticket) + ".lock"):
            ticket.touch(exist_ok=False)
            while True:
                check_cancelled()
                for other in sorted(root.glob("*.ticket")):
                    if other >= ticket:
                        # Enforce exclusion even if the system clock changed.
                        try:
                            gate = FileLock(root / "studio.lock")
                            gate.acquire(timeout=0)
                        except Timeout:
                            break
                        try:
                            check_cancelled()
                            yield
                        finally:
                            gate.release()
                        return
                    try:
                        with FileLock(str(other) + ".lock", timeout=0):
                            other.unlink(missing_ok=True)
                    except Timeout:
                        break
                if time.monotonic() >= deadline:
                    raise SliceError("Studio queue timed out before launch.")
                time.sleep(0.05)
    finally:
        # A waiter may already be reclaiming this ticket on Windows.
        with suppress(OSError):
            ticket.unlink(missing_ok=True)
            Path(str(ticket) + ".lock").unlink(missing_ok=True)
