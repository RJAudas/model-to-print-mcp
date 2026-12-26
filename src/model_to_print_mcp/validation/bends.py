"""Find inside bends in a solid section and test the actual wall paths through them."""

import math
from dataclasses import dataclass
from itertools import pairwise

from .sections import POSITION_TOLERANCE


def unit(vector):
    if abs(vector) < 1e-6:
        raise ValueError("Degenerate bend direction.")
    return vector / abs(vector)


@dataclass(frozen=True)
class Bend:
    # XY points and the local direction of the contour at each probe.
    gates: tuple
    length: float
    side: int = 1  # Material to the left of a directed solid boundary.

    @property
    def corner(self):
        return self.gates[1][0]


@dataclass(frozen=True)
class Unmeasurable:
    corner: complex
    reason: str


def specified(before, corner, after, side, diameter):
    u, v = corner - before, after - corner
    if not all(1.5 * diameter <= abs(d) <= 12 * diameter for d in (u, v)):
        raise ValueError("Place bend probes 1.5 to 12 nozzle diameters from the corner.")
    a, b = unit(u), unit(v)
    if abs((a.conjugate() * b).real) > 0.985 or side not in ("left", "right"):
        raise ValueError("Use a real turn and specify which side contains material.")
    return Bend(
        ((before, a), (corner, unit(a + b)), (after, b)),
        abs(u) + abs(v),
        1 if side == "left" else -1,
    )


def on_section(bend, loops, diameter):
    """Locate all three marked points on one local, directed boundary walk."""
    found = False
    for loop in loops:
        hits = [[], [], []]
        length = 0
        for a, b in pairwise(loop + [loop[0]]):
            edge = b - a
            for (p, _), positions in zip(bend.gates, hits):
                t = min(1, max(0, ((p - a) / edge).real))
                if abs(p - (a + t * edge)) <= POSITION_TOLERANCE:
                    positions.append(length + t * abs(edge))
            length += abs(edge)
        if not any(hits):
            continue
        if found or not all(hits):
            return False
        # Adjacent edges can both match a vertex, including at the loop seam.
        for positions in hits:
            if any(
                abs(math.remainder(s - positions[0], length)) > 2 * POSITION_TOLERANCE
                for s in positions[1:]
            ):
                return False
        start, corner, end = (bend.side * positions[0] for positions in hits)
        to_turn, to_exit = (corner - start) % length, (end - start) % length
        if not 0 < to_turn < to_exit <= bend.length + 7 * diameter:
            return False
        found = True
    return found


