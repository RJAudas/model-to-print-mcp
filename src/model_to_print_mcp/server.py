import asyncio
from contextlib import asynccontextmanager
from functools import cache
from typing import Annotated, Literal

from mcp.server.fastmcp import Context, FastMCP
from mcp.types import CallToolResult, ToolAnnotations
from pydantic import Field, FiniteFloat, StrictBool, StringConstraints

from . import face_colors as paint
from . import plates, pose
from .evidence import respond
from .fit import FitReview
from .lab import LazyLab, connect
from .parts import Blank, Cut, Installation, Joint, Passage
from .standalone import check_slice
from .stl_input import prepare
from .validation.motion_settings import MotionSettings
from .validation.session import Session
from .validation.walls import Bends

Part = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,20}$")]
Result = Annotated[CallToolResult, dict[str, object]]
Parts = Annotated[list[Part], Field(min_length=1, max_length=32)]
ID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
Axis = Literal["X", "Y", "Z"]
Direction = Literal["X", "Y", "Z", "-X", "-Y", "-Z"]
SupportPoints = Annotated[
    list[tuple[FiniteFloat, FiniteFloat, FiniteFloat]], Field(min_length=1, max_length=64)
]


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
        "For pose requests use inspect_pose on the imported mesh, infer landmarks from "
        "calibrated views and check guides. Ask about uncertain joints with a labeled image. "
        "Use rig_model once and pose_model on the current rig, then inspect_pose for measured "
        "fit, corrections and contact close-ups. Stop at review unless print prep is requested. "
        "Plan printable pieces proactively for new Blender designs and revisit when shapes "
        "change. For printing, set the intended build_axes on check_mesh. It adds removable "
        "supports by default. Honor explicit support locations with support_points_mm even "
        "on a bridge. Explain removal in order and name permanent features to protect. "
        "For unresolved access, identify the feature and pause before export. "
        "Reassess when poses or shapes "
        "change. Use analyze_print_features on actual geometry, including fused solids. "
        "Compare orientation or a minor adjustment with splitting. Prefer fewer pieces "
        "when comparable. Honor one-piece and no-glue constraints. Ask before restructuring "
        "an existing design or materially changing assembly, function or appearance. "
        "Use make_print_parts and check_assembly for pieces and joints. Review print poses, "
        "support removal, assembly order and intended function. Resolve or flag obstructions. "
        "Distinguish estimated behavior, approved slice results and physical trials. "
        "For new and revised print designs require fresh approval before slicing. "
        "There is no rotational or "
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
    motion_settings: MotionSettings | None = None,
) -> dict[str, object]:
    """Check walls and optional motion settings in an editable 3MF and existing Studio slice.

    Give paths relative to MODEL_TO_PRINT_INPUT using /, or . for the input folder.
    The slice folder needs result.json, plate G-code and the matching sliced 3MF.
    Optional wall_bends use Studio object names and before, corner, after in print
    XY from the part minimum (mm), material_side and optional z_range_mm.
    Report coverage per plate and part. Only tested bends have wall evidence.
    Optional motion_settings rows give plate number, part (Studio name), setting
    (outer_wall_speed, outer_wall_acceleration or their inner_wall equivalents)
    and requested value in mm/s or mm/s². Compare saved values with commands on
    labeled wall extrusions after layer one. Report differences and unknowns.
    Read-only. Never starts Blender or Studio and cannot approve a live job.
    """
    return await asyncio.to_thread(check_slice, project, slice_folder, wall_bends, motion_settings)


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
    return await prepare(
        source, units, expected_dimensions_mm, load_axes, folder, build_axis, marks
    )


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
    Object Mode at scale 0.001 (one Blender unit per mm). inspect_pose and
    pose_model also accept Pose Mode. armature_id on a mesh identifies its live rig.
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


