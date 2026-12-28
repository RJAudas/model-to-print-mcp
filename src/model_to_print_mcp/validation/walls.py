"""Verify load-bearing turns in every plate of a fresh local Studio slice."""

import argparse
import json
import math
from dataclasses import dataclass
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
from .placement import gcode_path, verified_placements
from .sections import instances
from .slice import SliceError, read_report, require_output
from .support_paths import plate_supports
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


@dataclass
class BendChecks:
    """One automatic scan or one numbered mark, independent of shared XY."""

    count: int = 0
    first_layer: int | None = None
    last_layer: int | None = None
    failure: str | None = None

    def record(self, layer, problem, interrupted):
        self.count += 1
        self.first_layer = self.first_layer or layer
        self.last_layer = layer
        if problem and self.failure != "unverified":
            self.failure = "interrupted" if interrupted else "unverified"

    @property
    def status(self):
        return self.failure or ("verified" if self.count else "no_bends_detected")

    def mark_result(self, number):
        return {
            "mark": number,
            "status": self.status,
            "checks": self.count,
            "first_layer": self.first_layer,
            "last_layer": self.last_layer,
        }


class Findings:
    """Any unverified bend rules out a seam retry for the batch."""

    def __init__(self):
        self.messages = []
        self.summaries = []
        self.unverified = False

    def add(self, context, reason, *, interrupted=False):
        self.unverified |= not interrupted
        status = "interrupted" if interrupted else "unverified"
        self.messages.append(f"{context}. Wall continuity {status} ({reason}).")

    def summarize(self, plate, part, scan, marks, tower):
        results = []
        if tower:
            results.append(f"prime tower footprint clearance {tower['clearance_mm']:g} mm")
        for i, mark in enumerate(marks, 1):
            span = "no samples"
            if mark.count == 1:
                span = f"layer {mark.first_layer}"
            elif mark.count:
                span = f"layers {mark.first_layer}-{mark.last_layer}"
            results.append(f"mark {i} {mark.status} ({span})")
        unit = "check" if scan.count == 1 else "checks"
        results.append(f"automatic {scan.status.replace('_', ' ')} ({scan.count} {unit})")
        self.summaries.append(f"Plate {plate}, {part}. " + ", ".join(results) + ".")

    def require_verified(self):
        if not self.messages:
            return
        details = "\n".join(self.summaries + self.messages)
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


def verify_plate(archive, plate, gcode, diameter, marks, origin, *, batch=None, towers=None):
    findings = batch if batch is not None else Findings()
    number = plate["id"]
    parts = instances(archive, plate, origin)
    required = {
        label: requests(obj, marks.get(obj.name, []), diameter) for label, obj in parts.items()
    }
    # Index zero is the automatic scan. Marks are numbered from one in input order.
    checks = {
        label: [BendChecks() for _ in range(1 + len(items))] for label, items in required.items()
    }
    layer_counts = dict.fromkeys(parts, 0)
    locations = {label: {} for label in parts}
    truncated = set()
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
                probes = [(b, 0) for loop in loops for b in automatic(loop, diameter)]
            except ValueError as exc:
                raise ValueError(f"{context}. {exc}") from exc
            for i, (low, high, bend) in enumerate(required[label], 1):
                if low <= layer.middle < high:
                    if not on_section(bend, loops, diameter):
                        bend = Unmeasurable(bend.corner, "mark does not match this solid section")
                    probes.append((bend, i))
            runs = [
                (kind, [complex(x, y) for x, y in points]) for kind, points in layer.runs[label]
            ]
            if not probes and (not loops or not runs):
                checks[label][0].failure = "unverified"
                findings.add(context, "missing solid section or wall paths")
            layer_counts[label] += 1
            for bend, index in probes:
                problem, interrupted = check_turn(bend, runs, layer, label, diameter, loops)
                checks[label][index].record(layer.index, problem, interrupted)
                p = bend.corner
                if not findings.messages and (evidence := current.get()):
                    evidence.layer(number, obj.name, layer, runs, p, problem)
                if problem:
                    source = f"mark {index}" if index else "automatic"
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
                    truncated.add(label)
    reports = []
    for label, obj in parts.items():
        if not layer_counts[label] or last + 0.5 * layer.height + 0.002 < obj.height:
            raise ValueError(f"Incomplete layer coverage for {obj.name}.")
        scan, *requested = checks[label]
        for i, (low, high, bend) in enumerate(required[label], 1):
            if not checks[label][i].count:
                checks[label][i].failure = "unverified"
                p = bend.corner
                findings.add(
                    f"Plate {number}, {obj.name}, Z range [{low:g}, {high:g}) mm, "
                    f"plate XY ({p.real:.3f}, {p.imag:.3f}) mm, mark {i}",
                    "No layer sampled a requested bend",
                )
        tower = (towers or {}).get(obj.name)
        if tower or requested:
            findings.summarize(number, obj.name, scan, requested, tower)
        if findings.messages:
            continue
        tested = bool(scan.count or requested)
        report = {
            "part": obj.name,
            "plate": number,
            "layers": layer_counts[label],
            "automatic_checks": scan.count,
            "requested_checks": sum(mark.count for mark in requested),
            "requested_bends": len(requested),
            "status": "verified" if tested else "no_bends_detected",
            "minimum_confirmed_walls": 2 if tested else None,
            "locations": list(locations[label].values()),
        }
        if label in truncated:
            report["locations_truncated"] = True
        if tower:
            report["prime_tower"] = tower
        if requested:
            report["automatic_status"] = scan.status
            report["requested_results"] = [
                mark.mark_result(i) for i, mark in enumerate(requested, 1)
            ]
        reports.append(report)
    if findings.messages:
        if batch is None:
            findings.require_verified()
        return []
    return reports


def verify_walls(
    project,
    folder,
    marks=None,
    *,
    require_archive=False,
    validate=None,
    since=None,
    archive_path=None,
    supports=None,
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
        placements = verified_placements(
            archive, folder, result["sliced_plates"], require_archive, validate, since, archive_path
        )
        for plate, origin, towers in placements:
            if supports:
                verified = plate_supports(
                    archive,
                    plate,
                    origin,
                    supports,
                    gcode_path(folder, plate),
                    float(settings["layer_height"]),
                )
            with gcode_path(folder, plate).open(encoding="utf8") as fp:
                reports.extend(
                    verify_plate(
                        archive,
                        plate,
                        fp,
                        min(diameters),
                        marks,
                        origin,
                        batch=findings,
                        towers=towers,
                    )
                )
            if supports:
                for report in reports:
                    if report["part"] in verified:
                        report["support_paths"] = verified[report["part"]]
    names = {obj["name"] for p, _, _ in placements for obj in p["objects"]}
    for name in sorted(marks.keys() - names):
        findings.add(name, "a requested bend refers to a missing part")
    findings.require_verified()
    if supports and supports.keys() - {r["part"] for r in reports if "support_paths" in r}:
        raise SliceError("Missing slice evidence for a supported part.")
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
