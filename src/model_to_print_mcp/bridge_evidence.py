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


def deposits(lines):
    """Group uninterrupted model extrusions. Keep support and unknown paths separate."""
    point = (None, None)
    relative_e = wiping = False
    absolute_xy = True
    index = 0
    label = feature = run = width = None
    paths = []
    top = None
    for raw in lines:
        line = raw.strip()
        if line == "; CHANGE_LAYER":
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
            feature = run = None
        elif line.startswith("; stop printing object"):
            label = feature = run = None
        elif line.startswith("; FEATURE:"):
            feature = line.split(":", 1)[1].strip().casefold()
            run = None
        elif line.startswith(("; WIPE_START", "; WIPE_END")):
            wiping = line.startswith("; WIPE_START")
            run = None
        elif line.startswith(("G", "M", "T")):
            code = line.partition(";")[0]
            cmd = code.split()[0]
            if cmd in {"G90", "G91"}:
                absolute_xy = cmd == "G90"
                run = None
            elif cmd in {"M82", "M83"}:
                relative_e = cmd == "M83"
                run = None
            elif cmd in {"G0", "G1", "G2", "G3", "G92"}:
                args = {k: float(v) for k, v in NUMBER.findall(code)}
                if not args:
                    continue
                start = point
                point = args.get("X", start[0]), args.get("Y", start[1])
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
                        run.append(Bead(complex(*start), complex(*end), width))
                    start = end
            elif cmd.startswith(("G", "T")) or cmd in {"M600", "M620", "M621", "M0", "M1"}:
                run = None
    if index:
        yield index, top, paths


def contacts(start, direction, bead):
    """Intervals on a unit-speed line inside a bead's rectangle or either round cap."""
    radius = bead.width / 2
    for p in (bead.start, bead.end):
        q = (p - start) * direction.conjugate()
        if abs(q.imag) < radius:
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
            if not left <= x <= right:
                return
        else:
            a, b = (left - x) / speed, (right - x) / speed
            low, high = max(low, min(a, b)), min(high, max(a, b))
    if low < high:
        yield low, high


def gaps(path, adjacent, target):
    """Union all contacts along the path before measuring gaps, including across G1 joins."""
    spans = []
    length = 0
    for line in path:
        delta = line.end - line.start
        size = abs(delta)
        for label, feature, beads in adjacent:
            for bead in beads:
                for lo, hi in contacts(line.start, delta / size, bead):
                    lo, hi = max(0, lo), min(size, hi)
                    if lo >= hi:
                        continue
                    if label != target or feature not in MODEL_PATHS:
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


def measure(path, below, above, target, limit):
    length, gaps_below = gaps(path, below, target)
    _, gaps_above = gaps(path, above, target)
    left, right = max(gaps_below, key=lambda ab: ab[1] - ab[0], default=(0, 0))
    concerns = []
    for a, b in gaps_below:
        if any(lo <= a and hi >= b for lo, hi in gaps_above):
            raise ValueError("No material above an unsupported span.")
        if b - a > limit or a == 0 or b == length:
            concerns.append(at_distance(path, (a + b) / 2))
    return {
        "length_mm": length,
        "unsupported_mm": right - left,
        "plate_xy_mm": at_distance(path, (left + right) / 2 if right else length / 2),
        "concerns_xy_mm": concerns,
        "start_supported": not gaps_below or gaps_below[0][0] > 0,
        "end_supported": not gaps_below or gaps_below[-1][1] < length,
        "above_fraction": 1 - sum(b - a for a, b in gaps_above) / length,
    }


def covers(path, xy):
    point = complex(*xy)
    for bead in path:
        delta = bead.end - bead.start
        position = min(1, max(0, ((point - bead.start) / delta).real))
        if abs(point - bead.start - position * delta) <= bead.width / 2:
            return True
    return False


def inspect_paths(folder, plates, plate_id, target, review, original):
    """Compare the chosen region and keep other bridge sites and their neighbors fixed."""
    others = {}
    measured = []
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
                    for _, _, beads in chain(previous, paths, following):
                        if any(not b.width or not 0 < b.width < math.inf for b in beads):
                            raise ValueError("Missing or invalid bead width near bridge.")
                    # Studio may join two runs after adding a loop. Revisit every
                    # failed location, independent of path order or count.
                    if original and (
                        original["z_mm"] != z
                        or any(
                            not any(covers(path, xy) for path in selected)
                            for old in original["paths"]
                            for xy in old["concerns_xy_mm"]
                        )
                    ):
                        raise ValueError("Bridge moved or changed. Reassess the original site.")
                    measured = [
                        measure(path, previous, following, target, review.max_span_mm)
                        for path in selected
                    ]
                    top = z
                previous = paths
    if not measured:
        raise ValueError("No measurable bridge paths at the original site.")
    if any(p["above_fraction"] <= 0 for p in measured):
        raise ValueError("Missing adjacent material above or below the bridge layer.")
    return {"z_mm": top, "paths": measured}, others
