"""Qualify a rectangular collar against the actual control and reopened extrusions."""

import math
from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise

from .modifier_project import corners
from .validation.sections import POSITION_TOLERANCE as EPS
from .validation.toolpaths import NUMBER, layers


def rectangle(run):
    """One uninterrupted circuit of four straight faces, apart from Studio's seam."""
    xs, ys = zip(*run)
    left, bottom, right, top = min(xs), min(ys), max(xs), max(ys)
    perimeter = 2 * (right - left + top - bottom)
    gap = math.dist(run[0], run[-1])
    if (
        left >= right
        or bottom >= top
        or gap > 0.1
        or abs(math.fsum(math.dist(a, b) for a, b in pairwise(run)) + gap - perimeter) > EPS
    ):
        raise ValueError("Incomplete or repeated wall circuit.")
    directions = set()
    faces = set()
    for (x, y), (u, v) in pairwise(run):
        if x == u and x in (left, right):
            directions.add((v > y) == (x == right))
            faces.add(("x", x))
        elif y == v and y in (bottom, top):
            directions.add((u > x) == (y == bottom))
            faces.add(("y", y))
        else:
            raise ValueError("Wall detours from a rectangular face.")
    if len(directions) != 1 or len(faces) != 4:
        raise ValueError("Expected one direction along all four faces of a wall circuit.")
    return left, bottom, right, top


def circuits(runs, part, expected):
    if len(runs) != expected:
        raise ValueError(f"Expected {expected} uninterrupted wall circuits, found {len(runs)}.")
    lo, hi = corners(part)
    previous = (*lo[:2], *hi[:2])
    boxes = []
    for kind, run in sorted(runs, key=lambda r: min(p[0] for p in r[1])):
        box = rectangle(run)
        offsets = [(a - b) * sign for a, b, sign in zip(box, previous, (1, 1, -1, -1))]
        # 0.4 mm nozzle, allowing the wider compensated first layer.
        if (
            kind != ("Inner wall" if boxes else "Outer wall")
            or min(offsets) < (0.3 if boxes else 0.15)
            or max(offsets) > 0.55
            or max(offsets) - min(offsets) > EPS
        ):
            raise ValueError("Expected distinct nested walls against all four faces.")
        boxes.append(box)
        previous = box
    return boxes


def deposits(stream, parts):
    """Include infill and skins in the comparison, even when all wall counts agree."""
    bounds = {label: corners(part) for label, part in parts.items()}
    result = defaultdict(list)
    index = 0
    label = feature = None
    point = (None, None)
    z = top = None
    wiping = False
    for raw in stream:
        line = raw.strip()
        if line.startswith("M221") and line.partition(";")[0].split() != ["M221", "S100"]:
            raise ValueError("Unsupported extrusion flow override.")
        if line == "; CHANGE_LAYER":
            index += 1
            label = feature = None
            top = None
        elif not index:
            continue
        elif line.startswith("; Z_HEIGHT:"):
            top = float(line.split(":")[-1])
        elif line.startswith(("; OBJECT_ID:", "; start printing object,")):
            label = line.rsplit(":", 1)[-1].strip()
            feature = None
        elif line.startswith("; stop printing object"):
            label = feature = None
        elif line.startswith("; FEATURE:"):
            feature = line[11:]
        elif line.startswith(("; WIPE_START", "; WIPE_END")):
            wiping = line.startswith("; WIPE_START")
        elif line.startswith(("G", "M82")):
            code = line.partition(";")[0]
            cmd = code.split()[0]
            args = {k: float(v) for k, v in NUMBER.findall(code)}
            if cmd in ("G91", "M82") or cmd == "G92" and {"X", "Y", "Z"} & args.keys():
                raise ValueError("Unsupported coordinate mode during the print.")
            start = point
            point = args.get("X", point[0]), args.get("Y", point[1])
            z = args.get("Z", z)
            if args.get("E", 0) <= 0:
                continue
            if "Z" in args:
                raise ValueError("Unexpected vertical extrusion.")
            if not {"X", "Y", "I", "J"} & args.keys():
                continue  # Stationary priming, with no spatial motion.
            if wiping:
                raise ValueError("Unexpected positive extrusion during a wipe.")
            if (
                cmd != "G1"
                or label not in bounds
                or not feature
                or None in start
                or top is None
                or z is None
                or not abs(z - top) <= EPS
            ):
                raise ValueError("Unsupported or unassigned extrusion.")
            lo, hi = bounds[label]
            if not all(
                low <= value <= high for p in (start, point) for low, value, high in zip(lo, p, hi)
            ):
                raise ValueError("Extrusion outside the printable solid.")
            # Compare actual Z between slices too. Two opposite rounding errors
            # relative to the layer declaration must not double the tolerance.
            result[index, label].append((feature, (*start, *point, z), args["E"]))
    return result


def same_deposits(a, b):
    # Studio rounds XY to 0.001 mm and relative E to 5 decimal places.
    return len(a) == len(b) and all(
        kind == other and math.dist(p, q) <= EPS and abs(e - f) <= 0.000011
        for (kind, p, e), (other, q, f) in zip(a, b)
    )


@dataclass
class Evidence:
    heights: list
    walls: dict
    paths: dict
    inside: list


def measure(path, parts, band, count):
    with path.open(encoding="utf8") as stream:
        paths = deposits(stream, parts)
    heights, walls, inside = [], {}, []
    with path.open(encoding="utf8") as stream:
        for layer in layers(stream, parts):
            i = layer.index
            heights.append((layer.top, layer.height))
            for label, part in parts.items():
                if layer.middle >= part.height:
                    continue
                local = part.name == band.name and band.low < layer.middle < band.high
                if local:
                    inside.append(i)
                if label in layer.unclassified or label in layer.inherited_outer:
                    raise ValueError(f"Ambiguous wall paths on layer {i}.")
                try:
                    walls[i, label] = circuits(layer.runs[label], part, count if local else 3)
                except ValueError as exc:
                    raise ValueError(f"{part.name}, layer {i}. {exc}") from exc
    if paths.keys() != walls.keys() or not inside:
        raise ValueError("Missing or unexpected object layers.")
    label = next(k for k, part in parts.items() if part.name == band.name)
    for i, z in ((inside[0] - 1, band.low), (inside[-1], band.high)):
        if (
            (i, label) not in walls
            or (i + 1, label) not in walls
            or abs(heights[i - 1][0] - z) > EPS
        ):
            raise ValueError("Both band limits must be interior layer boundaries.")
        if walls[i, label][:3] != walls[i + 1, label][:3]:
            raise ValueError(f"Three base walls lost registration across Z {z:g} mm.")
    return Evidence(heights, walls, paths, inside)


def compare(control, trial, target):
    if (
        trial.heights != control.heights
        or trial.inside != control.inside
        or trial.walls.keys() != control.walls.keys()
    ):
        raise ValueError("Studio changed layer coverage.")
    for key, walls in control.walls.items():
        i, label = key
        if trial.walls[key][:3] != walls:
            raise ValueError(f"Base walls moved on layer {i}.")
        if label == target and i in trial.inside:
            continue
        if not same_deposits(control.paths[key], trial.paths[key]):
            raise ValueError(f"Extrusion changed outside the selected region on layer {i}.")
