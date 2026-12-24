"""Choose a print pose, favoring continuous load paths through narrow roots.

Only the verified, private STL changes. Assembly-space poses stay authoritative
for Blender, clearance checks, motion history and stale-job detection.
"""

from collections import Counter
from itertools import pairwise

from ..process import PRINT_DEFAULTS
from .bed import AXES, best_face, candidates, facets, place
from .stl import verify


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


def profile(data, part, axis):
    u, v, k = AXES[axis]
    aligned = [[(p[u], p[v], p[k]) for p in tri] for tri in facets(data)]
    edges = profile_edges(aligned)
    length = part["dimensions_mm"][k]
    review = section_review(edges, length)
    review["section_rise_axis"] = "Y"
    required = {"rail": 1, "carriage": 2}.get(part["role"]) if part["slide"] else None
    if not review["shoulders"] or (required and not has_roots(review, required)):
        alternate = section_review([((b, a), (d, c)) for (a, b), (c, d) in edges], length)
        if alternate["shoulders"]:
            review = dict(alternate, section_rise_axis="X")
    if part["slide"] and (not required or not has_roots(review, required)):
        raise ValueError("Slide roots could not be identified. Review the edited shape.")
    return review


def has_roots(review, count):
    return any(len(s["root_widths_mm"]) == count for s in review["shoulders"])


def find_profile(data, part, axis):
    required = bool(part["slide"] or axis)
    if part["triangles"] > 4096:
        if required:
            raise ValueError("End-face review supports simple extrusions up to 4096 triangles.")
        return None, {}
    if part["slide"]:
        possible = [
            name
            for name, (_, _, k) in AXES.items()
            if len({v[k] for t in facets(data) for v in t}) == 2
        ]
        if len(possible) != 1 or (axis and axis != possible[0]):
            raise ValueError("Cannot confirm the slide axis. Review the evaluated profile.")
        axis = possible[0]
    if axis:
        return axis, profile(data, part, axis)
    for name in AXES:
        try:
            review = profile(data, part, name)
        except ValueError:
            continue
        if review["shoulders"]:
            return name, review
    return None, {}


def orient(path, part, axis=None, *, build=None, load=None):
    """Apply the same review to generated and existing parts before release."""
    verify(path, part)
    data = bytearray(path.read_bytes())
    choices = candidates(data, part)
    preferred, review = find_profile(data, part, axis)
    if axis or part["slide"]:
        if preferred == load:
            raise ValueError(
                f"{path.name} has load axis {load} along the required profile's build direction. "
                "The load must stay in the layer plane. Review the design before exporting."
            )
        if build and build != preferred:
            raise ValueError(
                f"{path.name} cannot use build direction {build}. The profile requires {preferred}. "
                "Omit the build override to use the required direction."
            )
    if build and build[-1] == load:
        raise ValueError("The specified load must stay in the layer plane.")
    if preferred == load:
        preferred = None
    direction = build or preferred or best_face(choices, load)
    if direction == preferred:
        mode = "end_face"
    else:
        mode = "reviewed" if build else "bed_comparison"
        review = {
            "reason": (
                "Use the requested build direction."
                if build
                else "Compare interlayer area, overhang projection and bed contact."
            )
        }
    expected = place(data, direction, part)
    dims = expected["dimensions_mm"]
    path.write_bytes(data)
    basis = "".join("XYZ"[i] for i in AXES[direction[-1]])
    reverse = direction.startswith("-")
    return dict(
        verify(path, expected),
        assembly_dimensions_mm=part["dimensions_mm"],
        orientation={
            "mode": mode,
            "build_axis": direction,
            "load_axis": load,
            "bed_face": direction[-1] if reverse else "-" + direction,
            "print_axes": f"-{basis[:2]}-{basis[2]}" if reverse else basis,
            "height_to_narrow_footprint": dims[2] / min(dims[:2]) if min(dims[:2]) else None,
            "candidates": choices,
            "roots_checked": bool(review.get("shoulders")),
            "toolpaths_verified": False,
            "review": "Compare checked bends to the actual load. Verify seam, first layer and stability.",
            **review,
        },
    )
