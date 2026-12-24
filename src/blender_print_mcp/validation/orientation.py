"""Select an end face for constant profiles loaded across their section.

Only the verified, private STL changes. Assembly-space poses stay authoritative
for Blender, clearance checks, motion history and stale-job detection.
"""

import struct
from collections import Counter
from itertools import pairwise

from ..process import PRINT_DEFAULTS
from .stl import verify

VECTOR = struct.Struct("<3f")
# In-plane axes followed by build direction. Cyclic permutations preserve winding.
AXES = {"X": (1, 2, 0), "Y": (2, 0, 1), "Z": (0, 1, 2)}


def profile_edges(facets):
    """Recognize a straight extrusion with two matching, triangulated end faces."""
    caps = {}
    sides = Counter()
    for triangle in facets:
        heights = {p[2] for p in triangle}
        points = [p[:2] for p in triangle]
        if len(heights) == 1:
            counts = caps.setdefault(heights.pop(), Counter())
            for a, b in zip(points, points[1:] + points[:1]):
                counts[tuple(sorted((a, b)))] += 1
        elif len(set(points)) == 2:
            sides[tuple(sorted(set(points)))] += 1
        else:
            raise ValueError("Tapered or twisted section. Review the print pose manually.")
    if len(caps) != 2 or not sides or set(sides.values()) != {2}:
        raise ValueError("Expected two matching flat ends and straight sides.")
    for counts in caps.values():
        if {edge for edge, count in counts.items() if count == 1} != sides.keys():
            raise ValueError("Different end profiles. Review load paths manually.")
    return list(sides)


def spans(edges, y, above):
    """Exact one-sided limit of horizontal material intervals at a shoulder."""
    xs = []
    for a, b in edges:
        (x0, y0), (x1, y1) = sorted((a, b), key=lambda p: p[1])
        intersects = y0 <= y < y1 if above else y0 < y <= y1
        if intersects:
            xs.append(x1 if y == y1 else x0 + (x1 - x0) * (y - y0) / (y1 - y0))
    xs.sort()
    if len(xs) % 2:
        raise ValueError("Ambiguous cross-section.")
    return [(a, b) for a, b in zip(xs[::2], xs[1::2]) if b > a]


def section_review(edges, length):
    """Keep separate roots separate. A large base must not mask one narrow arm."""
    heights = sorted({p[1] for edge in edges for p in edge})
    if len(heights) > 512:
        raise ValueError("Too many profile levels for a bounded root review.")
    area = 0
    shoulders = []
    for low, high in pairwise(heights):
        bottom = spans(edges, low, True)
        top = spans(edges, high, False)
        area += (high - low) * sum(b - a for a, b in bottom + top) / 2
        if high == heights[-1]:
            continue
        above = spans(edges, high, True)
        if top == above:
            continue
        widths = []
        # Both interval lists are ordered. Walk them once, even on a comb.
        i = j = 0
        while i < len(top) and j < len(above):
            a, b = top[i]
            c, d = above[j]
            width = min(b, d) - max(a, c)
            if width > 0:
                widths.append(width)
            if b <= d:
                i += 1
            if d <= b:
                j += 1
        if not widths or len(shoulders) >= 32 or len(widths) > 32:
            raise ValueError("Ambiguous or complex roots. Review this profile manually.")
        # Two faces compete for space at a narrow root. This is a width budget,
        # not a prediction of bead count, overlap or the load it will sustain.
        paths = 2 * int(PRINT_DEFAULTS["wall_loops"])
        shoulders.append(
            {
                "at_mm": high - heights[0],
                "below_mm": [b - a for a, b in top],
                "above_mm": [b - a for a, b in above],
                "root_widths_mm": widths,
                "flat_joint_areas_mm2": [width * length for width in widths],
                "width_per_path_mm": [width / paths for width in widths],
            }
        )
    return {
        "end_face_mm2": area,
        "shoulders": shoulders,
        "reason": (
            "Keep each root and its base in the same layer. Flipping a flat part "
            "leaves the same narrow interlayer joints."
            if shoulders
            else "Keep the complete load-bearing profile in each layer."
        ),
    }


def orient(path, part, axis):
    """Validate the source and the final file against independent expected bounds."""
    metrics = verify(path, part)
    if axis is None and not part["slide"]:
        return dict(metrics, orientation={"mode": "as_modeled", "roots_checked": False})
    if metrics["triangles"] > 4096:
        raise ValueError("End-face review supports simple extrusions up to 4096 triangles.")
    data = bytearray(path.read_bytes())
    offsets = range(84, len(data), 50)
    if part["slide"]:
        # A generated dovetail has exactly one straight extrusion axis. Never
        # infer that axis from the longest dimension (the carriage is short).
        candidates = [
            name
            for name, (_, _, k) in AXES.items()
            if len({VECTOR.unpack_from(data, i + j)[k] for i in offsets for j in (12, 24, 36)}) == 2
        ]
        if len(candidates) != 1 or (axis is not None and axis != candidates[0]):
            raise ValueError("Cannot confirm the slide axis. Review the evaluated profile.")
        axis = candidates[0]
    order = AXES[axis]
    lo, hi = part["bounds_mm"]
    base = lo[order[2]]
    facets = []
    for i in offsets:
        points = []
        for j in (0, 12, 24, 36):
            vector = VECTOR.unpack_from(data, i + j)
            a, b, c = (vector[k] for k in order)
            # The normal rotates too but never receives the bed translation.
            if j:
                c -= base
                points.append((a, b, c))
            VECTOR.pack_into(data, i + j, a, b, c)
        facets.append(points)
    dims = [part["dimensions_mm"][k] for k in order]
    edges = profile_edges(facets)
    review = section_review(edges, dims[2])
    if part["slide"]:
        # A quarter turn about the slide axis can swap the section axes.
        if not review["shoulders"]:
            review = section_review([((b, a), (d, c)) for (a, b), (c, d) in edges], dims[2])
            review["section_rise_axis"] = "X"
        required = {"rail": 1, "carriage": 2}.get(part["role"])
        if not any(len(s["root_widths_mm"]) == required for s in review["shoulders"]):
            raise ValueError("Slide roots could not be identified. Review the edited shape.")
    expected = dict(
        part,
        dimensions_mm=dims,
        bounds_mm=[[lo[order[0]], lo[order[1]], 0], [hi[order[0]], hi[order[1]], dims[2]]],
    )
    path.write_bytes(data)
    return dict(
        verify(path, expected),
        assembly_dimensions_mm=part["dimensions_mm"],
        orientation={
            "mode": "end_face",
            "build_axis": axis,
            "bed_face": "-" + axis,
            "print_axes": "".join("XYZ"[i] for i in order),
            "height_to_narrow_footprint": dims[2] / min(dims[:2]),
            "section_rise_axis": "Y",
            "toolpaths_verified": False,
            "review": "Check two continuous walls per bend, seam, first layer and bed stability.",
            **review,
        },
    )