def automatic(loop, diameter):
    """Include local concave turns, grouping adjacent facets of a small fillet."""
    n = len(loop)
    edges = [loop[(i + 1) % n] - p for i, p in enumerate(loop)]
    tangents = [unit(e) for e in edges]
    turns = []
    for i, t in enumerate(tangents):
        rotation = tangents[i - 1].conjugate() * t
        turns.append(-math.degrees(math.atan2(rotation.imag, rotation.real)))
    # Split at straight stretches or outward turns so a fillet crossing vertex
    # zero is processed once. A uniformly rounded bore has no localized root.
    start = next(
        (
            i
            for i in range(n)
            if turns[i] <= 0 or abs(edges[i - 1]) > 2.5 * diameter or turns[i] >= 30
        ),
        None,
    )
    if start is None:
        return
    groups = []
    for k in range(n):
        i = (start + k) % n
        if turns[i] <= 0:
            continue
        if (
            not groups
            or groups[-1][-1] != (i - 1) % n
            or abs(edges[i - 1]) > 2.5 * diameter
            or turns[i] >= 30
            or turns[i - 1] >= 30
        ):
            groups.append([])
        groups[-1].append(i)
    for group in groups:
        angle = sum(turns[i] for i in group)
        if angle < 30:
            continue
        i, j = group[0], group[-1]
        arc_length = sum(abs(edges[k]) for k in group[:-1])
        center = loop[group[len(group) // 2]]
        if len(group) % 2 == 0:
            center = (center + loop[group[len(group) // 2 - 1]]) / 2
        if angle >= 170 or arc_length > 12 * diameter:
            # A long, distributed curve requires an explicit load location.
            if len(group) > 1:
                continue
            yield Unmeasurable(center, "near-reversing inside bend")
            continue
        a, b = tangents[i - 1], tangents[j]
        mid = unit(a + b)
        left = min(3 * diameter, 0.65 * abs(edges[i - 1]))
        right = min(3 * diameter, 0.65 * abs(edges[j]))
        if min(left, right) < 0.5 * diameter:
            yield Unmeasurable(center, "too little surface to verify the inside bend")
            continue
        yield Bend(
            ((loop[i] - a * left, a), (center, mid), (loop[j] + b * right, b)),
            left + right + arc_length,
        )


def gate_hits(run, bend, diameter):
    """Measure local extrusion at entry, turn and exit.

    Rotation puts each gate on its own local Y axis. X is distance
    along the contour, and signed Y is depth from that face into the solid.
    """
    hits = [[], [], []]
    distance = 0
    for start, end in pairwise(run):
        length = abs(end - start)
        if not length:
            continue
        for k, (point, tangent) in enumerate(bend.gates):
            a = (start - point) * tangent.conjugate()
            b = (end - point) * tangent.conjugate()
            if not (a.real <= 0 <= b.real or b.real <= 0 <= a.real):
                continue
            delta = b.real - a.real
            if abs(delta) < 0.5 * length:
                continue
            t = -a.real / delta
            depth = bend.side * (a.imag + t * (b.imag - a.imag))
            # The bisector through a square outer corner reaches the second
            # path farther from the tip than either normal on the straight legs.
            if 0.04 * diameter <= depth <= (3.5 if k == 1 else 2.9) * diameter:
                hits[k].append((distance + t * length, depth, 1 if delta > 0 else -1))
        distance += length
    return hits


def crossings(run, bend, diameter, *, perimeter=None):
    hits = gate_hits(run, bend, diameter)
    if perimeter is not None:
        # For contour identification only, the seam may be at the turn.
        # Repeat actual hits in cyclic order without inventing an extrusion.
        for gate in hits:
            gate += [(d + perimeter, depth, sign) for d, depth, sign in gate]
    # Require three ordered crossings with consistent direction. A loop returning
    # the long way around the part cannot establish continuity across the root.
    limit = bend.length + 7 * diameter
    for x, d1, sign in hits[0]:
        for y, d2, s2 in hits[1]:
            if s2 != sign or not 0 < sign * (y - x) < limit:
                continue
            for z, d3, s3 in hits[2]:
                if s3 == sign and sign * (z - y) > 0 and sign * (z - x) <= limit:
                    yield d1, d2, d3


def surface_paths(run, bend, diameter, *, perimeter=None):
    for depths in crossings(run, bend, diameter, perimeter=perimeter):
        if max(depths) <= 1.55 * diameter:
            yield depths


def single_outer_trace(segments, bend, diameter):
    """Identify a repeated outer contour only to diagnose an absent inner wall."""
    if not segments or any(a[1] != b[0] for a, b in pairwise(segments)):
        return False
    trace = [complex(*segments[0][0]), *(complex(*b) for _, b, _ in segments)]
    gap = abs(trace[-1] - trace[0])
    if gap > diameter:
        return False
    perimeter = gap + sum(abs(b - a) for a, b in pairwise(trace))
    return any(surface_paths(trace, bend, diameter, perimeter=perimeter))


def continuous(bend, runs, diameter):
    """One surface path and a distinct backing path, neither interrupted."""
    outer, inner = [], []
    for feature, run in runs:
        if feature == "Outer wall":
            outer.extend(surface_paths(run, bend, diameter))
        elif feature == "Inner wall":
            inner.extend(crossings(run, bend, diameter))
    if not outer:
        return "missing continuous outer wall"
    if not inner:
        return "missing continuous inner wall"
    if not any(all(y - x >= 0.35 * diameter for x, y in zip(a, b)) for a in outer for b in inner):
        return "wall paths overlap or cross"
    return None
