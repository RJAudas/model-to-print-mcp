"""File-only preparation. Never create a live job or modify its motion journal."""

import asyncio
import hashlib
import tempfile
import threading
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from anyio import CancelScope

from . import handoff, studio
from .settings import setting
from .slice_queue import cancelled, check_cancelled
from .standalone import input_root, relative
from .validation.bed import best_face, candidates
from .validation.mesh import SCALE, measure, millimeters
from .validation.orientation import orient
from .validation.sections import transform
from .validation.stl import output_path

MAX_BYTES = 32 * 1024 * 1024
STL = "part-1.stl"


def print_copy(path, data, part, loads, build):
    if len(set(loads)) != len(loads) or (build and build[-1] in loads):
        raise ValueError("Use distinct load axes and keep every load in the layer plane.")
    # For two orthogonal loads only two opposite bed faces are possible.
    constrained = len(loads) == 2 and not build
    if constrained:
        choices = candidates(data, part)
        build = best_face({k: v for k, v in choices.items() if k[-1] not in loads}, None)
    path.write_bytes(data)
    result = orient(path, part, load=loads[0], build=build)
    pose = result["orientation"]
    pose["load_axes"] = loads
    if constrained and pose["mode"] == "reviewed":
        pose.update(mode="bed_comparison", reason="Compare both faces keeping both loads in plane.")
    return result


def check_bed_face(path):
    """Bounding dimensions alone can't distinguish the opposite bed face."""
    with ZipFile(path) as archive:
        model = ET.fromstring(archive.read("3D/3dmodel.model"))
    (item,) = model.findall("{*}build/{*}item")
    for node in [item, *model.findall(".//{*}component")]:
        matrix = transform(node)
        if any(abs(matrix[i]) > 1e-6 for i in (2, 5, 6, 7)) or abs(matrix[8] - 1) > 1e-6:
            raise ValueError("Studio changed the chosen bed face.")


def stage(batch, folder, source, units, expected, loads, build, marks):
    check_cancelled()
    root = input_root()
    try:
        path = relative(root, source, directory=False)
        if path.suffix.lower() != ".stl" or path.stat().st_size > MAX_BYTES:
            raise ValueError("Use a local .stl file up to 32 MiB.")
        raw = path.read_bytes()
    except OSError:
        raise ValueError("Cannot read the STL. Check the relative input name.") from None

    data = millimeters(raw, units)
    part = measure(data, expected)
    metrics = print_copy(batch / STL, data, part, loads, build)
    record = dict(metrics, id="1", path=f"{folder}/{STL}", volume_mm3=part["volume_mm3"])
    stl_hash = handoff.digest(batch / STL)
    project = studio.make_project(
        batch,
        folder,
        [record],
        {"1": part},
        {"1": marks} if marks else {},
        before_slice=check_cancelled,
    )
    if project["status"] != "sliced":
        raise ValueError("Configure Studio and profiles to prepare a verified project.")
    check_cancelled()
    editable, sliced = f"{folder}.3mf", f"{folder}.gcode.3mf"
    check_bed_face(batch / editable)
    reports = project["wall_bends"]
    if (
        set(project["sha256"]) != {editable, sliced}
        or project["path"] != f"{folder}/{editable}"
        or project["slice_path"] != f"{folder}/{sliced}"
        or len(reports) != 1
        or reports[0]["part"] != STL
        or reports[0]["requested_bends"] != len(marks)
        or reports[0] != record["orientation"]["wall_continuity"]
    ):
        raise ValueError("Incomplete Studio output or bend evidence.")

    result = {
        "source": {
            "name": source,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "units": units,
            "mm_per_unit": SCALE[units],
            "expected_dimensions_mm": expected,
            "bounds_mm": part["bounds_mm"],
        },
        "files": [dict(record, sha256=stl_hash)],
        "wall_bends": marks,
        "studio_project": project,
        "report_path": f"{folder}/stl-report.json",
        "coverage": (
            "Standalone STL. Only detected and marked bends on reported layers "
            "have wall evidence. No assembly clearance, motion, design approval or "
            "live job checks. A failed live job remains blocked."
        ),
    }
    report = handoff.encode(result)
    (batch / "stl-report.json").write_bytes(report)
    hashes = {
        STL: stl_hash,
        **project["sha256"],
        "stl-report.json": hashlib.sha256(report).hexdigest(),
    }
    inventory = handoff.inventory(batch)
    if inventory.keys() != hashes.keys() or any(
        handoff.digest(batch / name) != value for name, value in hashes.items()
    ):
        raise ValueError("STL batch changed before release.")
    return result, inventory


async def drain_worker(worker):
    # MCP cancels the whole AnyIO scope. Repeated cancellation must not
    # tear down staging while Studio still uses it.
    with CancelScope(shield=True):
        finished = asyncio.gather(worker, return_exceptions=True)
        while not finished.done():
            try:
                await asyncio.shield(finished)
            except asyncio.CancelledError:
                continue


async def prepare(source, units, expected, loads, folder, build, marks):
    root = Path(setting("OUTPUT") or "")
    if not root.is_absolute() or str(root).startswith(("\\", "//")):
        raise ValueError("Configure an absolute local output folder.")
    try:
        root.mkdir(parents=True, exist_ok=True)
        root = root.resolve()
        output_path(root, folder)
        with tempfile.TemporaryDirectory(prefix=".staging-", dir=root) as tmp:
            batch = Path(tmp) / "batch"
            batch.mkdir()
            stop = threading.Event()
            token = cancelled.set(stop)
            try:
                worker = asyncio.create_task(
                    asyncio.to_thread(
                        stage, batch, folder, source, units, expected, loads, build, marks
                    )
                )
                try:
                    result, inventory = await asyncio.shield(worker)
                except asyncio.CancelledError:
                    stop.set()
                    await drain_worker(worker)
                    raise
            finally:
                cancelled.reset(token)
            # Only the owning task can release output, never a cancelled worker.
            if inventory != handoff.inventory(batch):
                raise ValueError("STL batch changed before release.")
            batch.rename(output_path(root, folder))
            return result
    except (OSError, BadZipFile, ET.ParseError):
        raise ValueError("Could not stage or release the STL project. Check local files.") from None
