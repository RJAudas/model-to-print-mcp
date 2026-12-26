"""Read one trusted STL and check the millimeter triangles that Studio will see."""

import math
import struct
from collections import defaultdict
from io import BytesIO
from itertools import chain
from operator import sub

from .bed import VECTOR, facets, projected

SCALE = {"mm": 1, "cm": 10, "m": 1000, "in": 25.4}
LIMIT = 200_000
FACET = struct.Struct("<12fH")


def ascii_facets(raw):
    lines = (line.lower().split() for line in BytesIO(raw) if line.strip())

    def vector(row, prefix):
        if row[:-3] != prefix or any(b"_" in x for x in row[-3:]):
            raise ValueError("Invalid STL vector.")
        try:
            return tuple(map(float, row[-3:]))
        except ValueError:
            raise ValueError("Invalid STL number.") from None

    if next(lines, [])[:1] != [b"solid"]:
        raise ValueError("Expected one ASCII or binary STL.")
    while True:
        row = next(lines, [])
        if row[:1] == [b"endsolid"] and not next(lines, None):
            return
        normal = vector(row, [b"facet", b"normal"])
        if next(lines, []) != [b"outer", b"loop"]:
            raise ValueError("Missing STL loop.")
        yield normal, [vector(next(lines, []), [b"vertex"]) for _ in range(3)]
        if next(lines, []) != [b"endloop"] or next(lines, []) != [b"endfacet"]:
            raise ValueError("Incomplete STL facet.")


def triangles(raw):
    # A binary header can also start with 'solid'. Prefer an exact length match.
    if len(raw) >= 84 and len(raw) == 84 + 50 * struct.unpack_from("<I", raw, 80)[0]:
        for i, triangle in enumerate(facets(raw)):
            yield VECTOR.unpack_from(raw, 84 + i * 50), triangle
    else:
        yield from ascii_facets(raw)


def millimeters(raw, units):
    """Regenerate normals from winding and discard any source header or attributes."""
    scale = SCALE[units]
    data = bytearray(84)
    count = 0
    for count, (normal, points) in enumerate(triangles(raw), 1):
        if count > LIMIT:
            raise ValueError(f"Use a single STL up to {LIMIT} triangles.")
        if not all(map(math.isfinite, chain(normal, *points))):
            raise ValueError("Non-finite STL geometry.")
        try:
            xyz = [VECTOR.unpack(VECTOR.pack(*(x * scale for x in p))) for p in points]
        except OverflowError:
            raise ValueError("STL coordinates out of range. Check units.") from None
        area = projected(xyz)
        magnitude = math.hypot(*area)
        if not math.isfinite(magnitude) or magnitude < 1e-9:
            raise ValueError("Degenerate STL face. Check the solid and units.")
        data.extend(FACET.pack(*(x / magnitude for x in area), *chain(*xyz), 0))
    if not count:
        raise ValueError("Empty STL.")
    struct.pack_into("<I", data, 80, count)
    return data


def measure(data, expected):
    """Apply the solid criteria of blender.core.measure without Blender or repairs.

    At each vertex a closed, consistently wound surface has one cycle of
    neighbors. A second cycle would join two shells at just one point.
    """
    fans = defaultdict(dict)
    volumes = []
    origin = VECTOR.unpack_from(data, 96)
    for a, b, c in facets(data):
        for p, q, r in ((a, b, c), (b, c, a), (c, a, b)):
            if math.dist(p, q) < 1e-7:
                raise ValueError("Tiny STL edge. Check the solid and units.")
            if q in fans[p]:
                raise ValueError("Non-manifold edge or inconsistent STL winding.")
            fans[p][q] = r
        volumes.append(math.sumprod(projected((a, b, c)), map(sub, a, origin)) / 3)
    for neighbors in fans.values():
        first = current = next(iter(neighbors))
        for count in range(1, len(neighbors) + 1):
            current = neighbors.get(current)
            if current is None:
                raise ValueError("Open STL boundary.")
            if current == first:
                break
        if current != first or count != len(neighbors):
            raise ValueError("Non-manifold STL vertex.")
    remaining = set(fans)
    stack = [remaining.pop()]
    while stack:
        for point in fans[stack.pop()]:
            if point in remaining:
                remaining.remove(point)
                stack.append(point)
    if remaining:
        raise ValueError("Expected one connected STL solid.")
    volume = math.fsum(volumes)
    if volume <= 1e-7:
        raise ValueError("Expected positive STL volume. Check winding and units.")
    lo, hi = ([fn(p[i] for p in fans) for i in range(3)] for fn in (min, max))
    dims = [b - a for a, b in zip(lo, hi)]
    if not all(abs(a - b) <= 0.001 for a, b in zip(dims, expected, strict=True)):
        raise ValueError(f"Check STL units and expected XYZ dimensions. Measured {dims} mm.")
    return {
        "triangles": len(volumes),
        "bounds_mm": [lo, hi],
        "dimensions_mm": dims,
        "volume_mm3": volume,
        "slide": "",
        "role": "",
    }
