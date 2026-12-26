import asyncio
from contextlib import asynccontextmanager
from functools import cache
from typing import Annotated, Literal

from mcp.server.fastmcp import Context, FastMCP
from mcp.types import CallToolResult, ToolAnnotations
from pydantic import Field, StrictBool, StringConstraints

from . import plates
from .evidence import respond
from .fit import FitReview
from .lab import LazyLab, connect
from .standalone import check_slice
from .stl_input import prepare
from .validation.session import Session
from .validation.walls import Bends

Part = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,20}$")]
Result = Annotated[CallToolResult, dict[str, object]]
Parts = Annotated[list[Part], Field(min_length=1, max_length=32)]
ID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
Axis = Literal["X", "Y", "Z"]
Direction = Literal["X", "Y", "Z", "-X", "-Y", "-Z"]


@asynccontextmanager
async def lifespan(server):
    lab = LazyLab(connect)

    @cache
    def live():
        # Only live tools need a journal directory and project reservation.
        return Session(lab)

    try:
        yield live
    finally:
        await lab.close()


mcp = FastMCP(
    "model-to-print-mcp",
    lifespan=lifespan,
    instructions=(
        "Verify in the background. Do not use Computer Use, open or focus windows, "
        "or interact with the desktop unless the maker explicitly requests it. "
        "Use the connected project, saved settings, toolpath reports and MCP previews. "
        "Only when asked to watch a build, use inspect_scene(watch=true) on the intended "
        "target before modeling. For custom Blender scripts use its watch.custom_script_setup "
        "and call milestone after each meaningful stage within the script. "
        "Leave desktop-only observations unverified. Retrieve evidence without repeating a check. "
        "Use verify_slice for existing Studio slice files without Blender or reslicing. "
        "Use prepare_stl for a standalone STL, never to bypass a refused live export. "
        "Inspect the intended live Blender project before modeling. Reuse its measured "
        "dimensions, solid checks and straight motion samples when they inform a design. "
        "The only geometry generator is a dovetail slide. There is no rotational or "
        "screw motion test. Explain relevant limits. If you use another modeling route, "
        "distinguish its evidence from checks run here. Never substitute unchecked "
        "geometry for a refused export. For review before slicing, set review_required "
        "on check_mesh. Complete motion checks before asking for approval of the "
        "latest review.revision. For a new slide with no specified travel, use the "
        "generator's full_travel in one sample_linear_motion call."
    ),
)


def session(ctx):
    return ctx.request_context.lifespan_context()


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
async def verify_slice(
    project: str,
    slice_folder: str,
    wall_bends: dict[str, Bends] | None = None,
) -> dict[str, object]:
    """Check wall continuity in a trusted editable 3MF and its existing Studio slice.

    Give paths relative to MODEL_TO_PRINT_INPUT using /, or . for the input folder.
    The slice folder needs result.json, plate G-code and the matching sliced 3MF.
    Optional wall_bends use Studio object names and before, corner, after in print
    XY from the part minimum (mm), material_side and optional z_range_mm.
    Report coverage per plate and part. Only tested bends have wall evidence.
    Read-only. Never starts Blender or Studio and cannot approve a live job.
    """
    return await asyncio.to_thread(check_slice, project, slice_folder, wall_bends)


Name = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$")]
NAME_RULE = (
    "Use 1–40 ASCII letters, digits, underscores or hyphens. "
    "Start with a letter or digit. No spaces or paths."
)
Extent = Annotated[float, Field(gt=0, allow_inf_nan=False, strict=True)]


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, openWorldHint=False))
async def prepare_stl(
    source: str,
    units: Literal["mm", "cm", "m", "in"],
    expected_dimensions_mm: Annotated[list[Extent], Field(min_length=3, max_length=3)],
    load_axes: Annotated[list[Axis], Field(min_length=1, max_length=2)],
    folder: Annotated[Name, Field(description="Fresh output folder. " + NAME_RULE)],
    build_axis: Direction | None = None,
    wall_bends: Bends | None = None,
) -> dict[str, object]:
    """Prepare one trusted STL as a new editable Studio project without Blender.

    Starts a test slice. Use a relative .stl name under MODEL_TO_PRINT_INPUT.
    Ask for source units, known original XYZ dimensions in mm and load axes.
    Never guess them. Loads stay in the layer plane. Optional signed build_axis
    selects which direction points up. Mark critical bends with before, corner,
    after in print XY from the part minimum (mm), material_side and optional
    z_range_mm. Returns paths under MODEL_TO_PRINT_OUTPUT only after verification.
    No assembly clearance, motion or live approval. Never bypass a refused export.
    """
    marks = [mark.model_dump(mode="json") for mark in wall_bends or []]
    return await prepare(source, units, expected_dimensions_mm, load_axes, folder, build_axis, marks)