def specs(items):
    return [item.model_dump(mode="json") for item in (items or [])]


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
async def inspect_pose(
    ctx: Context,
    target_id: ID,
    model_ids: Parts,
    prop_ids: Parts | None = None,
    guides: pose.Chains | None = None,
    sections: Annotated[list[pose.Section], Field(max_length=12)] | None = None,
    show_bones: StrictBool = False,
    contacts: pose.Contacts | None = None,
    keep_clear: pose.Clearances | None = None,
    tolerance_mm: Annotated[float, Field(gt=0, le=0.1, allow_inf_nan=False)] = 0.01,
    focus_mm: pose.Point | None = None,
    span_mm: Annotated[float, Field(gt=0, le=1e6, allow_inf_nan=False)] | None = None,
    views: Annotated[list[pose.View], Field(min_length=1, max_length=4)] | None = None,
) -> Result:
    """See and measure character meshes before rigging, after edits or after reopening.

    Pass character mesh IDs, separate props and optional candidate bone chains (guides)
    for labeled overlays. From the front (+X right, +Z up), right (+Y right, +Z up)
    and top (+X right, +Y up), infer matching joint centers in world XYZ mm.
    Request sections [{axis, at_mm}] across limbs or digits to measure individual
    contours. Check their centers against the images before binding. Use focus_mm
    and span_mm for close-ups of each grip, paw, mouth or uncertain joint. Blue is the
    sculpt, gold is scenery. show_bones overlays the current rig. One bound mesh
    rediscovers the whole rig, controls, revision and saved fit checks. Additional
    contacts and clear boxes here are read-only. Inspect gaps and intersections even
    when a tip reaches its goal. Never infer success from images or a null fit alone.
    """
    service = session(ctx)
    async with service.serial():
        return await service.evidence.check(
            service,
            "inspect_pose",
            service.character(
                "inspect_pose",
                target_id,
                model_ids=model_ids,
                prop_ids=prop_ids or [],
                guides=specs(guides),
                show_bones=show_bones,
                sections=specs(sections),
                contacts=specs(contacts),
                keep_clear=specs(keep_clear),
                tolerance_mm=tolerance_mm,
                focus_mm=focus_mm,
                span_mm=span_mm,
                views=views or ["front", "right", "top"],
            ),
            True,
        )


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, openWorldHint=False))
async def rig_model(
    ctx: Context,
    target_id: ID,
    model_ids: Parts,
    chains: pose.Chains,
    bindings: Annotated[list[pose.Binding], Field(max_length=256)] | None = None,
    contacts: pose.Contacts | None = None,
    keep_clear: pose.Clearances | None = None,
) -> dict[str, object]:
    """Bind an unrigged character to an editable Blender Pose Mode armature in Object Mode.

    First use inspect_pose to fit guides to the actual mesh. Provide chains in parent
    order using world XYZ joint centers in mm. A chain named arm with three points
    makes arm and arm.2. Parent each finger and thumb to the hand, claws to paws,
    head to neck, tail to spine. Pin rigid armor or mouth details with bindings by
    model_id and optional rest box. Exclude props from model_ids. Save a contact
    per intended grip, digit or paw against prop_id and boxes inside openings to
    keep clear. Do not rebind an existing rig. Maker saves the live project.
    """
    service = session(ctx)
    async with service.serial():
        return await service.character(
            "rig_model",
            target_id,
            model_ids=model_ids,
            chains=specs(chains),
            bindings=specs(bindings),
            contacts=specs(contacts),
            keep_clear=specs(keep_clear),
        )


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, openWorldHint=False))
async def pose_model(
    ctx: Context,
    target_id: ID,
    rig_id: Part,
    pose_revision: ID,
    moves: pose.Moves,
) -> dict[str, object]:
    """Edit the current saved or live rig in order. Use the latest rig_id and pose_revision.

    Each move has bone and either world axis + incremental degrees, tip_mm + chain_length
    (rotate this many bones up the chain to reach world XYZ), or shift_mm for a root.
    For a two-bone reach set bend_toward_mm to place the knee or elbow.
    For a closing rotation, until_contact names the bone or descendant with a saved
    prop contact. It predicts touch within the sweep. Verify the deformed surface with
    inspect_pose, correct gaps or crossings locally and recheck all original contacts.
    Preserve manual edits. A reach reports its residual. No automatic save or print.
    """
    service = session(ctx)
    async with service.serial():
        return await service.character(
            "pose_model", target_id, rig_id=rig_id, pose_revision=pose_revision, moves=specs(moves)
        )


@mcp.tool()
async def check_mesh(
    ctx: Context,
    target_id: ID,
    part_ids: Parts,
    review_required: bool = False,
    preview: bool = False,
    build_axes: dict[Part, Direction] | None = None,
    support_points_mm: dict[Part, SupportPoints] | None = None,
    layer_mm: Annotated[float, Field(gt=0, le=1, allow_inf_nan=False)] = 0.2,
    bridge_mm: Annotated[float, Field(ge=0, le=1000, allow_inf_nan=False)] = 10,
    mesh_only: bool = False,
) -> Result:
    """Check permanent solids and add temporary Blender supports for printing by default.

    For inspection alone use mesh_only=true (no edits or export job). For printing,
    pass signed world build_axes by part ID, e.g. Z for upright. Set layer_mm to
    match the process. bridge_mm estimates the printable two-anchor span. Map
    support_points_mm to lists of XYZ world points on requested undersides, even
    for short bridges. Automatic assessment still covers the whole part. Assembly
    jobs place supports at check_assembly. Explain review.supports posts in removal
    order, signed world exit directions and surfaces to keep. If unresolved, stop
    before export and discuss the flagged location. Never export posts separately.

    Use IDs from inspect_scene or creation. Check the parts intended for export
    together. Review per-part errors before revising a design. Only a pass gives
    a job_id for sample_linear_motion or export_stl. Recheck after edits.
    Set review_required=true for new designs, edits or review requests.
    When assembly_required is true run check_assembly on the job before review.
    Show the latest review (Blender PID, file, scene, revision) and checked design
    after all required checks. Wait for the maker to approve that revision.
    Set preview for a mesh projection. Failures include it when available.
    """
    service = session(ctx)
    async with service.serial():
        return await service.evidence.check(
            service,
            "mesh",
            service.check(
                target_id,
                part_ids,
                review_required=review_required,
                build_axes=build_axes,
                support_points_mm=support_points_mm,
                layer_mm=layer_mm,
                bridge_mm=bridge_mm,
                mesh_only=mesh_only,
            ),
            preview,
        )


