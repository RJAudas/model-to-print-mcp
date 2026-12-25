"""Check the full-size demo's wall bends in Bambu Studio CLI output, offline."""

import argparse
import json
import math
import re
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

from ..process import Coupon
from .slice import SliceError, read_report, require_output

# Coordinates from the demo section, relative to the middle of the lower edge.
# Each pair of short cuts samples the mating wall before and after the bend.
# (fixed coordinate index, location, min/max of the other coordinate)
CUTS = {
    "carriage": ((1, 3.0, 4.85, 5.95), (0, 4.4, 4.0, 5.0)),
    "rail": ((1, 3.2, 2.5, 3.61), (0, 4.3, 1.0, 2.0)),
}
WALLS = {"Inner wall", "Outer wall"}


def wall_runs(lines):
    """Yield uninterrupted extruding polylines. Do not join across seams or wipes."""
    layer = 0
    feature = ""
    point = (0.0, 0.0)
    run = []
    active = relative_e = False
    for line in lines:
        if line.startswith("M83"):
            relative_e = True
        if line.startswith("M82"):
            raise ValueError("Expected relative extrusion.")
        if line.startswith(("G0 ", "G1 ", "G2 ", "G3 ")):
            args = {k: float(v) for k, v in re.findall(r"\b([XYZE])([-.\d]+)", line.split(";")[0])}
            if not args:
                continue
            start = point
            point = (args.get("X", start[0]), args.get("Y", start[1]))
            if active and feature in WALLS and args.get("E", 0) > 0 and start != point:
                if not relative_e or not line.startswith("G1 "):
                    raise ValueError("Expected linear walls and relative extrusion.")
                if not run:
                    run.append(start)
                run.append(point)
                continue
        elif not line.startswith(
            (
                "; CHANGE_LAYER",
                "; FEATURE: ",
                "; start printing object",
                "; stop printing object",
                "; WIPE_START",
            )
        ):
            continue
        if run:
            yield layer, feature, run
            run = []
        if line.startswith("; CHANGE_LAYER"):
            layer += 1
            active = False
        elif line.startswith("; FEATURE: "):
            feature = line[11:].strip()
        elif line.startswith("; start printing object"):
            active = True
            feature = ""
        elif line.startswith("; stop printing object"):
            active = False
    if run:
        yield layer, feature, run


def crosses_bend(points, cuts):
    """Require both cuts on one local extrusion, excluding long detours around the part."""
    distance = 0.0
    hits = [[], []]
    for a, b in pairwise(points):
        length = math.dist(a, b)
        for i, (axis, location, low, high) in enumerate(cuts):
            delta = b[axis] - a[axis]
            if not delta:
                continue
            t = (location - a[axis]) / delta
            other = a[1 - axis] + (b[1 - axis] - a[1 - axis]) * t
            if 0 <= t <= 1 and low <= other <= high:
                hits[i].append(distance + t * length)
        distance += length
    return any(abs(a - b) <= 4.5 for a in hits[0] for b in hits[1])


def check(folder, *, since=0, coupon=Coupon.GAP_025):
    result = read_report(folder, since)
    plates = result["sliced_plates"]
    if len(plates) != 1 or not isinstance(plates[0], dict) or str(plates[0].get("id")) != "1":
        raise SliceError("Expected reference plate 1 only.")
    plate = plates[0]
    if (
        plate.get("warning_message") != ""
        or not isinstance(plate.get("objects"), list)
        or len(plate["objects"]) != 2
        or not isinstance(plate.get("feature_type_times"), dict)
        or not math.isclose(result["layer_height"], 0.2, abs_tol=1e-6)
    ):
        raise SliceError("Review the reference plate and use 0.20 mm layers.")
    written = require_output(folder / "plate_1.gcode", "reference plate G-code", since)
    if not since:
        # Studio writes its completion report after the plate file. There is
        # no project timestamp or managed launch boundary in the offline CLI.
        require_output(folder / "result.json", "reference plate report", written)
    try:
        return check_paths(folder, plate, coupon)
    except (OSError, LookupError, TypeError, ArithmeticError, UnicodeError):
        raise SliceError("Incomplete reference plate data.") from None


def check_paths(folder, plate, coupon):
    if any(k.startswith("Support") and v for k, v in plate["feature_type_times"].items()):
        raise ValueError("Unexpected support paths on the reference plate.")
    boxes = sorted((o["bbox"] for o in plate["objects"]), key=lambda b: b["height"])
    parts = {}
    for box, (role, xyz) in zip(
        boxes, [("carriage", (14, 6.5, 10)), ("rail", (16, 6, 36))], strict=True
    ):
        actual = (box["width"], box["depth"], box["height"])
        if (
            not all(math.isfinite(box[k]) for k in ("x", "y", "z", "width", "depth", "height"))
            or math.dist(actual, xyz) > 0.001
            or abs(box["z"]) > 0.001
        ):
            raise ValueError("Expected full-size, upright, unrotated demo meshes on the bed.")
        parts[role] = (box["x"] + xyz[0] / 2, box["y"], round(xyz[2] / 0.2))
    # In the print pose the cavity moves out 1.5 times the gap change
    # (horizontal offset plus the vertical shift on a 1:2 flank).
    # Translate the carriage cuts without widening either probe.
    shift = 1.5 * (coupon.value - Coupon.GAP_025.value)
    hits = defaultdict(set)
    with (folder / "plate_1.gcode").open(encoding="utf8") as stream:
        for layer, wall, run in wall_runs(stream):
            for role, (cx, y0, count) in parts.items():
                if not 1 <= layer <= count:
                    continue
                for side, sign in (("left", -1), ("right", 1)):
                    offset = shift if role == "carriage" else 0
                    local = [((x - cx) * sign - offset, y - y0) for x, y in run]
                    if crosses_bend(local, CUTS[role]):
                        hits[role, side, wall].add(layer)
    missing = {}
    for role, (_, _, count) in parts.items():
        for side in ("left", "right"):
            for wall in sorted(WALLS):
                gaps = sorted(set(range(1, count + 1)) - hits[role, side, wall])
                if gaps:
                    missing[f"{role} {side} {wall}"] = gaps
    return missing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder", type=Path, help="Trusted CLI folder with result.json and plate_1.gcode"
    )
    parser.add_argument("--gap-mm", type=float, choices=[c.value for c in Coupon], default=0.25)
    args = parser.parse_args()
    try:
        missing = check(args.folder, coupon=Coupon(args.gap_mm))
    except ValueError as exc:
        parser.exit(1, f"Reference check failed. {exc}\n")
    if missing:
        raise SystemExit("Missing continuous bends by layer\n" + json.dumps(missing))
    print("Both inner and outer walls turn at both roots on all 50 carriage and 180 rail layers.")


if __name__ == "__main__":
    main()
