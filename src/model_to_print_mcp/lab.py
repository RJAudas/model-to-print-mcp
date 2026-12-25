"""Only the bundled Blender program can cross the private Lab connection."""

import asyncio
import base64
import json
import os
from contextlib import asynccontextmanager
from importlib.resources import files
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .evidence import current

LIVE_TOOL = "execute_blender_code"


def program(action, payload):
    data = json.dumps([action, payload], allow_nan=False).encode()
    encoded = base64.b64encode(data).decode("ascii")
    folder = files(__package__ + ".blender")
    source = folder.joinpath("core.py").read_text(encoding="utf8")
    return source + "\nresult = run_request('" + encoded + "')\n"


def validate_schema(tools):
    for tool in tools:
        if tool.name == LIVE_TOOL:
            schema = tool.inputSchema
            if schema.get("properties", {}).get("code", {}).get("type") == "string" and schema.get(
                "required"
            ) == ["code"]:
                return
    raise RuntimeError("Incompatible Lab live tool. Check the pinned server and add-on.")


def unpack(reply):
    if reply.isError:
        raise ConnectionError("Lab call failed. Check the loopback bridge and add-on.")
    data = reply.structuredContent
    if not isinstance(data, dict) or data.get("status") != "ok":
        raise ConnectionError("Lab returned a failed or invalid operation.")
    value = data.get("result")
    if not isinstance(value, dict) or not isinstance(value.get("ok"), bool):
        raise ConnectionError("Missing or malformed Lab result.")
    if not value["ok"]:
        raise ValueError(str(value.get("error", "Blender refused the request.")))
    if not isinstance(value.get("data"), dict):
        raise ConnectionError("Invalid Blender data.")
    return value["data"]


class Lab:
    def __init__(self, session):
        self.session = session

    async def call(self, action, **payload):
        evidence = current.get()
        capture = (
            evidence and action in ("check", "motion") and evidence.source["check"] != "export"
        )
        if capture:
            payload["capture"] = True
        source = program(action, payload)
        async with asyncio.timeout(70):
            reply = await self.session.call_tool(LIVE_TOOL, {"code": source})
        result = unpack(reply)
        if capture and (view := result.pop("_view", None)):
            view["names"] = {k: part["name"] for k, part in result["parts"].items()}
            evidence.model(view)
        return result


@asynccontextmanager
async def connect():
    exe = Path(os.environ["BLENDER_LAB_EXE"])
    if not exe.is_absolute() or not exe.is_file():
        raise RuntimeError("BLENDER_LAB_EXE must point to the Lab server executable.")
    env = {
        "BLENDER_MCP_HOST": "127.0.0.1",
        "BLENDER_MCP_PORT": str(int(os.getenv("BLENDER_MCP_PORT", "9876"))),
    }
    params = StdioServerParameters(command=str(exe), env=env)
    async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as session:
        async with asyncio.timeout(20):
            await session.initialize()
            validate_schema((await session.list_tools()).tools)
        yield Lab(session)
