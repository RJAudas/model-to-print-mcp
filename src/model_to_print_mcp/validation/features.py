"""Locate steep patches on evaluated geometry, without exporting or slicing."""

import base64
import math
from collections import defaultdict

from .bed import AXES, best_face, candidates, facets, projected
from .sections import contours


def patches(triangles, k, sign, bed):
    """Group adjacent downward triangles by shared mesh edges, not object name."""
    links = defaultdict(list)
    areas = {}
    for i, tri in enumerate(triangles):
        normal = projected(tri)
        area = -sign * normal[k]
        if area <= math.hypot(*normal) / math.sqrt(2) + 1e-9:
            continue
        if max(abs(v[k] - bed) for v in tri) <= 0.001:
            continue
        areas[i] = area
        for a, b in zip(tri, (*tri[1:], tri[0])):
            links[tuple(sorted((a, b)))].append(i)
    groups = []
    for seed in list(areas):
        if seed not in areas:
            continue
        pending = [seed]
        group = []
        area = 0
        while pending:
            i = pending.pop()
            if i not in areas:
                continue
            area += areas.pop(i)
            tri = triangles[i]
            group.append(tri)
            for a, b in zip(tri, (*tri[1:], tri[0])):
                pending.extend(links.pop(tuple(sorted((a, b))), []))
        groups.append((area, group))
    return sorted(groups, key=lambda item: -item[0])


def crossings(loops, x, y, swap):
    """Signed distances from the probe to section boundaries on a scanline."""
    offsets = []
    for loop in loops:
        for a, b in zip(loop, (*loop[1:], loop[0])):
            ax, ay = (a.imag, a.real) if swap else (a.real, a.imag)
            bx, by = (b.imag, b.real) if swap else (b.real, b.imag)
            if (ay > y) != (by > y):
                offsets.append(ax + (y - ay) * (bx - ax) / (by - ay) - x)
    return sorted(offsets)


def region(tris, area, group, axis, layer):
    u, v, k = AXES[axis[-1]]
    sign = -1 if axis.startswith("-") else 1
    points = [p for tri in group for p in tri]
    lo, hi = [[fn(c) for c in zip(*points)] for fn in (min, max)]
    # Probe inside a real triangle, not at a bounding-box center inside a hole.
    biggest = max(group, key=lambda tri: abs(projected(tri)[k]))
    center = [sum(c) / 3 for c in zip(*biggest)]
    height = sign * center[k] - layer / 2
    report = {"bounds_mm": [lo, hi], "probe_mm": center, "projection_mm2": round(area, 4)}
    try:
        below = list(contours(tris, height))
        above = list(contours(tris, height + layer))
    except ValueError as exc:
        return dict(report, kind="uncertain", reason=str(exc))
    spans, open_sides, anchors = [], [], []
    for swap, (a, b) in enumerate(((u, v), (v, u))):
        x, y = center[a], center[b]
        lower = crossings(below, x, y, swap)
        upper = crossings(above, x, y, swap)
        edges = []
        for direction in (-1, 1):
            gap = min((d * direction for d in lower if d * direction > 0), default=None)
            side = ("-" if direction < 0 else "") + "XYZ"[a]
            if gap is None:
                open_sides.append(side)
                continue
            # An anchor must actually join this material in the next section.
            reach = min((d * direction for d in upper if d * direction > 0), default=0)
            if sum(d > 0 for d in upper) % 2 and reach > gap + 1e-5:
                edges.append(gap)
                anchors.append(side)
        if len(edges) == 2:
            spans.append({"axis": "XYZ"[a], "length_mm": round(sum(edges), 4)})
    if spans:
        kind = "possible_bridge"
    elif anchors:
        kind = "one_sided_overhang"
    elif hi[k] - lo[k] < layer:
        kind = "unsupported_start"
    else:
        kind = "sloped_overhang"
    return dict(
        report,
        kind=kind,
        anchors=anchors,
        spans=spans,
        open_sides=open_sides,
        support_access="restricted" if not open_sides else "side opening sampled",
    )


def analyze(part, packed, layer, build=None):
    data = base64.b64decode(packed, validate=True)
    if len(data) != 84 + 50 * part["triangles"]:
        raise ValueError("Incomplete feature geometry.")
    choices = candidates(data, part)
    triangles = list(facets(data))
    for axis, choice in choices.items():
        sign = -1 if axis.startswith("-") else 1
        u, v, k = AXES[axis[-1]]
        bed = part["bounds_mm"][int(sign < 0)][k]
        groups = patches(triangles, k, sign, bed)
        if not groups:
            choice.update(regions=[], omitted_regions=0)
            continue
        oriented = [tuple((p[u], p[v], sign * p[k]) for p in tri) for tri in triangles]
        # Bound the section work; make missing evidence explicit on detailed imports.
        limit = min(10, max(1, 120000 // len(triangles)))
        choice["regions"] = [
            region(oriented, area, group, axis, layer) for area, group in groups[:limit]
        ]
        choice["omitted_regions"] = max(0, len(groups) - limit)
    axis = build or best_face(choices, None)
    return {
        "build_axis": axis,
        "poses": choices,
        "layer_mm": layer,
        "scope": "Design estimates. Check bridge material limits, support extraction, "
        "finish, seams and strength. A side ray alone does not prove access.",
    }
