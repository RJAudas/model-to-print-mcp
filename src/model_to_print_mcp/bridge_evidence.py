"""Measure deposited paths around a bridge after the whole slice passes wall verification."""

import math
from dataclasses import dataclass
from itertools import chain, pairwise

from .validation.placement import gcode_path
from .validation.toolpaths import NUMBER, arc

BRIDGES = {"bridge", "internal bridge"}
MODEL_PATHS = BRIDGES | {
    "outer wall",
    "inner wall",
    "overhang wall",
    "sparse infill",
    "internal solid infill",
    "top surface",
    "bottom surface",
    "gap infill",
    "floating vertical shell",
}


@dataclass(frozen=True)
class Bead:
    start: complex
    end: complex
    width: float
    tool: int | None


def deposits(lines, *, inherit_outer=False):
    """Group uninterrupted model extrusions. Keep support and unknown paths separate."""
    point = (None, None)
    relative_e = wiping = False
    absolute_xy = True
    index = 0
    label = feature = run = width = tool = None
    prior_outer = None
    paths = []
    top = actual_z = None
    for raw in lines:
        line = raw.strip()
        if line == "; CHANGE_LAYER":
            # Studio can omit a repeated Outer wall marker when the next
            # layer begins on the same object's last wall. Its stop/start
            # markers straddle the layer change. Never join the two paths.
            prior_outer = (
                label
                if inherit_outer and paths and paths[-1][:2] == (label, "outer wall")
                else None
            )
            if index:
                yield index, top, paths
            index += 1
            paths = []
            label = feature = run = top = None
            wiping = False
        elif line.startswith("; Z_HEIGHT:"):
            top = float(line.split(":")[-1])
        elif line.startswith("; LINE_WIDTH:"):
            width = float(line.split(":")[-1])
        elif line.startswith(("; OBJECT_ID:", "; start printing object,")):
            label = line.rsplit(":", 1)[-1].strip()
            if label != prior_outer:
                prior_outer = None
            feature = "outer wall" if prior_outer else None
            run = None
        elif line.startswith("; stop printing object"):
            if label:
                prior_outer = None
            label = feature = run = None
        elif line.startswith("; FEATURE:"):
            prior_outer = None
            feature = line.split(":", 1)[1].strip().casefold()
            run = None
        elif line.startswith(("; WIPE_START", "; WIPE_END")):
            wiping = line.startswith("; WIPE_START")
            run = None
        elif line.startswith(("G", "M", "T")):
            code = line.partition(";")[0]
            cmd = code.split()[0]
            if cmd.startswith("T"):
                tool = int(cmd[1:]) if cmd[1:].isdecimal() else -1
                run = None
            elif cmd in {"G90", "G91"}:
                absolute_xy = cmd == "G90"
                run = None
            elif cmd in {"M82", "M83"}:
                relative_e = cmd == "M83"
                run = None
            elif cmd in {"G0", "G1", "G2", "G3", "G92"}:
                args = {k: float(v) for k, v in NUMBER.findall(code)}
                if cmd == "G92" and {"X", "Y", "Z"} & args.keys():
                    raise ValueError("Cannot measure spans across a position reset.")
                if not args:
                    continue
                start = point
                point = args.get("X", start[0]), args.get("Y", start[1])
                if index and "Z" in args:
                    actual_z = args["Z"] if absolute_xy else math.nan
                if not absolute_xy and {"X", "Y"} & args.keys():
                    point = (None, None)
                if (
                    not index
                    or wiping
                    or cmd == "G92"
                    or args.get("E", 0) <= 0
                    or not {"X", "Y", "I", "J"} & args.keys()
                ):
                    run = None
                    continue
                if (
                    not absolute_xy
                    or not relative_e
                    or None in start
                    or "Z" in args
                    or (actual_z is not None and not math.isclose(actual_z, top, abs_tol=0.002))
                    or cmd == "G0"
                    or not all(map(math.isfinite, args.values()))
                ):
                    raise ValueError(f"Uncertain extrusion on layer {index}.")
                if cmd == "G1" and start == point:
                    continue
                if run is None:
                    run = []
                    paths.append((label, feature, run))
                ends = [point] if cmd == "G1" else arc(start, point, args, cmd == "G2")
                for end in ends:
                    if start != end:
                        run.append(Bead(complex(*start), complex(*end), width, tool))
                    start = end
            elif cmd.startswith("G"):
                if index and any(k == "E" and float(v) > 0 for k, v in NUMBER.findall(code)):
                    raise ValueError(f"Unsupported extrusion on layer {index}.")
                run = None
            elif cmd in {"M600", "M620", "M621", "M0", "M1"}:
                if cmd == "M600":
                    tool = -1
                run = None
    if index:
        yield index, top, paths