@mcp.tool()
async def inspect_scene(
    ctx: Context,
    evidence_id: ID | None = None,
    project: str | None = None,
    scene: str | None = None,
    pid: int | None = None,
    new_design_from: ID | None = None,
    watch: StrictBool = False,
) -> Result:
    """Inspect the Blender file, scene, units, selection and object IDs.

    To select an intended project, give its .blend filename (no path). Prefer a live
    match. With MODEL_TO_PRINT_PROJECTS a saved project can open in a private
    background instance. Use scene or pid to resolve ambiguous live matches.
    The first inspection reserves the instance and file. If file is empty and the
    maker wants a new independent part, call again with only new_design_from set
    to the inspected target_id. This leaves the unsaved scene untouched and binds
    the session to a new temporary blank metric project in background Blender.
    Use its returned target_id. Export before the session ends. Never switch for
    work on existing parts or a specified target.
    Use objects[].dimensions_mm for evaluated mesh extents along world X, Y and Z,
    including when sizing a mating part. Null means unavailable. These are overall
    dimensions, not internal gaps. Match the file and scene before using target_id.
    Inspection works before saving. Other Blender tools require a saved metric project in
    Object Mode at scale 0.001 (one Blender unit per mm).
    With evidence_id, instead return the recorded preview for that evidence.id in this
    session. This historical view never inspects, edits, rechecks or approves a project.

    Only on an explicit request to watch modeling, set watch=true to open or reuse
    an independent interactive Blender preview for this session. Do this before
    building, after choosing the project. Requires BLENDER_EXE. Slides publish
    automatically. For custom builds follow watch.custom_script_setup and watch.usage.
    Pause and Resume work in the preview. For still pictures use preview on checks.
    """
    service = session(ctx)
    async with service.serial():
        if evidence_id is not None:
            if watch:
                raise ValueError("Watch requires a live inspection, not historical evidence.")
            return service.evidence.find(evidence_id)
        return respond(
            await service.inspect(
                project=project, scene=scene, pid=pid, new_design_from=new_design_from, watch=watch
            )
        )


@mcp.tool()
async def check_mesh(
    ctx: Context,
    target_id: ID,
    part_ids: Parts,
    review_required: bool = False,
    preview: bool = False,
) -> Result:
    """Check evaluated Blender meshes for closed solids, winding and volume.

    Use IDs from inspect_scene or creation. Check the parts intended for export
    together. Review per-part errors before revising a design. Only a pass gives
    a job_id for sample_linear_motion or export_stl. Recheck after edits.
    Set review_required=true when the maker requests review before slicing.
    Show the latest review (Blender PID, file, scene, revision) and checked design
    after all required checks. Wait for the maker to approve that revision.
    Set preview for a mesh projection. Failures include it when available.
    """
    service = session(ctx)
    async with service.serial():
        return await service.evidence.check(
            service,
            "mesh",
            service.check(target_id, part_ids, review_required=review_required),
            preview,
        )


Distance = Annotated[float, Field(le=10000, ge=0.001, allow_inf_nan=False)]


