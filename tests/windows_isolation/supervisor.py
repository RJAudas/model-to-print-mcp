"""Run only the fixed MXC broker on a new, noninteractive job desktop."""

import shutil
import sys
from pathlib import Path

import win32api
import win32con
import win32security as security

from model_to_print_mcp.quiet import supervise


def attributes():
    token = security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    owner = security.GetTokenInformation(token, security.TokenUser)[0]
    sid = security.ConvertSidToStringSid(owner)
    # Only this new desktop. Packaged processes need to read/write desktop objects
    # and create windows and menus (0x87). No switching, hooks, or recording.
    acl = f"D:P(A;;GA;;;{sid})(A;;0x87;;;S-1-15-2-1)"
    sa = security.SECURITY_ATTRIBUTES()
    sa.SECURITY_DESCRIPTOR = security.ConvertStringSecurityDescriptorToSecurityDescriptor(acl, 1)
    return sa


if __name__ == "__main__":
    folder = Path(__file__).resolve().parent
    if sys.argv[1] == "--app-server":
        # Only the trusted runner constructs these arguments.
        log = Path(sys.argv[2]).resolve()
        args = [shutil.which("codex"), "app-server", "--stdio", *sys.argv[3:]]
    else:
        log = Path(sys.argv[1]).resolve()
        broker = folder / "bin/Release/net10.0/Isolation.dll"
        args = [shutil.which("dotnet"), str(broker.resolve(strict=True)), str(log)]
        if len(sys.argv) == 3:
            args.append(str(Path(sys.argv[2]).resolve(strict=True)))
    sys.exit(supervise(log, args, desktop_attributes=attributes()))
