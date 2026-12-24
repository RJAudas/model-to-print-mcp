"""Compare the six world-axis bed faces of a verified STL in millimeters."""

import math
import struct
from collections import Counter

VECTOR = struct.Struct("<3f")
# The cyclic permutations preserve winding. For negative Z, also negate print X.
AXES = {"X": (1, 2, 0), "Y": (2, 0, 1), "Z": (0, 1, 2)}


def facets(data):
    for i in range(84, len(data), 50):
        yield tuple(VECTOR.unpack_from(data, i + j) for j in (12, 24, 36))


def projected(triangle):
    a, b, c = triangle
    x, y, z = (v - u for u, v in zip(a, b))
    i, j, k = (v - u for u, v in zip(a, c))
    return ((y * k - z * j) / 2, (z * i - x * k) / 2, (x * j - y * i) / 2)


def submerged(heights, level):
    """Area fraction of a triangle strictly below a section plane."""
    a, b, c = sorted(heights)
    if level <= a:
        return 0
    if level >= c:
        return 1
    if level < b:
        return (level - a) ** 2 / ((b - a) * (c - a))
    return 1 - (c - level) ** 2 / ((c - a) * (c - b))


def transition(data, axis, level, lower_faces, upper_faces):
    # Close the surface below the cut with a horizontal lid. Signed projected
    # areas sum to zero. Outward upper faces end here and cannot support a neck.
    below = -math.fsum(
        projected(t)[axis] * submerged((v[axis] for v in t), level) for t in facets(data)
    )
    overlap = max(0.0, below - upper_faces)
    widest = overlap + max(upper_faces, lower_faces)
    return {"level_mm": level, "joint_mm2": overlap, "fraction": overlap / widest}


def candidates(data, part):
    lo, hi = part["bounds_mm"]
    dims = part["dimensions_mm"]
    ledges = [Counter() for _ in AXES]
    beds, steep = Counter(), Counter()
    for t in facets(data):
        normal = projected(t)
        threshold = math.hypot(*normal) / math.sqrt(2)
        for k, area in enumerate(normal):
            if not area:
                continue
            direction = ("-" if area > 0 else "") + "XYZ"[k]
            a, b, c = (v[k] for v in t)
            end = hi[k] if area > 0 else lo[k]
            if max(abs(a - end), abs(b - end), abs(c - end)) <= 0.001:
                beds[direction] += abs(area)
            elif abs(area) > threshold + 1e-9:
                steep[direction] += abs(area)
            if a == b == c and lo[k] < a < hi[k]:
                ledges[k][a, area > 0] += abs(area)

    choices = {}
    for axis, (u, v, k) in AXES.items():
        # Bound the work on detailed meshes. The section is a whole-part
        # estimate. Prismatic arms are also checked separately by orientation.py.
        planes = ledges[k]
        levels = list(dict.fromkeys(h for (h, _), _area in planes.most_common(8)))[:4]
        weakest = min(
            (transition(data, k, h, planes[h, False], planes[h, True]) for h in levels),
            key=lambda hit: hit["fraction"],
            default=None,
        )
        footprint = max(dims[u] * dims[v], 1e-9)
        for direction in (axis, "-" + axis):
            risk = 1 - weakest["fraction"] if weakest else 0
            # Penalize abrupt loss of joint area in either direction. A flip
            # changes overhangs but cannot remove the interlayer connection.
            penalty = risk + steep[direction] / footprint + 0.25 * (1 - beds[direction] / footprint)
            choices[direction] = {
                "bed_mm2": beds[direction],
                "overhang_projection_mm2": steep[direction],
                "weakest_shelf": weakest,
                "penalty": penalty,
            }
    return choices


def best_face(choices, load):
    available = [a for a in choices if a[-1] != load]
    return min(
        available,
        key=lambda a: (
            not choices[a]["bed_mm2"],
            choices[a]["penalty"],
            -choices[a]["bed_mm2"],
            a != "Z",
            a.startswith("-"),
        ),
    )


def place(data, axis, part):
    """Move print copies to Z=0. Rotate all vertices and normals together."""
    u, v, k = AXES[axis[-1]]
    sign = -1 if axis.startswith("-") else 1
    lo, hi = part["bounds_mm"]
    base = lo[k] if sign == 1 else hi[k]
    for i in range(84, len(data), 50):
        for j in (0, 12, 24, 36):
            vec = VECTOR.unpack_from(data, i + j)
            VECTOR.pack_into(
                data, i + j, sign * vec[u], vec[v], sign * (vec[k] - (base if j else 0))
            )
    dims = [part["dimensions_mm"][index] for index in (u, v, k)]
    left, right = sorted([sign * lo[u], sign * hi[u]])
    return dict(part, dimensions_mm=dims, bounds_mm=[[left, lo[v], 0], [right, hi[v], dims[2]]])