def contacts(start, direction, bead, reach):
    """Intervals on a unit-speed line inside a bead's rectangle or either round cap."""
    radius = bead.width / 2 + reach
    for p in (bead.start, bead.end):
        q = (p - start) * direction.conjugate()
        if abs(q.imag) < radius - 1e-10:
            half = math.sqrt(radius**2 - q.imag**2)
            yield q.real - half, q.real + half

    axis = bead.end - bead.start
    rotate = axis.conjugate() / abs(axis)
    origin, velocity = (start - bead.start) * rotate, direction * rotate
    low, high = -math.inf, math.inf
    for x, speed, left, right in (
        (origin.real, velocity.real, 0, abs(axis)),
        (origin.imag, velocity.imag, -radius, radius),
    ):
        if abs(speed) < 1e-12:
            # Parallel tangency has no area of contact.
            if not left + 1e-10 < x < right - 1e-10:
                return
        else:
            a, b = (left - x) / speed, (right - x) / speed
            low, high = max(low, min(a, b)), min(high, max(a, b))
    if low < high:
        yield low, high


def gaps(path, adjacent, target, *, overlap=False):
    """Union all contacts along the path before measuring gaps, including across G1 joins."""
    spans = []
    length = 0
    for line in path:
        delta = line.end - line.start
        size = abs(delta)
        # For reslice correspondence compare both bead footprints. For actual
        # support require material beneath the centerline itself.
        for label, feature, beads in adjacent:
            uncertain = label != target or feature not in MODEL_PATHS
            # Even a partial overlap with unattributed material can affect
            # the bridge. Never count it as support or ignore it as air.
            reach = line.width / 2 if overlap or uncertain else 0
            for bead in beads:
                for lo, hi in contacts(line.start, delta / size, bead, reach):
                    lo, hi = max(0, lo), min(size, hi)
                    if lo >= hi:
                        continue
                    if uncertain:
                        raise ValueError("Nearby support, another part or ambiguous deposition.")
                    spans.append((length + lo, length + hi))
        length += size
    missing = []
    last = 0
    for lo, hi in sorted(spans):
        if lo > last:
            missing.append((last, lo))
        last = max(last, hi)
    if last < length:
        missing.append((last, length))
    return length, missing


def at_distance(path, distance):
    for line in path:
        delta = line.end - line.start
        if distance <= abs(delta):
            point = line.start + delta * (distance / abs(delta))
            return point.real, point.imag
        distance -= abs(delta)
    raise ValueError("Cannot locate bridge span.")


def portion(path, low, high):
    """Retain the actual polyline over a failed interval, even around a turn."""
    result = []
    for line in path:
        delta = line.end - line.start
        size = abs(delta)
        a, b = max(low, 0), min(high, size)
        if a < b:
            unit = delta / size
            result.append(Bead(line.start + a * unit, line.start + b * unit, line.width, line.tool))
        low, high = low - size, high - size
        if high <= 0:
            break
    return result


def coverage(path, adjacent, target, *, overlap=False):
    length, missing = gaps(path, adjacent, target, overlap=overlap)
    return 1 - sum(b - a for a, b in missing) / length


