"""One engineering MCP replay. Keep Windows wakeups and Blender traffic on private pipes."""

import _winapi
import asyncio
import json
import os
import subprocess
import sys
from asyncio.windows_utils import PipeHandle, pipe
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session as connect

from model_to_print_mcp import lab, server

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, os.environ["MTP_LAB_MCP"])
sys.path.append(os.environ["MTP_DEPENDENCIES"])
from blmcp.tools import execute_blender_code
from boundary import check


class Writer(PipeHandle):
    def send(self, data):
        _winapi.WriteFile(self.fileno(), data)


class PipeLoop(asyncio.ProactorEventLoop):
    # Python 3.12 normally allocates a TCP socket pair for thread wakeups.
    def _make_self_pipe(self):
        reader, writer = pipe(overlapped=(True, False))
        self._ssock, self._csock = PipeHandle(reader), Writer(writer)
        self._internal_fds += 1


def send(proc, code, strict_json):
    request = {"type": "execute", "code": code, "strict_json": strict_json}
    proc.stdin.write(json.dumps(request).encode() + b"\n")
    proc.stdin.flush()
    for line in proc.stdout:
        if line.startswith(b"MTP_REPLY "):
            return json.loads(line.removeprefix(b"MTP_REPLY "))
    raise RuntimeError("No reply from Blender.")


async def replay(proc, report):
    direct = FastMCP("lab-pipe-test")
    execute_blender_code.register(direct)

    def transport(code, strict_json):
        return send(proc, code, strict_json)

    @asynccontextmanager
    async def pipe_bridge(port):
        async with connect(direct) as client:
            lab.validate_schema((await client.list_tools()).tools)
            yield lab.Lab(client)

    with patch.object(execute_blender_code, "send_code", transport):
        async with connect(direct) as client:
            code = (
                f"import sys\nsys.path.insert(0, {str(HERE)!r})\n"
                "import boundary, bpy\nresult = boundary.check()\n"
                "result['version'] = bpy.app.version_string"
            )
            response = await client.call_tool("execute_blender_code", {"code": code})
            if response.isError or response.structuredContent["status"] != "ok":
                raise RuntimeError(response)
            data = report["lab"] = response.structuredContent["result"]
            if data["pid"] != proc.pid or data["version"] != "5.3.1":
                raise RuntimeError("Wrong Lab host.")
        with patch.object(lab, "bridge", pipe_bridge):
            async with connect(server.mcp) as client:
                report["tools"] = sorted(t.name for t in (await client.list_tools()).tools)
                response = await client.call_tool("inspect_scene", {})
                if response.isError:
                    raise RuntimeError(response)
                scene = response.structuredContent
                if not (
                    scene["pid"] == proc.pid
                    and scene["scene"] == "Print Bench"
                    and Path(scene["file"]) == Path.cwd() / "Bench.blend"
                    and scene["mode"] == "OBJECT"
                    and scene["background"]
                    and scene["system"] == "METRIC"
                    and abs(scene["scale"] - 0.001) < 1e-9
                ):
                    raise RuntimeError("Unexpected Blender instance.")
                selected = [
                    (o["name"], o["dimensions_mm"]) for o in scene["objects"] if o["selected"]
                ]
                if selected != [("Bracket", [16, 12, 4])] or scene["count"] != 5:
                    raise RuntimeError("Unexpected geometry.")
                report["inspection"] = selected


def main():
    report = {"python": check()}
    child = subprocess.check_output(
        [sys.executable, "-I", "-B", str(HERE / "boundary.py")], timeout=5
    )
    report["child"] = json.loads(child)
    print(json.dumps(report), flush=True)
    with subprocess.Popen(
        sys.argv[1:],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as proc:
        try:
            # No signal wakeup descriptor on a worker thread.
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(asyncio.run, replay(proc, report), loop_factory=PipeLoop).result()
            proc.stdin.close()
            if proc.wait(timeout=8):
                raise RuntimeError("Blender exit failed.")
        finally:
            if proc.poll() is None:
                proc.kill()
    # A bounded sleeper proves job teardown also reaches a live descendant.
    sleeper = subprocess.Popen(
        [sys._base_executable, "-I", "-B", HERE / "boundary.py", "--hold"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if json.loads(sleeper.stdout.readline())["pid"] != sleeper.pid or sleeper.poll() is not None:
        raise RuntimeError("No live descendant to verify cleanup.")
    report["cleanup_pid"] = sleeper.pid
    Path("checks.json").write_text(json.dumps(report))


if __name__ == "__main__":
    main()