Distance = Annotated[float, Field(le=10000, ge=0.001, allow_inf_nan=False)]


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
async def analyze_print_features(
    ctx: Context, target_id: ID, part_ids: Parts, layer_mm: Distance = 0.2
) -> dict[str, object]:
    """Compare six print poses on live Blender meshes before editing or slicing.

    Inspect the affected feature even inside a fused solid. Bounds, anchors, span
    and possible support access are world mm samples. Compare a practical pose or
    small change against a split for reliability, cleanup, finish, strength and
    seams. Prefer fewer parts for similar results. Revisit after shape changes.
    Use returned fingerprints as sources for authorized make_print_parts.
    """
    service = session(ctx)
    async with service.serial():
        return {"parts": await service.features(target_id, part_ids, layer_mm)}


@mcp.tool()
async def make_print_parts(
    ctx: Context,
    target_id: ID,
    sources: dict[Part, ID] | None = None,
    blanks: Annotated[list[Blank], Field(max_length=32)] | None = None,
    cuts: Annotated[list[Cut], Field(max_length=31)] | None = None,
    joints: Annotated[list[Joint], Field(max_length=64)] | None = None,
    collection: Name = "PrintParts",
    authorized: bool = False,
) -> dict[str, object]:
    """Build independent printable pieces and matching joints in a fresh collection.

    For new designs use named blanks. For existing models explain the proposed
    change first. Only after maker permission pass authorized=true and sources
    mapping object IDs to live fingerprints. Cuts keep the named volume as a
    new piece and subtract it from the source copy. Profiles extrude XY outlines
    from local Z=0, rotate XYZ in degrees, then translate in world mm.
    Reference input IDs or new names. Joint origin is on the male mating face,
    axis points into the socket, side spans width toward the hook. Gap per side.
    Peg diameter=width (glue), keyed seat, slide with a later keeper, or snap
    with hook projection and optional release port extension. A hidden glued
    joint is routine on a new design unless intent conflicts. Explain at review.
    Run check_mesh on all returned piece_ids together, then check_assembly.
    """
    service = session(ctx)
    async with service.serial():
        return await service.make_parts(
            target_id,
            sources or {},
            [b.model_dump() for b in blanks or []],
            [c.model_dump() for c in cuts or []],
            [j.model_dump() for j in joints or []],
            collection,
            authorized,
        )


@mcp.tool()
async def check_assembly(
    ctx: Context,
    job_id: ID,
    base: Part,
    steps: Annotated[list[Installation], Field(max_length=31)],
    fixed: Parts | None = None,
    build_axes: dict[Part, Direction] | None = None,
    passage: Passage | None = None,
    layer_mm: Distance = 0.2,
) -> dict[str, object]:
    """Check installation order on a mesh job before approval. Start with base.

    List every other part once. Axis points toward its seat from outside, in
    world coordinates. Later pieces are absent until installed. Include any
    non-exported fixed obstacles. Give step access or a functional passage
    (e.g. the dice path) as centerline points and a spherical diameter in mm.
    Resolve every obstruction or flag it. Review gaps, access, how each piece
    prints and remaining supports. Sampled snap deflection cannot prove physical
    fit, strength or retention. Pass chosen signed build_axes or review returned
    poses. This adds temporary supports at the chosen layer_mm and print poses.
    Pause on unresolved access. Wait for approval of the latest revision before export_stl. Recheck
    and obtain fresh approval after changes. Keep required slide tests separate.
    """
    service = session(ctx)
    async with service.serial():
        return await service.assembly(
            job_id,
            base,
            [s.model_dump() for s in steps],
            fixed or [],
            build_axes or {},
            passage.model_dump() if passage else None,
            layer_mm,
        )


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
    face_colors: paint.FaceColors | None = None,
) -> Result:
    """Export oriented STLs from a passing job. With Bambu Studio configured this
    keeps modeled supports with each part and turns slicer supports off. Report
    support paths beneath the target and leave physical removal unverified. This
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

    For one checked part, use face_colors instead of color_plates to paint faces.
    In filament order, give each used zero-based material_slot from check_mesh
    and its color (#RRGGBB). Use 2–16 distinct colors of the configured filament.
    The editable 3MF retains the assignments. The STL contains geometry only.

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
                face_colors=face_colors,
            ),
            preview,
            job_id,
        )


def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
