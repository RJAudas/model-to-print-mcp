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
from .instances import Router

LIVE_TOOL = "execute_blender_code"


def program(action, payload, claim=None):
    data = json.dumps([action, payload], allow_nan=False).encode()
    encoded = None if action == "validate" else base64.b64encode(data).decode("ascii")
    proof = base64.b64encode(json.dumps(claim, allow_nan=False).encode()).decode("ascii")
    folder = files(__package__ + ".blender")
    source = "\n".join(
        folder.joinpath(n).read_text(encoding="utf8")
        for n in (
            "core.py",
            "parts.py",
            "assembly.py",
            "supports.py",
            "pose_review.py",
            "rig.py",
            "lease.py",
        )
    )
    return source + (
        f"\nresult = guarded(identity, run_request, {encoded!r}, "
        f"json.loads(base64.b64decode('{proof}')))\n"
    )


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
        if value.get("stale"):
            raise ConnectionError("Blender instance, project or reservation changed.")
        raise ValueError(str(value.get("error", "Blender refused the request.")))
    if not isinstance(value.get("data"), dict):
        raise ConnectionError("Invalid Blender data.")
    return value["data"]


class Lab:
    def __init__(self, session):
        self.session = session

    async def call(self, action, *, claim=None, **payload):
        evidence = current.get()
        capture = (
            evidence
            and action in ("check", "motion", "model_supports")
            and evidence.source["check"] != "export"
        )
        if capture:
            payload["capture"] = True
        source = program(action, payload, claim)
        async with asyncio.timeout(70):
            reply = await self.session.call_tool(LIVE_TOOL, {"code": source})
        result = unpack(reply)
        if capture:
            if action == "model_supports" and any(
                p["posts"] for p in result.get("plans", {}).values()
            ):
                evidence.views.pop("model", None)
            if view := result.pop("_view", None):
                if "parts" in result:
                    view["names"] = {k: part["name"] for k, part in result["parts"].items()}
                evidence.model(view)
        return result


class LazyLab:
    """Share one bridge across the serialized requests of a live Session."""

    def __init__(self, factory):
        self.factory = factory
        self.task = None
        self.connection = None
        self.failure = None
        self.ready = asyncio.Event()
        self.stop = asyncio.Event()

    async def serve(self):
        # The stdio and ClientSession cancel scopes must exit in the same
        # task that entered them. MCP requests each run in a different task.
        try:
            async with self.factory() as connection:
                self.connection = connection
                self.ready.set()
                await self.stop.wait()
        except Exception as exc:
            if self.stop.is_set():
                raise
            # Keep startup and transport failures local to the live tools.
            self.failure = exc
        finally:
            self.connection = None
            self.ready.set()

    async def call(self, action, **payload):
        # A failed initial connection can retry. A bound transport must report
        # its loss so Session retires every job before a new inspection.
        if self.task is None or (
            self.task.done() and action == "inspect" and "claim" not in payload
        ):
            self.failure = None
            self.ready.clear()
            self.task = asyncio.create_task(self.serve())
        await self.ready.wait()
        if self.connection is None:
            raise ConnectionError(
                "Blender Lab unavailable. Check BLENDER_LAB_EXE, the pinned Lab version, "
                "BLENDER_MCP_PORT and the Blender add-on."
            ) from self.failure
        return await self.connection.call(action, **payload)

    async def close(self):
        if self.task is not None:
            self.stop.set()
            await self.task


@asynccontextmanager
async def bridge(port):
    exe = Path(os.environ["BLENDER_LAB_EXE"])
    if not exe.is_absolute() or not exe.is_file():
        raise RuntimeError("BLENDER_LAB_EXE must point to the Lab server executable.")
    env = {
        "BLENDER_MCP_HOST": "127.0.0.1",
        "BLENDER_MCP_PORT": str(port),
    }
    params = StdioServerParameters(command=str(exe), env=env)
    async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as session:
        async with asyncio.timeout(20):
            await session.initialize()
            validate_schema((await session.list_tools()).tools)
        yield Lab(session)


@asynccontextmanager
async def connect(*, lease_root=None):
    router = Router(lambda port: LazyLab(lambda: bridge(port)), lease_root)
    try:
        yield router
    finally:
        await router.close()
