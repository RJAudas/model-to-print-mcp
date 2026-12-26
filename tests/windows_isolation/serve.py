"""Serve exactly one pinned modeling route over stdio inside a disposable MXC job."""

import asyncio
import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SOURCE = Path(os.environ["MTP_BASE_SOURCE"])
sys.path[:0] = [str(SOURCE), str(HERE), os.environ["MTP_LAB_MCP"]]
sys.path.append(os.environ["MTP_DEPENDENCIES"])
from blmcp import main as lab_main
from blmcp.tools_helpers import connection
from client import FastMCP, PipeLoop, check, connect, execute_blender_code, lab, send, server
from slicing import submit

from model_to_print_mcp import studio


class Policy(asyncio.WindowsProactorEventLoopPolicy):
    _loop_factory = PipeLoop


def serve(proc, direct):
    lock = threading.Lock()

    def transport(code, strict_json):
        with lock:
            return send(proc, code, strict_json)

    def controls():
        control = Path("observe")
        while proc.poll() is None:
            if control.exists():
                key, move = json.loads(control.read_bytes())
                control.unlink()
                response = transport(f"import scene\nresult=scene.observe({bool(move)})", False)
                temp = Path("observation.tmp")
                temp.write_text(json.dumps(response["result"]))
                temp.replace(f"observe-{int(key)}.json")
            threading.Event().wait(0.1)

    @asynccontextmanager
    async def bridge(port):
        internal = FastMCP("private-lab")
        execute_blender_code.register(internal)
        async with connect(internal) as client:
            lab.validate_schema((await client.list_tools()).tools)
            yield lab.Lab(client)

    code = (
        f"import sys\nsys.path.insert(0, {str(HERE)!r})\n"
        "import boundary, bpy\nresult=boundary.check()\n"
        "result['version']=bpy.app.version_string\n"
    )
    observed = transport(code, False)["result"]
    if observed["pid"] != proc.pid or observed["version"] != "5.3.1":
        raise RuntimeError("Wrong Blender host.")
    data = {"lab": observed, "server": check()}
    Path("boundary.json").write_text(json.dumps(data))
    threading.Thread(target=controls, daemon=True).start()
    with (
        patch.object(studio, "run", submit),
        patch.object(connection, "send_code", transport),
        patch.object(execute_blender_code, "send_code", transport),
        patch.object(lab, "bridge", bridge),
    ):
        if direct:
            sys.argv = ["blender-mcp"]
            lab_main()
        else:
            server.mcp.run(transport="stdio")


if __name__ == "__main__":
    if not Path(server.__file__).resolve().is_relative_to(SOURCE):
        raise RuntimeError("Unpinned server.")
    asyncio.set_event_loop_policy(Policy())
    with subprocess.Popen(
        sys.argv[2:],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as blender:
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(serve, blender, sys.argv[1] == "lab").result()
            blender.stdin.close()
            if blender.wait(timeout=8):
                raise RuntimeError("Blender failed.")
        finally:
            if blender.poll() is None:
                blender.kill()
