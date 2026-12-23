from contextlib import asynccontextmanager
from typing import Annotated, Literal
from mcp.server.fastmcp import FastMCP, Context
from pydantic import Field, StringConstraints

from .lab import connect
from .validation import Session

Part = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,20}$")]
Parts = Annotated[list[Part], Field(min_length=1,max_length=32)]
ID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]


@asynccontextmanager
async def lifespan(server):
    async with connect() as lab:
        yield Session(lab)


mcp = FastMCP("blender-print-mcp", lifespan=lifespan)


def session(ctx):
    return ctx.request_context.lifespan_context


@mcp.tool()
async def inspect_scene(ctx: Context) -> dict[str, object]:
    """Inspect the live file, scene, units, object IDs and selection. Returns target_id."""
    service=session(ctx)
    async with service.serial():
        return await service.inspect()


@mcp.tool()
async def check_mesh(ctx: Context, target_id: ID, part_ids: Parts) -> dict[str, object]:
    """Check explicit printable part IDs. A successful result starts a new export job."""
    service=session(ctx)
    async with service.serial():
        return await service.check(target_id,part_ids)


def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
