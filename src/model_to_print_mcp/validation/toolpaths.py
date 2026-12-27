"""Stream Bambu Studio layers. Keep positive, uninterrupted wall runs by instance."""

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field

WALLS = {"Outer wall", "Inner wall"}
NUMBER = re.compile(r"\b([XYZIJE])([+-]?(?:\d+\.?\d*|\.\d+))(?=\s|$)")


@dataclass
class Layer:
    index: int
    top: float = 0
    height: float = 0
    runs: dict = field(default_factory=lambda: defaultdict(list))
    outer_segments: dict = field(default_factory=lambda: defaultdict(list))
    inherited_outer: set = field(default_factory=set)
    unclassified: set = field(default_factory=set)
    brim: bool = False

    @property
    def middle(self):
        return self.top - self.height / 2


def arc(start, end, args, clockwise):
    """Subdivide XY arcs at <= 0.01 mm chord error for the local crossing test."""
    if "I" not in args and "J" not in args:
        raise ValueError("Expected I/J wall arcs.")
    center = complex(*start) + complex(args.get("I", 0), args.get("J", 0))
    a, b = complex(*start) - center, complex(*end) - center
    radius = abs(a)
    if not 0 < radius < 100000 or abs(radius - abs(b)) > 0.03:
        raise ValueError("Inconsistent wall arc.")
    sweep = (math.atan2(b.imag, b.real) - math.atan2(a.imag, a.real)) % math.tau
    if clockwise:
        sweep -= math.tau
    count = math.ceil(abs(sweep or math.tau) / (2 * math.acos(max(0, 1 - 0.01 / radius))))
    for i in range(1, count):
        t = (sweep or math.tau) * i / count
        p = center + a * complex(math.cos(t), math.sin(t))
        yield p.real, p.imag
    yield end


def layers(lines, labels):
    """Layer/object boundaries and non-extruding moves must never join two paths."""
    layer = None
    label = feature = run = None
    outer_label = None
    point = (None, None)
    relative_e = wiping = False
    absolute_xy = True
    count = 0
    width = None
    for raw in lines:
        line = raw.strip()
        if line.startswith("; total layer number:"):
            count = int(line.split(":")[-1])
        elif line == "; CHANGE_LAYER":
            if layer:
                yield layer
            layer = Layer(layer.index + 1 if layer else 1)
            label = feature = run = None
            wiping = False
        elif layer and line.startswith("; Z_HEIGHT:"):
            layer.top = float(line.split(":")[-1])
        elif line.startswith("; LINE_WIDTH:"):
            width = float(line.split(":")[-1])
        # Studio also emits local height changes for bridges and support.
        elif layer and not layer.height and line.startswith("; LAYER_HEIGHT:"):
            layer.height = float(line.split(":")[-1])
        elif line.startswith(("; OBJECT_ID:", "; start printing object,")):
            label = line.rsplit(":", 1)[-1].strip()
            if label not in labels:
                raise ValueError(f"Unmapped Studio object label {label}.")
            if label != outer_label:
                outer_label = None
            feature = run = None
        elif line.startswith("; stop printing object"):
            label = feature = run = None
            outer_label = None
        elif line.startswith("; FEATURE:"):
            feature = line[11:]
            if layer and feature == "Brim":
                layer.brim = True
            outer_label = label if feature == "Outer wall" else None
            run = None
        elif line.startswith(("; WIPE_START", "; WIPE_END")):
            wiping = line.startswith("; WIPE_START")
            run = None
        elif line and line[0] in "GMT":
            code = line.split(";", 1)[0].strip()
            cmd = code.split(maxsplit=1)[0]
            if cmd in ("M83", "M82", "G90", "G91"):
                if cmd.startswith("M"):
                    relative_e = cmd == "M83"
                else:
                    absolute_xy = cmd == "G90"
                run = None
            elif cmd in ("G0", "G1", "G2", "G3", "G92"):
                args = {k: float(v) for k, v in NUMBER.findall(code)}
                if not args:  # Feed-rate change only
                    continue
                start = point
                point = (args.get("X", start[0]), args.get("Y", start[1]))
                if not absolute_xy and ("X" in args or "Y" in args):
                    point = (None, None)
                # Studio can omit a repeated outer-wall tag on a thin, single-wall
                # part. These straight segments support placement. Continuity
                # still needs a fresh feature tag and a fresh run on each layer.
                if (
                    layer
                    and label
                    and label == outer_label
                    and cmd == "G1"
                    and not wiping
                    and relative_e
                    and absolute_xy
                    and "Z" not in args
                    and args.get("E", 0) > 0
                    and None not in start
                    and start != point
                ):
                    layer.outer_segments[label].append((start, point, width))
                    if not feature:
                        layer.inherited_outer.add(label)
                elif (
                    layer
                    and label
                    and not feature
                    and cmd != "G92"
                    and args.get("E", 0) > 0
                    and {"X", "Y", "I", "J"}.intersection(args)
                ):
                    # Placement omits arcs and other unsupported moves. The
                    # remaining segments cannot establish a single wall.
                    layer.unclassified.add(label)
                if (
                    not layer
                    or feature not in WALLS
                    or wiping
                    or cmd in ("G0", "G92")
                    or args.get("E", 0) <= 0
                    or not {"X", "Y", "I", "J"}.intersection(args)
                ):
                    run = None
                    continue
                if (
                    not label
                    or not relative_e
                    or not absolute_xy
                    or None in start
                    or "Z" in args
                    or not all(math.isfinite(v) for v in args.values())
                ):
                    raise ValueError(f"Unsupported wall motion or label at layer {layer.index}.")
                if cmd == "G1" and start == point:
                    run = None
                    continue
                if run is None:
                    run = [start]
                    layer.runs[label].append((feature, run))
                if cmd == "G1":
                    run.append(point)
                else:
                    run.extend(arc(start, point, args, cmd == "G2"))
            elif cmd.startswith(("T", "G")) or cmd in ("M600", "M620", "M621", "M0", "M1"):
                run = None
    if not layer or count != layer.index:
        raise ValueError("Missing or incomplete Studio layers.")
    yield layer
