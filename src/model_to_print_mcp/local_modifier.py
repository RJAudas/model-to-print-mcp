"""Reinforce one rectangular Studio part across a selected height band."""

import argparse
import json
import math
import os
import shutil
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from .modifier_paths import compare, measure
from .modifier_project import Band, Printable, add_modifier, corners, edit_again, settings
from .settings import setting
from .slice_queue import slot
from .studio import editable, validate_slice
from .studio_run import run
from .validation.placement import check_member, gcode_path, match_plate, plate_origin, preflight
from .validation.sections import POSITION_TOLERANCE, project_plates
from .validation.slice import read_report
from .validation.walls import verify_plate


def check_solids(control, actual):
    if control.keys() != actual.keys() or not all(
        part.matches(actual[label]) for label, part in control.items()
    ):
        raise ValueError("Studio changed a printable solid, label or placement.")


def check_slice(project, folder, since, band, count, original):
    report = read_report(folder, since)
    sliced = folder / "slice.3mf"
    with ZipFile(project) as source:
        _, plates = preflight(
            source, folder, report["sliced_plates"], since, managed=True, archive_path=sliced
        )
        if len(plates) != 1 or str(plates[0]["id"]) != "1" or report.get("wall_loops") != 3:
            raise ValueError("Expected one three-wall plate.")
        plate = plates[0]
        gcode = gcode_path(folder, plate)
        view = Printable(source, band, count)
        parts = view.inspect(plate, band)
        records = []
        for part in parts.values():
            lo, hi = corners(part)
            records.append(
                {
                    "path": part.name,
                    "triangles": 12,
                    "dimensions_mm": [b - a for a, b in zip(lo, hi)],
                }
            )
        list(validate_slice(folder, records, plates))
        with ZipFile(sliced) as result:
            if (
                settings(source, editable=True) != original
                or settings(result, editable=False) != original
            ):
                raise ValueError("Studio changed global project settings.")
            check_member(result, gcode)
            reopened = Printable(result, band, count)
            check_solids(parts, reopened.inspect(plate, band))
            assignments = list(project_plates(result))
            if len(assignments) != 1:
                raise ValueError("Studio changed the plate count.")
            boxes = match_plate(reopened, assignments, plate, parts)
        origin = plate_origin(parts, folder, plate, boxes)
        if math.hypot(*origin) > POSITION_TOLERANCE:
            raise ValueError("Expected first-plate coordinates.")
        with gcode.open(encoding="utf8") as stream:
            verify_plate(view, plate, stream, 0.4, {}, origin)
        return plate, parts, measure(gcode, parts, band, count or 3)


@contextmanager
def workspace(destination, result):
    """Remove Studio's files before atomically claiming the requested name."""
    parent = destination.resolve().parent
    staged = parent / f".{uuid4().hex}.tmp"
    linked = False
    failure = None
    try:
        with TemporaryDirectory(dir=parent) as tmp:
            candidate = Path(tmp) / "collar.3mf"
            yield Path(tmp), candidate
            os.link(candidate, staged)
            linked = True
        os.link(staged, destination)
    except OSError as exc:
        failure = exc
        raise
    finally:
        if linked:
            try:
                staged.unlink()
            except OSError:
                # The publication outcome is final even if the extra link is locked.
                warning = f"Remove the extra private link {staged.name}."
                if failure is not None:
                    raise OSError(f"{failure} {warning}") from failure
                result["cleanup_warning"] = warning


def reinforce(source, destination, band):
    """Create a new editable file only after control, reopen and edit checks succeed."""
    studio = Path(setting("STUDIO") or "")
    if not studio.is_absolute() or str(studio).startswith("\\\\") or not studio.is_file():
        raise ValueError("Configure a trusted local Studio executable.")
    if any(
        p.suffix.lower() != ".3mf" or str(p.resolve()).startswith("\\\\")
        for p in (source, destination)
    ):
        raise ValueError("Use local .3mf files.")
    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose a new destination.")
    result = {}
    with workspace(destination, result) as (work, candidate):
        baseline = work / "control.3mf"
        shutil.copyfile(source, baseline)
        with ZipFile(baseline) as archive:
            original = settings(archive, editable=True)
            Printable(archive, band, 0)
        edited = work / "edited.3mf"

        def inspect(path, count):
            folder = work / path.stem
            folder.mkdir()
            since = folder.stat().st_mtime_ns
            run(
                studio,
                work,
                folder,
                [
                    "--arrange",
                    "0",
                    "--slice",
                    "0",
                    "--export-3mf",
                    "slice.3mf",
                    path,
                ],
                deadline,
            )
            return check_slice(path, folder, since, band, count, original)

        with slot():
            deadline = time.monotonic() + 100
            plate, solids, control = inspect(baseline, 0)
            label = next(k for k, p in solids.items() if p.name == band.name)
            add_modifier(baseline, candidate, plate, band)
            _, parts, trial = inspect(candidate, 6)
            check_solids(solids, parts)
            compare(control, trial, label)

            reopened = work / "reopened.3mf"
            editable(work / "collar/slice.3mf", reopened)
            edit_again(reopened, edited)
            _, parts, proof = inspect(edited, 4)
            check_solids(solids, parts)
            compare(control, proof, label)

        result.update(
            {
                "part": band.name,
                "band_mm": [band.low, band.high],
                "layers": len(trial.heights),
                "reinforced_layers": [trial.inside[0], trial.inside[-1]],
                "walls": counts(trial, label),
                "edited_copy_walls": counts(proof, label),
                "unchanged_neighbors": [p.name for k, p in solids.items() if k != label],
            }
        )
    return result


def counts(evidence, label):
    first, last = evidence.inside[0], evidence.inside[-1]
    return [len(evidence.walls[i, label]) for i in (first - 1, first, last + 1)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--part", required=True, help="Exact Studio object name")
    parser.add_argument("--band-mm", required=True, type=float, nargs=2, metavar=("LOW", "HIGH"))
    args = parser.parse_args()
    try:
        result = reinforce(args.source, args.destination, Band(args.part, *args.band_mm))
    except (ValueError, OSError, LookupError, BadZipFile, TypeError, ParseError) as exc:
        parser.exit(1, f"Local wall check failed. {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
