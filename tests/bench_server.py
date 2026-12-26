"""Test profile only. Pin the installed MCP server to one disposable Blender process."""

import os
from contextlib import asynccontextmanager
from pathlib import Path

from model_to_print_mcp import lab, server


class Pinned:
    def __init__(self, connection):
        self.connection = connection
        self.expected = Path(os.environ["MTP_FIXTURE"]).resolve(strict=True)
        self.target = None

    async def call(self, action, **kwargs):
        if action == "inspect":
            self.target = None
            data = await self.connection.call(action, **kwargs)
            if not (
                data["pid"] == int(os.environ["MTP_PID"])
                and data["background"]
                and data["blender"] == os.environ["MTP_VERSION"]
                and Path(data["file"]).resolve() == self.expected
                and data["scene"] == os.environ["MTP_SCENE"]
                and data["mode"] == "OBJECT"
                and data["system"] == "METRIC"
                and abs(data["scale"] - 0.001) < 1e-9
            ):
                raise ValueError("Wrong disposable test instance, project or units.")
            self.target = data["target_id"]
            return data
        if not self.target or kwargs.get("target") != self.target:
            raise ValueError("Inspect the disposable project before continuing.")
        return await self.connection.call(action, **kwargs)


@asynccontextmanager
async def pinned():
    # Keep this fixture's lock files private without redirecting the Studio queue.
    root = Path(os.environ["MODEL_TO_PRINT_STATE"]) / "leases"
    async with lab.connect(lease_root=root) as connection:
        yield Pinned(connection)


if __name__ == "__main__":
    # Even if a parent client exports a Blender executable, the pinned bench
    # must not launch an interactive preview.
    os.environ.pop("BLENDER_EXE", None)
    server.connect = pinned
    server.main()
