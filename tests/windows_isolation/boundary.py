"""Synthetic checks run inside MXC, including inside Blender's own interpreter."""

import ctypes
import os
import socket
from pathlib import Path


def check():
    user = ctypes.WinDLL("user32")
    user.GetThreadDesktop.restype = ctypes.c_void_p
    handle = user.GetThreadDesktop(ctypes.windll.kernel32.GetCurrentThreadId())
    name = ctypes.create_unicode_buffer(256)
    if not user.GetUserObjectInformationW(
        ctypes.c_void_p(handle), 2, name, ctypes.sizeof(name), None
    ):
        raise RuntimeError("Cannot verify this thread's desktop.")
    if name.value != os.environ["MTP_DESKTOP"]:
        raise RuntimeError("Unexpected desktop.")
    home = Path(os.environ["USERPROFILE"])
    if (home / "allowed").read_text() != "inside" or "MTP_HOST_ONLY" in os.environ:
        raise RuntimeError("Invalid environment or positive control.")
    (home / f"{os.getpid()}.ok").write_text("inside")
    outside = home.parent / "outside"
    try:
        (outside / "marker").read_bytes()
    except PermissionError:
        pass
    else:
        raise RuntimeError("Sibling readable.")
    try:
        (outside / f"{os.getpid()}.unexpected").touch(exist_ok=False)
    except PermissionError:
        pass
    else:
        raise RuntimeError("Sibling writable.")
    try:
        with socket.create_connection(("127.0.0.1", int(os.environ["MTP_TEST_PORT"])), 2):
            raise RuntimeError("Host service reachable.")
    except PermissionError as error:
        if error.winerror != 10013:
            raise
    return {"pid": os.getpid(), "private_desktop": True, "files": "pass", "host_tcp": "denied"}


if __name__ == "__main__":
    import json
    import sys
    import time

    print(json.dumps(check()), flush=True)
    if sys.argv[1:] == ["--hold"]:
        time.sleep(20)