def measure(path, below, above, target, limit, regions):
    length, gaps_below = gaps(path, below, target)
    _, gaps_above = gaps(path, above, target)
    left, right = max(gaps_below, key=lambda ab: ab[1] - ab[0], default=(0, 0))
    concerns = []
    for a, b in gaps_below:
        if any(lo <= a and hi >= b for lo, hi in gaps_above):
            raise ValueError("No material above an unsupported span.")
        if b - a > limit or a == 0 or b == length:
            concerns.append(at_distance(path, (a + b) / 2))
            region = portion(path, a, b)
            regions.append((region, coverage(region, above, target)))
    return {
        "length_mm": length,
        "unsupported_mm": right - left,
        "plate_xy_mm": at_distance(path, (left + right) / 2 if right else length / 2),
        "concerns_xy_mm": concerns,
        "start_supported": not gaps_below or gaps_below[0][0] > 0,
        "end_supported": not gaps_below or gaps_below[-1][1] < length,
        "above_fraction": 1 - sum(b - a for a, b in gaps_above) / length,
    }


def revisit(original, z, selected, above, target):
    # A point crossing can hide a vanished span. Require fresh material
    # throughout each failed region, allowing Studio to join or reverse runs.
    height, regions, sites = original
    fresh = [(target, "bridge", path) for path in selected]
    for region, fraction in regions:
        if height != z or gaps(region, fresh, target, overlap=True)[1]:
            raise ValueError("Bridge moved or changed. Reassess the original site.")
        if coverage(region, above, target) < fraction - 1e-9:
            raise ValueError("Less coverage over the original bridge region.")
    prior = [(target, "bridge", path) for path, _ in sites]
    for path in selected:
        if coverage(path, prior, target, overlap=True) <= 0:
            raise ValueError("New disconnected bridge site on the selected layer.")
    for path, fraction in sites:
        if coverage(path, fresh, target, overlap=True) <= 0:
            raise ValueError("An original site disappeared from the selected layer.")
        if coverage(path, above, target, overlap=True) < fraction - 1e-9:
            raise ValueError("Less coverage over an original bridge path.")


def check_progress(previous, current, target):
    """A shorter gap somewhere else is a new defect, even on the same run."""
    prior = [(target, "bridge", path) for path, _ in previous]
    for path, _ in current:
        if coverage(path, prior, target, overlap=True) <= 0:
            raise ValueError("A new unsupported region appeared on the bridge.")


def inspect_paths(folder, plates, plate_id, target, tools, review, original):
    """Compare the chosen region and keep other bridge sites and their neighbors fixed."""
    others = {}
    measured = []
    regions = []
    sites = []
    for plate in plates:
        number = str(plate["id"])
        with gcode_path(folder, plate).open(encoding="utf8") as stream:
            previous = []
            window = pairwise(chain(deposits(stream), [(None, None, [])]))
            for (index, z, paths), (_, _, following) in window:
                selected = []
                for label, feature, run in paths:
                    if feature not in BRIDGES:
                        continue
                    if not label:
                        raise ValueError("Unassigned bridge extrusion.")
                    if (number, label, index) == (plate_id, target, review.layer):
                        selected.append(run)
                    else:
                        others[number, label, index] = (z, previous, paths, following)
                if selected:
                    for owner, _, beads in chain(previous, paths, following):
                        if any(not b.width or not 0 < b.width < math.inf for b in beads):
                            raise ValueError("Missing or invalid bead width near bridge.")
                        if owner == target and any(b.tool not in tools for b in beads):
                            raise ValueError(
                                "Cannot confirm the reviewed material near the bridge."
                            )
                    if original:
                        revisit(original, z, selected, following, target)
                    else:
                        sites = [
                            (path, coverage(path, following, target, overlap=True))
                            for path in selected
                        ]
                    measured = [
                        measure(path, previous, following, target, review.max_span_mm, regions)
                        for path in selected
                    ]
                    top = z
                previous = paths
    if not measured:
        raise ValueError("No measurable bridge paths at the original site.")
    if any(p["above_fraction"] <= 0 for p in measured):
        raise ValueError("Missing adjacent material above or below the bridge layer.")
    return {"z_mm": top, "paths": measured}, others, (top, regions, sites)
