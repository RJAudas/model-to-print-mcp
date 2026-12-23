from contextlib import asynccontextmanager

from mcp.server.fastmcp import FastMCP, Context

from .lab import connect


@asynccontextmanager
async def lifespan(server):
    async with connect() as lab:
        yield lab


mcp = FastMCP("blender-print-mcp", lifespan=lifespan)


@mcp.tool()
async def inspect_scene(ctx: Context) -> dict[str, object]:
    """Inspect the current saved Blender scene, units and object IDs without changing it."""
    return await ctx.request_context.lifespan_context.call("inspect")


def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

