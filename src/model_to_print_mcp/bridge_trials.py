"""Assess a trusted existing Studio project and try whole-part wall counts privately."""

import argparse
import json
import math
import shutil
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile
from zlib import error as CompressionError

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

from .bridge_evidence import check_progress, inspect_paths
from .bridge_project import baseline, change_count, confirm_settings
from .handoff import digest
from .settings import setting
from .slice_queue import slot
from .studio_run import run
from .validation.slice import read_report
from .validation.walls import Bends, verify_walls

Positive = Annotated[FiniteFloat, Field(gt=0, strict=True)]
Assessment = Literal["clear", "at_risk", "unknown"]


class Review(BaseModel):
    """The maker supplies process-specific acceptance criteria, never inferred from a tag."""

    model_config = ConfigDict(extra="forbid", str_min_length=1)

    part: str
    layer: int = Field(ge=2, strict=True)
    material: str
    process: str
    max_span_mm: Positive
    fit: Assessment = "unknown"
    surface: Assessment = "unknown"
    load: Assessment = "unknown"
    max_grams: Positive | None = None
    max_seconds: Positive | None = None
    bends: dict[str, Bends] = Field(default_factory=dict)


def costs(plates):
    def amount(value):
        if type(value) not in (float, int) or not math.isfinite(value) or value <= 0:
            raise ValueError("Check material and print time estimates on every plate.")
        return value

    estimates = [
        {
            "plate": p["id"],
            "seconds": amount(p["total_predication"]),
            "grams": amount(sum(amount(f["total_used_g"]) for f in p["filaments"])),
        }
        for p in plates
    ]
    return {
        "plates": estimates,
        "grams": amount(sum(p["grams"] for p in estimates)),
        "seconds": amount(sum(p["seconds"] for p in estimates)),
    }


def check_trial(studio, work, project, review, target, trial, original, deadline):
    folder = work / str(trial["walls"])
    folder.mkdir()
    archive = folder / "slice.3mf"
    since = folder.stat().st_mtime_ns
    before = digest(project)
    run(
        studio,
        work,
        folder,
        ["--arrange", "0", "--slice", "0", "--export-3mf", archive.name, project],
        deadline,
    )
    if digest(project) != before:
        raise ValueError("The editable trial changed during slicing.")
    result = read_report(folder, since)
    plates = result["sliced_plates"]
    trial["cost"] = costs(plates)
    # Supplying validate enables the verifier's managed warning and object preflight.
    reports = verify_walls(
        project,
        folder,
        review.bends,
        since=since,
        archive_path=archive,
        require_archive=True,
        validate=lambda ordered: ordered,
    )
    trial["bends"] = reports
    if any(r["status"] != "verified" for r in reports):
        raise ValueError("Mark critical bends on parts without verified turns.")
    confirm_settings(project, archive, result)
    bridge, others, sites = inspect_paths(folder, plates, *target, review, original)
    trial["bridge"] = bridge
    return archive, others, sites


def acceptable(trial, previous, review):
    cost = trial["cost"]
    if (review.max_grams and cost["grams"] > review.max_grams) or (
        review.max_seconds and cost["seconds"] > review.max_seconds
    ):
        raise ValueError("Material or print time exceeds the reviewed budget.")
    paths = trial["bridge"]["paths"]
    limit = review.max_span_mm
    longest = max(p["unsupported_mm"] for p in paths)
    supported = all(p["start_supported"] and p["end_supported"] for p in paths)
    passes = supported and longest <= limit
    if previous:
        old = previous["bridge"]["paths"]
        if len(old) == len(paths) and any(
            b["above_fraction"] < a["above_fraction"] - 1e-9 for a, b in zip(old, paths)
        ):
            raise ValueError("Less coverage above the bridge. Review the adjacent layer.")
        if len(old) != len(paths) and (
            min(p["above_fraction"] for p in paths) < max(p["above_fraction"] for p in old) - 1e-9
        ):
            raise ValueError("Cannot confirm coverage after bridge paths changed.")
        if passes:
            return True
        if len(old) != len(paths):
            raise ValueError("Unresolved bridge paths changed. Reassess before another trial.")
        for a, b in zip(old, paths, strict=True):
            if (
                (a["start_supported"] and not b["start_supported"])
                or (a["end_supported"] and not b["end_supported"])
                or len(a["concerns_xy_mm"]) < len(b["concerns_xy_mm"])
                or b["unsupported_mm"] > max(limit, a["unsupported_mm"])
            ):
                raise ValueError("No reliable improvement. A span or end-support defect worsened.")
        if longest >= max(p["unsupported_mm"] for p in old) - 0.001:
            raise ValueError("No measurable improvement in the longest unsupported span.")
    return passes


