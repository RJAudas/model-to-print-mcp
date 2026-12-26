"""Find inside bends in a solid section and test the actual wall paths through them."""

import math
from dataclasses import dataclass
from itertools import pairwise

from .sections import POSITION_TOLERANCE
from .slice import SliceError

WALL_SEPARATION = 0.35  # Nozzle diameters between independent wall paths.
OUTER_DEPTH = 1.55  # Maximum outer wall depth in nozzle diameters.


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
        raise SliceError("Place bend probes 1.5 to 12 nozzle diameters from the corner.")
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


def crossings(run, bend, diameter, *, perimeter=None, loops=()):
    hits = gate_hits(run, bend, diameter)
    if perimeter is not None:
        if not single_surface_hits(hits, bend, diameter, loops):
            return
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


def surface_paths(run, bend, diameter, *, perimeter=None, loops=()):
    for depths in crossings(run, bend, diameter, perimeter=perimeter, loops=loops):
        if max(depths) <= OUTER_DEPTH * diameter:
            yield depths


def simple_contour(ring, perimeter, diameter):
    """Exclude joined laps, including returns to the interior of another edge."""
    if len(ring) < 4 or len(set(ring[:-1])) != len(ring) - 1:
        return False
    # Check nearby edges in X order. Retain distance along the ring so small
    # consecutive moves and the two sides of the seam are not separate laps.
    clearance = WALL_SEPARATION * diameter
    edges = []
    distance = 0
    for a, b in pairwise(ring):
        edges.append((min(a.real, b.real), max(a.real, b.real), a, b, distance))
        distance += abs(b - a)

    def revisits_edge(p, at, a, b, offset):
        t = min(1, max(0, ((p - a) / (b - a)).real))
        separation = abs(p - (a + t * (b - a)))
        travel = abs(math.remainder(at - offset - t * abs(b - a), perimeter))
        # Within a nozzle length, fine subdivisions can be close together.
        # Farther round the contour, require the same separation as two walls.
        if travel > diameter:
            return separation < clearance
        return separation < POSITION_TOLERANCE < travel

    active = []
    for left, right, a, b, start in sorted(edges, key=lambda edge: edge[0]):
        active = [edge for edge in active if edge[0] + clearance >= left]
        for _, c, d, offset in active:
            if max(a.imag, b.imag) + clearance < min(c.imag, d.imag) or (
                max(c.imag, d.imag) + clearance < min(a.imag, b.imag)
            ):
                continue
            if (
                revisits_edge(a, start, c, d, offset)
                or revisits_edge(b, start + abs(b - a), c, d, offset)
                or revisits_edge(c, offset, a, b, start)
                or revisits_edge(d, offset + abs(d - c), a, b, start)
            ):
                return False
            # Two long moves can cross without any close endpoints.
            if ((c - a) / (b - a)).imag * ((d - a) / (b - a)).imag < 0 and (
                ((a - c) / (d - c)).imag * ((b - c) / (d - c)).imag < 0
            ):
                return False
        active.append((right, a, b, start))
    return True


def section_depth(loops, gate, side):
    """First boundary along the inward normal, in the gate's local coordinates."""
    point, tangent = gate
    nearest = math.inf
    for loop in loops:
        for a, b in pairwise(loop + [loop[0]]):
            a = (a - point) * tangent.conjugate()
            b = (b - point) * tangent.conjugate()
            if (a.real > 0) == (b.real > 0):
                continue
            t = -a.real / (b.real - a.real)
            depth = side * (a.imag + t * (b.imag - a.imag))
            if depth > POSITION_TOLERANCE:
                nearest = min(nearest, depth)
    return nearest


def single_surface_hits(hits, bend, diameter, loops):
    """Keep one track on the tested face, allowing a thin part's opposite face."""
    for gate, samples in zip(bend.gates, hits):
        # Adjacent segments can both hit a gate at their shared vertex.
        tracks = {}
        for _, depth, direction in samples:
            if direction in tracks and abs(tracks[direction] - depth) > POSITION_TOLERANCE:
                return False
            tracks[direction] = depth
        if len(tracks) == 2:
            near, far = sorted(tracks.values())
            thickness = section_depth(loops, gate, bend.side)
            if not (near < thickness / 2 < far and 0 < thickness - far <= OUTER_DEPTH * diameter):
                return False
            samples[:] = [hit for hit in samples if hit[1] < thickness / 2]
    return True


def single_outer_trace(segments, bend, diameter, loops=()):
    """Identify a repeated outer contour only to diagnose an absent inner wall."""
    if not segments or any(a[1] != b[0] for a, b in pairwise(segments)):
        return False
    trace = [complex(*segments[0][0]), *(complex(*b) for _, b, _ in segments)]
    gap = abs(trace[-1] - trace[0])
    if gap > diameter:
        return False
    # Close a small seam for the shape check only. Gate hits must be extruded.
    ring = trace + [trace[0]] if gap else trace
    perimeter = sum(abs(b - a) for a, b in pairwise(ring))
    if not simple_contour(ring, perimeter, diameter):
        return False
    return any(surface_paths(trace, bend, diameter, perimeter=perimeter, loops=loops))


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
    separation = WALL_SEPARATION * diameter
    if not any(all(y - x >= separation for x, y in zip(a, b)) for a in outer for b in inner):
        return "wall paths overlap or cross"
    return None
