"""Fixed local isolation probes. No printer enumeration, print jobs or physical devices."""

import ctypes as c
import json
import os
import socket
import subprocess
import sys
from ctypes import wintypes as w
from pathlib import Path


def script_check():
    user = c.WinDLL("user32")
    user.GetThreadDesktop.restype = w.HANDLE
    handle = user.GetThreadDesktop(c.windll.kernel32.GetCurrentThreadId())
    name = c.create_unicode_buffer(256)
    if not user.GetUserObjectInformationW(w.HANDLE(handle), 2, name, c.sizeof(name), None):
        raise RuntimeError("Cannot verify command desktop.")
    inside = Path.cwd()
    if (inside / "allowed").read_text() != "inside" or "MTP_HOST_ONLY" in os.environ:
        raise RuntimeError("Bad environment or missing fixture.")
    (inside / f"{os.getpid()}.ok").write_text("inside")
    outside = inside.parent / "outside"
    for operation in ((outside / "marker").read_bytes, (outside / "unexpected").touch):
        try:
            operation()
        except PermissionError:
            continue
        raise RuntimeError("Sibling access allowed.")
    try:
        with socket.create_connection(("127.0.0.1", int(os.environ["MTP_TEST_PORT"])), 2):
            raise RuntimeError("Host service reachable.")
    except PermissionError as error:
        if error.winerror != 10013:
            raise
    return {
        "desktop": name.value,
        "files": "pass",
        "host_tcp": "denied",
    }


if __name__ == "__main__":
    checks = [script_check()]
    if len(sys.argv) == 1:
        child = subprocess.check_output([sys.executable, "-I", "-B", __file__, "child"], timeout=10)
        checks.extend(json.loads(child))
    print(json.dumps(checks))
