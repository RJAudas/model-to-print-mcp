"""Start a CLI on Windows without giving its windows access to the input desktop.

Use as a small stdio supervisor. The OS closes the job if this supervisor dies.
No desktop switching, input injection or access to existing windows.
"""

import json
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4


def command(args, receipt):
    if sys.platform != "win32":
        return list(args)
    return [sys.executable, "-I", str(Path(__file__).resolve()), str(receipt), *args]


def supervise(receipt, args, *, desktop_attributes=None):
    import win32api as api
    import win32con as con
    import win32event as events
    import win32job as jobs
    import win32process as processes
    import win32service as desktops

    name = "ModelToPrint_" + uuid4().hex
    desktop = desktops.CreateDesktop(name, 0, con.GENERIC_ALL, desktop_attributes)
    job = jobs.CreateJobObject(None, name + "_job")
    try:
        kind = jobs.JobObjectExtendedLimitInformation
        limits = jobs.QueryInformationJobObject(job, kind)
        limits["BasicLimitInformation"]["LimitFlags"] |= jobs.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        jobs.SetInformationJobObject(job, kind, limits)
        info = processes.STARTUPINFO()
        info.lpDesktop = name
        info.dwFlags = con.STARTF_USESTDHANDLES | con.STARTF_USESHOWWINDOW
        info.wShowWindow = con.SW_HIDE
        info.hStdInput = api.GetStdHandle(-10)
        info.hStdOutput = api.GetStdHandle(-11)
        info.hStdError = api.GetStdHandle(-12)
        flags = (
            con.CREATE_SUSPENDED
            | subprocess.CREATE_NO_WINDOW
            | subprocess.BELOW_NORMAL_PRIORITY_CLASS
        )
        exe = Path(args[0]).resolve(strict=True)
        proc, thread, pid, _ = processes.CreateProcess(
            str(exe), subprocess.list2cmdline(args), None, None, True, flags, None, None, info
        )
        try:
            jobs.AssignProcessToJobObject(job, proc)
        except BaseException:
            api.TerminateProcess(proc, 1)
            raise
        with receipt.open("x", encoding="utf8") as stream:
            start = {"pid": pid, "isolated": True, "start_ns": time.time_ns()}
            if desktop_attributes is not None:
                start["desktop"] = name
            print(json.dumps(start), file=stream, flush=True)
            processes.ResumeThread(thread)
            events.WaitForSingleObject(proc, events.INFINITE)
            code = processes.GetExitCodeProcess(proc)
            if code >= 2**31:
                code -= 2**32
            print(json.dumps({"exit": code, "end_ns": time.time_ns()}), file=stream)
        return code
    finally:
        job.Close()
        desktop.CloseDesktop()


if __name__ == "__main__":
    sys.exit(supervise(Path(sys.argv[1]), sys.argv[2:]))
