"""Verify load-bearing turns in every plate of a fresh local Studio slice."""

import argparse
import json
import math
from pathlib import Path
from typing import Annotated, Literal
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile
from zlib import error as CompressionError

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, TypeAdapter

from ..evidence import current
from .bends import (
    Unmeasurable,
    automatic,
    continuous,
    gate_hits,
    on_section,
    single_outer_trace,
    specified,
)
from .placement import gcode_path, plate_origins
from .sections import instances
from .slice import SliceError, read_report, require_output
from .toolpaths import layers

Point = tuple[FiniteFloat, FiniteFloat]


class InterruptedWall(ValueError):
    """The geometry was identifiable but did not have two continuous paths."""


class WallBend(BaseModel):
    """Three points on the part boundary in print XY from its minimum corner, mm."""

    model_config = ConfigDict(extra="forbid")
    before: Point
    corner: Point
    after: Point
    material_side: Literal["left", "right"]
    z_range_mm: Point | None = None


Bends = Annotated[list[WallBend], Field(min_length=1, max_length=64)]


def requests(part, bends, diameter):
    result = []
    for item in bends:
        # Saved MCP requests contain the same marks serialized as JSON.
        mark = WallBend.model_validate(item)
        lo, hi = mark.z_range_mm or (0, part.height)
        if not 0 <= lo < hi <= part.height + 0.001:
            raise ValueError(f"Invalid bend height range on {part.name}.")
        probe = specified(
            part.xy(mark.before),
            part.xy(mark.corner),
            part.xy(mark.after),
            mark.material_side,
            diameter,
        )
        result.append((lo, hi, probe))
    return result


class Findings:
    """Any unverified bend rules out a seam retry for the batch."""

    def __init__(self):
        self.messages = []
        self.unverified = False

    def add(self, context, reason, *, interrupted=False):
        self.unverified |= not interrupted
        status = "interrupted" if interrupted else "unverified"
        self.messages.append(f"{context}. Wall continuity {status} ({reason}).")

    def require_verified(self):
        if not self.messages:
            return
        details = "\n".join(self.messages)
        if self.unverified:
            raise SliceError(
                f"{details}\nCheck the section, bend marks and slice evidence before reslicing. "
                "For interrupted walls, also review the seam, wall thickness and print pose."
            )
        raise InterruptedWall(
            f"{details}\nTwo continuous walls required. "
            "Review the seam, wall thickness and print pose, then reslice. "
            "Do not offer unchecked substitutes. Geometry changes require "
            "fresh mesh and applicable motion checks."
        )


def check_turn(bend, runs, layer, label, diameter, loops):
    """Return the failure reason and whether an interruption was measurable."""
    if isinstance(bend, Unmeasurable):
        return bend.reason, False
    if not runs:
        # Studio can omit repeated outer tags on a thin single-wall part.
        # Only diagnose a missing inner wall for one connected outer trace
        # spanning the turn and returning to its seam. Never use it to pass.
        if label not in layer.unclassified and single_outer_trace(
            layer.outer_segments[label], bend, diameter, loops
        ):
            return "missing continuous inner wall", True
        return "missing wall paths or ambiguous wall labels at this turn", False
    problem = continuous(bend, runs, diameter)
    if not problem:
        return None, False
    # With partial labels the omitted paths could be the very wall being
    # reported missing. Only fresh runs can establish a successful check.
    if label in layer.unclassified or label in layer.inherited_outer:
        return "ambiguous wall labels at this turn", False
    # A path elsewhere on the same layer is not evidence at this turn.
    entry = exit_seen = False
    for _, run in runs:
        before, turn, after = gate_hits(run, bend, diameter)
        entry |= bool(before)
        exit_seen |= bool(after)
        if turn or (entry and exit_seen):
            return problem, True
    return "missing wall paths at this turn", False