@mcp.tool()
async def create_dovetail_slide(
    ctx: Context,
    target_id: ID,
    rail_mm: Distance = 36,
    carriage_mm: Distance = 10,
    gap_mm: Distance = 0.25,
    collection: Annotated[
        Name, Field(description="New collection name, e.g. Mini_Dovetail. " + NAME_RULE)
    ] = "Dovetail",
) -> dict[str, object]:
    """Create a new dovetail rail and carriage with a fixed cross section.

    Use only for a matching new dovetail. For existing sliding parts, use
    check_mesh and sample_linear_motion directly. For an unsized sample, omit
    dimensions to use the reference design. Gap is horizontal mm per side and
    affects fit. Do not change fit to bypass a failed wall check.
    Returns rail_id and carriage_id in a new collection without saving over the source.
    For an unspecified travel check, pass the returned full_travel fields (axis,
    reverse_mm and travel_mm) together to sample_linear_motion. They cover the
    fully engaged range from the assembled pose. Honor explicit travel instead.
    Omit collection to use Dovetail or choose an unused name without spaces.
    """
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
    axis: Direction = "X",
    travel_mm: Distance = 16,
    step_mm: Distance = 1,
    reverse_mm: Annotated[float, Field(ge=0, le=10000, allow_inf_nan=False)] = 0,
    preview: bool = False,
    fit_review: FitReview | None = None,
) -> Result:
    """Test straight travel for a mesh job using a signed world axis and mm.

    Use ONE call for both directions. Sample from -reverse_mm through the current
    pose (0) to +travel_mm along axis. For a new slide without a specified range,
    use the generator's full_travel fields. Do not split the sweep into two calls.
    For a one-way request leave reverse_mm at zero. Limit samples times obstacles
    to 512, including both endpoints.

    Include every fixed obstacle, even those outside the export. Use first_blocked_mm
    and the per-obstacle overlap_mm3 samples to locate interference before revising
    a part. Rechecks must preserve the mover, obstacles, axis, both extents and step,
    even after a new mesh check. This tests sampled translation only, not screw
    motion, continuous gaps or physical fit. Schema errors never reach the job.
    A failed sweep or journal mismatch invalidates the pass. Resolve errors before
    review. Each pass replaces the review revision. If review was requested,
    present only the final passing revision and use it directly after approval.
    Set preview for the tested position. A blocked sweep shows the first overlap.

    For a dimensioned section, motion scrubber or fit probes, add fit_review={}.
    Include nominal_gap_mm only for a known design gap per side. From the assembled
    pose, removal clears all obstacles along the reverse axis (exit_side="forward"
    for the other end). Insertion reads the same positions back. exit_step_mm
    defaults to step_mm. Repeat that exit side and step on rechecks. Sideways
    probes and lift (Z, or Y for Z travel) share the 512 budget. Link the private
    fit_review.page from this result. Show the assembly and revision. Take approval
    or changes in this chat only for that displayed job and revision. Clarify any
    ambiguity. For changes, confirm the target and parts, recheck and review anew.
    """
    service = session(ctx)
    async with service.serial():
        return await service.evidence.check(
            service,
            "motion",
            service.sample(
                job_id,
                moving=moving,
                fixed=fixed,
                axis=axis,
                travel_mm=travel_mm,
                step_mm=step_mm,
                reverse_mm=reverse_mm,
                fit_review=fit_review,
            ),
            preview,
            job_id,
        )


@mcp.tool()
async def export_stl(
    ctx: Context,
    job_id: ID,
    folder: Annotated[
        Name,
        Field(description="New folder name under the output root, e.g. bracket_01. " + NAME_RULE),
    ],
    profile_axes: dict[Part, Axis] | None = None,
    load_axes: dict[Part, Axis] | None = None,
    build_axes: dict[Part, Direction] | None = None,
    wall_bends: dict[Part, Bends] | None = None,
    approved_revision: ID | None = None,
    preview: bool = False,
    color_plates: plates.ColorPlates | None = None,
) -> Result:
    """Export oriented STLs from a passing job. With Bambu Studio configured this
    also runs a test slice and verifies the editable Arachne 3MF. Wait for slicing
    approval when review is requested. Pass only the maker-approved review.revision
    as approved_revision. If stale, recheck the intended project and show the
    changed design for approval again. Use a fresh folder name, not a file path.
    Returned paths are relative to the configured output root.
    A refusal withholds the batch. Report it and do not substitute unchecked files
    or scripts. A revised model needs fresh mesh, required motion and slice checks.

    For two colors of the configured filament, pass color_plates in plate order.
    Give each a distinct name, color (#RRGGBB) and parts list. Assign each exported
    part_id once. A part can request extra wall_loops. Omit for the usual export.

    Map part IDs to world axes. Use unsigned X, Y or Z for load_axes (keep load
    in the layer plane) and profile_axes (straight extrusion). Only build_axes
    accepts a negative direction. A required profile takes precedence over a pose.
    Studio checks inside bends layer by layer. Add wall_bends by ID for critical
    turns, using before, corner, after in print XY from the part's lower bounds,
    material_side (left or right) and optional z_range_mm. Place before and after
    about 3 nozzle diameters from the corner, within 1.5 to 12 diameters each.
    Return the 3MF for the maker. Stored overrides and CLI slices do not verify
    desktop settings. Set preview for print pose and sampled wall diagrams. Use
    inspect_scene with the returned evidence.id for later previews, never repeat
    an export to get an image.
    """
    service = session(ctx)
    async with service.serial():
        return await service.evidence.check(
            service,
            "export",
            service.export(
                job_id,
                folder,
                profile_axes,
                load_axes,
                build_axes,
                wall_bends,
                approved_revision=approved_revision,
                color_plates=color_plates,
            ),
            preview,
            job_id,
        )


def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
