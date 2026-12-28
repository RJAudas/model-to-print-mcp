"""Cover each downward patch of the selected pose, independent of the short pose report."""

import base64
import math
import struct

from .bed import best_face, candidates, facets, place, projected
from .features import patches
from .orientation import find_profile
from .stl import verify


def samples(group):
    """A regular grid on the actual underside, with a fallback for narrow patches."""
    points = [p for tri in group for p in tri]
    intervals = []
    for axis in (0, 1):
        coords = [p[axis] for p in points]
        lo, hi = min(coords), max(coords)
        count = max(1, math.ceil((hi - lo) / 4))
        intervals.append((lo, (hi - lo) / count, count))
    if math.prod(n for _, _, n in intervals) > 10000:
        raise ValueError("Support area too large to assess. Review the print orientation.")

    def grid(tri, axis):
        origin, step, n = intervals[axis]
        low, high = (fn(p[axis] for p in tri) for fn in (min, max))
        for i in range(max(0, int((low - origin) / step)), min(n, int((high - origin) / step) + 1)):
            yield origin + (i + 0.5) * step

    seen = set()
    for tri in group:
        a, b, c = tri
        nx, ny, nz = projected(tri)
        for x in grid(tri, 0):
            for y in grid(tri, 1):
                if any(
                    (x - p[0]) * (q[1] - p[1]) < (y - p[1]) * (q[0] - p[0]) - 1e-7
                    for p, q in ((a, b), (b, c), (c, a))
                ):
                    continue
                z = a[2] - (nx * (x - a[0]) + ny * (y - a[1])) / nz
                point = (x, y, round(z, 5))
                if point not in seen:
                    seen.add(point)
                    yield point
    if not seen:
        biggest = max(group, key=lambda tri: abs(projected(tri)[2]))
        yield tuple(sum(c) / 3 for c in zip(*biggest))


def targets(part, packed, build, points, layer, bridge):
    data = bytearray(base64.b64decode(packed, validate=True))
    if len(data) != 84 + 50 * part["triangles"]:
        raise ValueError("Incomplete support geometry.")
    if not build:
        profile, _ = find_profile(data, part, None)
        build = profile or best_face(candidates(data, part), None)
    placed = place(data, build, part)
    groups = patches(list(facets(data)), 2, 1, 0)
    probes = []
    for index, (_, group) in enumerate(groups, 1):
        for point in samples(group):
            probes.append((index, point))
            if len(probes) > 10000:
                raise ValueError("Support review incomplete. Revisit the print orientation.")
    return {
        "build_axis": build,
        "layer_mm": layer,
        "bridge_mm": bridge,
        "regions": len(groups),
        "probes": probes,
        "requested": points,
        "bounds": placed["bounds_mm"],
    }


def attach(path, part, plan, metrics, slots=None, material=None):
    """Append only individually verified Blender shells. Use the owner's bed datum."""
    data = bytearray(path.read_bytes())
    axis = metrics["orientation"]["build_axis"]
    if axis != plan["build_axis"]:
        raise ValueError("Print pose changed. Repeat support assessment and approval.")
    metrics["supports"] = plan
    if not plan["posts"]:
        return
    for post in plan["posts"]:
        source = path.with_name(f"part-{post['id']}.stl")
        verify(source, post)
        shell = bytearray(source.read_bytes())
        placed = place(shell, axis, part)
        data.extend(shell[84:])
        if slots is not None:
            slots.extend([material] * post["triangles"])
        source.unlink()
    count = metrics["triangles"] + sum(p["triangles"] for p in plan["posts"])
    struct.pack_into("<I", data, 80, count)
    path.write_bytes(data)
    metrics.update(verify(path, dict(placed, triangles=count)))