def assess(source, destination, review):
    report = {"status": "maker_review", "criteria": review.model_dump(mode="json"), "trials": []}
    trials = report["trials"]
    try:
        if (review.fit, review.surface, review.load) != ("clear",) * 3:
            raise ValueError("Review fit, surface and service load before trying more walls.")
        if destination.exists() or destination.is_symlink():
            raise ValueError("Choose an unused local output folder.")
        studio = Path(setting("STUDIO") or "")
        if not studio.is_absolute() or str(studio).startswith("\\\\") or not studio.is_file():
            raise ValueError("Configure a trusted local Studio executable.")
        with TemporaryDirectory(dir=destination.absolute().parent) as tmp:
            work = Path(tmp)
            project = work / "original.3mf"
            shutil.copyfile(source, project)
            settings, plate, label, tools = baseline(project, review)
            report.update(
                machine=settings["printer_settings_id"],
                plate=plate,
                global_walls=settings["wall_loops"],
                source_sha256=digest(project),
            )
            with slot():
                deadline = time.monotonic() + 100
                original = None
                previous_regions = None
                for count in range(3, 7):
                    candidate = project
                    if count > 3:
                        candidate = work / f"trial-{count}.3mf"
                        change_count(project, candidate, review.part, count)
                    trial = {"walls": count}
                    trials.append(trial)
                    sliced, others, sites = check_trial(
                        studio,
                        work,
                        candidate,
                        review,
                        (plate, label, tools),
                        trial,
                        original,
                        deadline,
                    )
                    if count == 3:
                        unchanged = others
                        original = sites
                    elif others != unchanged:
                        raise ValueError("A different bridge site or its adjacent layers changed.")
                    if acceptable(trial, trials[-2] if count > 3 else None, review):
                        break
                    _, regions, _ = sites
                    if previous_regions is not None:
                        check_progress(previous_regions, regions, label)
                    previous_regions = regions
                    trial["decision"] = "Unsupported span or end support still outside limits."
                else:
                    raise ValueError("Six whole-part loops did not resolve the concern.")

            trial["decision"] = (
                "Only six whole-part loops met the reviewed limits after three, four and five failed."
                if count == 6
                else "First count meeting the reviewed limits."
            )
            ready = work / "selected"
            ready.mkdir()
            candidate.rename(ready / "project.3mf")
            sliced.rename(ready / "slice.gcode.3mf")
            selected = dict(report, status="accepted", selected_walls=count)
            (ready / "assessment.json").write_text(json.dumps(selected, indent=2), encoding="utf8")
            ready.rename(destination)
            return selected
    except (
        OSError,
        LookupError,
        TypeError,
        BadZipFile,
        ParseError,
        ArithmeticError,
        AttributeError,
        RuntimeError,
        EOFError,
        CompressionError,
    ):
        report["reason"] = (
            "Incomplete project, material, time or slice evidence. Check local files."
        )
    except ValueError as exc:
        report["reason"] = str(exc)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("review", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        review = Review.model_validate_json(args.review.read_bytes())
    except (ValueError, OSError) as exc:
        parser.error(f"Maker review required. Check criteria and marks. {exc}")
    result = assess(args.project, args.destination, review)
    print(json.dumps(result, indent=2))
    if result["status"] != "accepted":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