def verify_plate(archive, plate, gcode, diameter, marks, origin, *, batch=None):
    findings = batch if batch is not None else Findings()
    number = plate["id"]
    parts = instances(archive, plate, origin)
    required = {
        label: requests(obj, marks.get(obj.name, []), diameter) for label, obj in parts.items()
    }
    stats = {
        label: {
            "part": obj.name,
            "plate": number,
            "layers": 0,
            "automatic_checks": 0,
            "requested_checks": 0,
            "requested_bends": len(required[label]),
        }
        for label, obj in parts.items()
    }
    seen = set()
    locations = {label: {} for label in parts}
    last = 0
    for layer in layers(gcode, parts):
        if (
            not 0 < layer.height <= diameter * 1.5
            or not math.isfinite(layer.top)
            or abs(layer.top - layer.height - last) > 0.002
        ):
            raise ValueError(f"Incomplete layer heights on plate {number}, layer {layer.index}.")
        last = layer.top
        for label, obj in parts.items():
            if layer.middle >= obj.height:
                continue
            context = f"Plate {number}, {obj.name}, layer {layer.index}, Z {last:g} mm"
            try:
                loops = list(obj.section(layer.middle))
                probes = [(b, "automatic") for loop in loops for b in automatic(loop, diameter)]
            except ValueError as exc:
                raise ValueError(f"{context}. {exc}") from exc
            report = stats[label]
            report["automatic_checks"] += len(probes)
            for i, (low, high, bend) in enumerate(required[label]):
                if low <= layer.middle < high:
                    seen.add((label, i))
                    report["requested_checks"] += 1
                    if not on_section(bend, loops, diameter):
                        bend = Unmeasurable(bend.corner, "mark does not match this solid section")
                    probes.append((bend, f"mark {i + 1}"))
            runs = [
                (kind, [complex(x, y) for x, y in points]) for kind, points in layer.runs[label]
            ]
            if not probes and (not loops or not runs):
                findings.add(context, "missing solid section or wall paths")
            report["layers"] += 1
            for bend, source in probes:
                problem, interrupted = check_turn(bend, runs, layer, label, diameter, loops)
                p = bend.corner
                if not findings.messages and (evidence := current.get()):
                    evidence.layer(number, obj.name, layer, runs, p, problem)
                if problem:
                    findings.add(
                        f"{context}, plate XY ({p.real:.3f}, {p.imag:.3f}) mm, {source}",
                        problem,
                        interrupted=interrupted,
                    )
                    continue
                # Bound the MCP response even on a slanted part with new XY
                # at every layer. The check itself always covers every probe.
                xy = (round(p.real, 3), round(p.imag, 3))
                sites = locations[label]
                if xy in sites or len(sites) < 16:
                    site = sites.setdefault(
                        xy, {"plate_xy_mm": list(xy), "first_layer": layer.index}
                    )
                    site["last_layer"] = layer.index
                else:
                    report["locations_truncated"] = True
    for label, obj in parts.items():
        report = stats[label]
        if not report["layers"] or last + 0.5 * layer.height + 0.002 < obj.height:
            raise ValueError(f"Incomplete layer coverage for {obj.name}.")
        for i, (low, high, bend) in enumerate(required[label]):
            if (label, i) not in seen:
                p = bend.corner
                findings.add(
                    f"Plate {number}, {obj.name}, Z range [{low:g}, {high:g}) mm, "
                    f"plate XY ({p.real:.3f}, {p.imag:.3f}) mm, mark {i + 1}",
                    "No layer sampled a requested bend",
                )
    if findings.messages:
        if batch is None:
            findings.require_verified()
        return []
    for label, report in stats.items():
        tested = report["automatic_checks"] + report["requested_checks"]
        report["status"] = "verified" if tested else "no_bends_detected"
        report["minimum_confirmed_walls"] = 2 if tested else None
        report["locations"] = list(locations[label].values())
    return list(stats.values())


def verify_walls(
    project,
    folder,
    marks=None,
    *,
    require_archive=False,
    validate=None,
    since=None,
    archive_path=None,
):
    """Use actual oriented mesh sections to define targets independently of G-code."""
    marks = marks or {}
    result = read_report(folder, since or 0)
    if since is None:
        since = project.stat().st_mtime_ns
        require_output(folder / "result.json", "Studio report", since)
    reports = []
    findings = Findings()
    with ZipFile(project) as archive:
        settings = json.loads(archive.read("Metadata/project_settings.config"))
        diameters = {float(x) for x in settings["nozzle_diameter"]}
        if len(diameters) != 1 or not 0.1 <= min(diameters) <= 2:
            raise ValueError("Use a single known nozzle diameter for bend checks.")
        # Finish placement across the batch before InterruptedWall can trigger a retry.
        placements = plate_origins(
            archive, folder, result["sliced_plates"], require_archive, validate, since, archive_path
        )
        for plate, origin in placements:
            with gcode_path(folder, plate).open(encoding="utf8") as fp:
                reports.extend(
                    verify_plate(archive, plate, fp, min(diameters), marks, origin, batch=findings)
                )
    for name in sorted(marks.keys() - {obj["name"] for p, _ in placements for obj in p["objects"]}):
        findings.add(name, "a requested bend refers to a missing part")
    findings.require_verified()
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("slice_folder", type=Path)
    parser.add_argument(
        "--bends", type=Path, help="Optional JSON mapping Studio names to required bends"
    )
    args = parser.parse_args()
    try:
        marks = (
            TypeAdapter(dict[str, Bends]).validate_json(args.bends.read_bytes())
            if args.bends
            else {}
        )
        print(json.dumps(verify_walls(args.project, args.slice_folder, marks), indent=2))
    except (
        OSError,
        LookupError,
        BadZipFile,
        ParseError,
        TypeError,
        ArithmeticError,
        RuntimeError,
        CompressionError,
        EOFError,
    ):
        parser.exit(1, "Wall verification failed. Cannot read the project or slice.\n")
    except ValueError as exc:
        parser.exit(1, f"Wall verification failed. {exc}\n")


if __name__ == "__main__":
    main()
