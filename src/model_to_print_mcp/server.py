from contextlib import asynccontextmanager
from typing import Annotated, Literal

from mcp.server.fastmcp import Context, FastMCP
from pydantic import Field, StringConstraints

from .lab import connect
from .validation.session import Session
from .validation.walls import Bends

Part = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,20}$")]
Parts = Annotated[list[Part], Field(min_length=1, max_length=32)]
ID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
Axis = Literal["X", "Y", "Z"]
Direction = Literal["X", "Y", "Z", "-X", "-Y", "-Z"]


@asynccontextmanager
async def lifespan(server):
    async with connect() as lab:
        yield Session(lab)


mcp = FastMCP("model-to-print-mcp", lifespan=lifespan)


def session(ctx):
    return ctx.request_context.lifespan_context


@mcp.tool()
async def inspect_scene(ctx: Context) -> dict[str, object]:
    """Inspect the live file, scene, units, object IDs and selection. Returns target_id."""
    service = session(ctx)
    async with service.serial():
        return await service.inspect()


@mcp.tool()
async def check_mesh(ctx: Context, target_id: ID, part_ids: Parts) -> dict[str, object]:
    """Check explicit printable part IDs. A successful result starts a new export job."""
    service = session(ctx)
    async with service.serial():
        return await service.check(target_id, part_ids)


Name = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$")]
Distance = Annotated[float, Field(le=10000, ge=0.001, allow_inf_nan=False)]


@mcp.tool()
async def create_dovetail_slide(
    ctx: Context,
    target_id: ID,
    rail_mm: Distance = 36,
    carriage_mm: Distance = 10,
    gap_mm: Distance = 0.25,
    collection: Name = "Dovetail",
) -> dict[str, object]:
    """Create two solids in a new collection. The gap is horizontal mm per side. Does not save over the source."""
    service = session(ctx)
    async with service.serial():
        return await service.create(
            target_id,
            rail_mm=rail_mm,
            carriage_mm=carriage_mm,
            gap_mm=gap_mm,
            collection=collection,
        )


@mcp.tool()
async def sample_linear_motion(
    ctx: Context,
    job_id: ID,
    moving: Part,
    fixed: Parts,
    axis: Literal["X", "Y", "Z", "-X", "-Y", "-Z"] = "X",
    travel_mm: Distance = 16,
    step_mm: Distance = 1,
) -> dict[str, object]:
    """Check sampled translation. Include every fixed obstacle. No physical fit or continuous clearance guarantee."""
    service = session(ctx)
    async with service.serial():
        return await service.sample(
            job_id, moving=moving, fixed=fixed, axis=axis, travel_mm=travel_mm, step_mm=step_mm
        )


@mcp.tool()
async def export_stl(
    ctx: Context,
    job_id: ID,
    folder: Name,
    profile_axes: dict[Part, Axis] | None = None,
    load_axes: dict[Part, Axis] | None = None,
    build_axes: dict[Part, Direction] | None = None,
    wall_bends: dict[Part, Bends] | None = None,
) -> dict[str, object]:
    """Review all print poses and export verified STLs plus the configured Arachne 3MF.

    Map part IDs to world axes. Keep load_axes in the layer plane, use profile_axes
    for known straight extrusions or build_axes for a reviewed build direction.
    Studio checks inside bends layer by layer. Add wall_bends by ID for critical
    turns, using before, corner, after in print XY from the part's lower bounds,
    material_side (left or right) and optional z_range_mm. Open the 3MF as a project.
    """
    service = session(ctx)
    async with service.serial():
        return await service.export(job_id, folder, profile_axes, load_axes, build_axes, wall_bends)


def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
