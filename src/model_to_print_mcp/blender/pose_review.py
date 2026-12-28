"""Evaluate posed surfaces in world space, independently of print-solid eligibility."""

import base64
import json
import math
import zlib
from functools import cached_property

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import intersect_line_line

if "run_request" not in globals():
    from .core import object_id, resolve
    from .rig import pose_contacts, pose_members, pose_rig, rig_state, skeleton


class PoseSurface:
    def __init__(self, points, triangles):
        if not points or not triangles:
            raise ValueError("Pose inspection needs mesh surfaces.")
        self.points = points
        self.triangles = triangles
        self.tree = BVHTree.FromPolygons(points, triangles, all_triangles=True)
        self.coords = np.asarray(points)
        self.low = Vector(self.coords.min(axis=0))
        self.high = Vector(self.coords.max(axis=0))

    @cached_property
    def shell_bounds(self):
        """Group connected triangles without splitting the evaluated mesh."""
        faces = np.asarray(self.triangles, dtype=np.int32)
        labels = np.arange(len(self.points), dtype=np.int32)
        while True:
            # Merge the current roots of each triangle and shorten parent paths.
            roots = labels[faces]
            smallest = roots.min(axis=1, keepdims=True)
            if np.all(roots == smallest):
                break
            np.minimum.at(labels, roots, smallest)
            labels = labels[labels]

        components, groups = np.unique(labels, return_inverse=True)
        low = np.full((len(components), 3), np.inf)
        high = np.full_like(low, -np.inf)
        np.minimum.at(low, groups, self.coords)
        np.maximum.at(high, groups, self.coords)
        return low, high

    def nearest(self, point):
        return self.tree.find_nearest(point)

    def contains(self, point):
        # Use odd/even crossings, independent of a mirrored object's winding.
        if any(x <= a or x >= b for x, a, b in zip(point, self.low, self.high)):
            return False
        # Cast away from the nearest surface first. A clear path to the
        # outside proves exclusion even for props built from touching shells.
        away = point - self.nearest(point)[0]
        if away.length > 1e-5 and self.tree.ray_cast(point, away.normalized())[0] is None:
            return False
        votes = []
        for ray in ((1, 0.137, 0.293), (-0.37, 1, 0.191), (0.213, 0.431, -1)):
            direction = Vector(ray).normalized()
            origin = Vector(point)
            for i in range(128):
                hit = self.tree.ray_cast(origin, direction)[0]
                if hit is None:
                    # An unobstructed ray escapes a closed solid. Other rays may
                    # cross a shared face between shells and see an odd count.
                    if i == 0:
                        return False
                    votes.append(bool(i % 2))
                    break
                origin = hit + direction * 0.00005
        if len(votes) < 3 or len(set(votes)) > 1:
            return None
        return votes[0]


def pose_surface(obj, regions=()):
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    try:
        matrix = evaluated.matrix_world
        mesh.calc_loop_triangles()
        points = [matrix @ v.co for v in mesh.vertices]
        triangles = [tuple(t.vertices) for t in mesh.loop_triangles]
        result = PoseSurface(points, triangles)
        result.patches = {}
        if regions:
            groups = {g.index: g.name for g in obj.vertex_groups if g.name in regions}
            # Assign a face only where at least two vertices belong to the contact.
            owners = [None] * len(points)
            for v in mesh.vertices:
                for g in v.groups:
                    if g.group in groups and g.weight >= 0.5:
                        owners[v.index] = groups[g.group]
                        break
            for face in triangles:
                a, b, c = (owners[i] for i in face)
                name = a if a == b or a == c else b if b == c else None
                if name:
                    selected, faces = result.patches.setdefault(name, (set(), []))
                    selected.update(face)
                    faces.append(face)
        # Open shells support distance queries but do not prove inside vs outside.
        edges = np.asarray(triangles, dtype=np.int32)
        pairs = np.concatenate((edges[:, [0, 1]], edges[:, [1, 2]], edges[:, [2, 0]]))
        pairs.sort(axis=1)
        key = pairs[:, 0].astype(np.int64) * len(points) + pairs[:, 1]
        result.closed = bool(np.all(np.unique(key, return_counts=True)[1] == 2))
        return result
    finally:
        evaluated.to_mesh_clear()


def pose_patch(surfaces, name):
    points, faces = [], []
    for surface in surfaces:
        if name not in surface.patches:
            continue
        ids, triangles = surface.patches[name]
        remap = {key: index for index, key in enumerate(ids, len(points))}
        points.extend(surface.points[i] for i in ids)
        faces.extend(tuple(remap[i] for i in face) for face in triangles)
    return PoseSurface(points, faces) if faces else None


def pose_crosses(a, b, locations=None):
    """Ignore mere coplanar contact. Test both faces for a transverse crossing."""
    for i, j in a.tree.overlap(b.tree):
        left = [a.points[k] for k in a.triangles[i]]
        right = [b.points[k] for k in b.triangles[j]]
        for tri, other in ((left, right), (right, left)):
            p, q, r = tri
            normal = (q - p).cross(r - p).normalized()
            d = [(v - p).dot(normal) for v in other]
            if min(d) >= -1e-5 or max(d) <= 1e-5:
                break
        else:
            if locations is not None:
                # A point on the crossing face for framing the next close-up.
                locations.append(list(sum(left, Vector()) / 3))
            return True
    return False


def pose_inside(a, b):
    # With no surface crossings a single interior vertex establishes containment.
    uncertain = False
    mask = np.all((a.coords > np.asarray(b.low)) & (a.coords < np.asarray(b.high)), axis=1)
    for index in np.flatnonzero(mask):
        point = a.points[index]
        if b.nearest(point)[3] <= 1e-5:
            continue
        inside = b.contains(point)
        if inside:
            return True if b.closed else None
        uncertain |= inside is None
    return None if uncertain else False


def pose_collision(a, b, locations=None):
    if any(x < y or z < w for x, y, z, w in zip(a.high, b.low, b.high, a.low)):
        return "clear"
    if pose_crosses(a, b, locations):
        return "intersecting"
    if not a.closed or not b.closed:
        return "unverified"
    checks = [pose_inside(a, b), pose_inside(b, a)]
    if any(checks):
        return "intersecting"
    uncertain = None in checks
    for middle in pose_overlap_centers(a, b):
        if min(a.nearest(middle)[3], b.nearest(middle)[3]) <= 1e-5:
            continue
        inside = (a.contains(middle), b.contains(middle))
        if all(inside):
            return "intersecting"
        if False not in inside:
            uncertain = True
    return "unverified" if uncertain else "clear"


def pose_overlap_centers(a, b):
    # Aligned faces can hide a volume overlap from both edge and vertex tests.
    low = np.maximum(a.low, b.low)
    high = np.minimum(a.high, b.high)
    if not np.all(high - low > 2e-5):
        return
    yield Vector((low + high) / 2)

    # The overall midpoint may lie between shells. Probe each overlapping
    # pair as well, skipping pairs that only share a boundary plane.
    starts, ends = a.shell_bounds
    lows, highs = b.shell_bounds
    if len(starts) == len(lows) == 1:
        return
    for start, end in zip(starts, ends):
        low = np.maximum(start, lows)
        high = np.minimum(end, highs)
        for index in np.flatnonzero(np.all(high - low > 2e-5, axis=1)):
            yield Vector((low[index] + high[index]) / 2)


def pose_edge_gap(patch, prop, best, limit):
    # A finger edge and a hilt edge can touch between all their vertices.
    # Only pull nearby triangles from the prop tree, even on a dense import.
    edges = set()
    for i, j, k in patch.triangles:
        for u, v in ((i, j), (j, k), (k, i)):
            if (v, u) in edges:
                continue
            edges.add((u, v))
            a, b = patch.points[u], patch.points[v]
            middle = (a + b) * 0.5
            radius = (b - a).length * 0.5 + min(limit, best[0])
            for _, _, face, _ in prop.tree.find_nearest_range(middle, radius):
                x, y, z = (prop.points[index] for index in prop.triangles[face])
                for c, d in ((x, y), (y, z), (z, x)):
                    pair = intersect_line_line(a, b, c, d)
                    if pair is None:
                        continue
                    p, q = pair
                    if (p - a).dot(p - b) <= 0 and (q - c).dot(q - d) <= 0:
                        distance = (p - q).length
                        if distance < best[0]:
                            best = (distance, p, q)
    return best


def pose_distance(patch, prop, tolerance):
    # Bidirectional vertex-to-surface minimum. A close point alone cannot exclude crossings.
    best = (float("inf"), None, None)
    for a, b in ((patch, prop), (prop, patch)):
        candidates = a.points
        if a is prop:
            nearby = np.all(
                (a.coords >= np.asarray(b.low) - best[0])
                & (a.coords <= np.asarray(b.high) + best[0]),
                axis=1,
            )
            candidates = (a.points[i] for i in np.flatnonzero(nearby))
        for p in candidates:
            hit, _, _, distance = b.nearest(p)
            if distance < best[0]:
                best = (distance, p, hit) if a is patch else (distance, hit, p)
    if best[0] > tolerance:
        best = pose_edge_gap(patch, prop, best, tolerance)
    return best


def pose_fit(models, props, contacts, keep_clear, tolerance):
    collisions = []
    for key, prop in props.items():
        for obj, model in models.items():
            locations = []
            status = pose_collision(model, prop, locations)
            collisions.append(
                {
                    "model_id": object_id(obj),
                    "prop_id": key,
                    "status": status,
                    "crossing_face_mm": locations[0] if locations else None,
                }
            )
    results = []
    for c in contacts:
        patch = pose_patch(models.values(), c["bone"])
        if not patch:
            results.append(dict(c, status="unverified", reason="No weighted surface here."))
            continue
        key = c["prop_id"]
        gap, point, target = pose_distance(patch, props[key], tolerance)
        statuses = {r["status"] for r in collisions if r["prop_id"] == key}
        status = "gap" if gap > tolerance else "touching"
        if pose_crosses(patch, props[key]):
            status = "intersecting"
        elif "unverified" in statuses or ("intersecting" in statuses and status == "touching"):
            status = "unverified"
        results.append(
            dict(c, status=status, gap_mm=gap, on_model_mm=list(point), on_prop_mm=list(target))
        )
    zones = []
    for box in keep_clear:
        lo, hi = box["low_mm"], box["high_mm"]
        vertices = [
            Vector((x, y, z))
            for x in (lo[0], hi[0])
            for y in (lo[1], hi[1])
            for z in (lo[2], hi[2])
        ]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        volume = PoseSurface(
            vertices, [tri for a, b, c, d in faces for tri in ((a, b, c), (c, d, a))]
        )
        volume.closed = True
        for obj, model in models.items():
            zones.append(dict(box, model_id=object_id(obj), status=pose_collision(model, volume)))
    verified = all(item["status"] == "touching" for item in results) and all(
        item["status"] == "clear" for item in collisions + zones
    )
    return {
        "contacts": results,
        "collisions": collisions,
        "keep_clear": zones,
        "verified": verified if results or zones or not verified else None,
        "contact_tolerance_mm": tolerance,
        "scope": "Named contact patches, character vs listed props and keep-clear boxes only. "
        "Sampled surface distance. Review detail and self-contact visually.",
    }


def pose_stop_angle(rig, models, bone, axis, angle, name, checks):
    """Find the first touch along a rotation. Use a rigid prediction, then recheck the skin."""
    end = rig.pose.bones.get(name)
    targets = {c["prop_id"] for c in checks if c["bone"] == name}
    if not end or (bone != end and bone not in end.parent_recursive) or len(targets) != 1:
        raise ValueError("Choose a descendant with one saved contact target.")
    prop = pose_surface(resolve(list(targets))[0])
    patch = pose_patch([pose_surface(m, {name}) for m in models], name)
    if not patch or not prop.closed:
        raise ValueError("Need a weighted contact surface and a closed prop to stop automatically.")
    origin = rig.matrix_world @ bone.head
    relative = [p - origin for p in patch.points]
    radius = max(axis.cross(p).length for p in relative)
    if radius < 1e-6 or not angle:
        raise ValueError("Choose an axis and sweep that move the contact.")
    if pose_crosses(patch, prop) or pose_inside(patch, prop) is not False:
        raise ValueError("Contact already intersects or is uncertain. Back off before closing.")

    def swept(step):
        rotation = Matrix.Rotation(math.copysign(step, angle), 3, axis)
        return PoseSurface([origin + rotation @ p for p in relative], patch.triangles)

    progress, current = 0, patch
    for _ in range(96):
        gap = min(prop.nearest(p)[3] for p in current.points)
        if gap <= 0.001:
            return math.copysign(progress, angle)
        if progress >= abs(angle):
            break
        advance = min(abs(angle), progress + min(gap / radius, math.radians(5)))
        current = swept(advance)
        if pose_crosses(current, prop):
            # A triangle edge got there before a vertex. Approach from the free side.
            for _ in range(18):
                mid = (progress + advance) * 0.5
                if pose_crosses(swept(mid), prop):
                    advance = mid
                else:
                    progress = mid
            return math.copysign(max(0, progress - 0.0001 / radius), angle)
        progress = advance
    raise ValueError(f"No reliable touch for {name} within the sweep. Reinspect or adjust reach.")


def pose_sections(surface, section):
    """Find connected contours by intersecting mesh edges, without changing topology."""
    axis = "XYZ".index(section["axis"])
    at = section["at_mm"]
    if not surface.low[axis] <= at < surface.high[axis]:
        return []
    xyz = surface.coords
    triangles = np.asarray(surface.triangles, dtype=np.int32)
    sides = xyz[:, axis] > at
    mask = sides[triangles]
    crossing = triangles[mask.any(axis=1) & ~mask.all(axis=1)]
    links = {}
    for a, b, c in crossing:
        first, second = [
            (min(i, j), max(i, j)) for i, j in ((a, b), (b, c), (c, a)) if sides[i] != sides[j]
        ]
        links.setdefault(first, set()).add(second)
        links.setdefault(second, set()).add(first)
    contours = []
    while links:
        stack = [next(iter(links))]
        points = []
        closed = True
        while stack:
            edge = stack.pop()
            if edge not in links:
                continue
            neighbors = links.pop(edge)
            closed &= len(neighbors) == 2
            stack.extend(neighbors)
            start, end = xyz[list(edge)]
            points.append(start + (end - start) * ((at - start[axis]) / (end[axis] - start[axis])))
        lo, hi = np.min(points, axis=0), np.max(points, axis=0)
        contours.append(
            {"center_mm": ((hi + lo) / 2).tolist(), "size_mm": (hi - lo).tolist(), "closed": closed}
        )
    return sorted(contours, key=lambda item: -sum(item["size_mm"]))[:32]


def pose_picture(surfaces, center, span, view, guides, size=400):
    axes = {
        "front": ((1, 0, 0), (0, 0, 1)),
        "back": ((-1, 0, 0), (0, 0, 1)),
        "right": ((0, 1, 0), (0, 0, 1)),
        "left": ((0, -1, 0), (0, 0, 1)),
        "top": ((1, 0, 0), (0, 1, 0)),
        "bottom": ((1, 0, 0), (0, -1, 0)),
        "three_quarter": ((0.8, 0.6, 0), (-0.3, 0.4, 0.8660254)),
    }
    right, up = map(Vector, axes[view])
    ray = up.cross(right).normalized()
    depth = max((abs((s.low - center).dot(ray)) + (s.high - s.low).length) for s, _ in surfaces) + 1
    corner = center + (up - right) * (span / 2) - ray * depth
    dx, dy = right * (span / size), -up * (span / size)
    lamp = (-ray + up * 0.65 - right * 0.35).normalized()
    pixels = np.full((size, size, 3), (240, 245, 249), dtype=np.uint8)
    zbuffer = np.full((size, size), np.inf)
    for surface, color in surfaces:
        cast = surface.tree.ray_cast
        for y in range(size):
            row = corner + dy * (y + 0.5)
            for x in range(size):
                _, normal, _, distance = cast(row + dx * (x + 0.5), ray)
                if distance is not None and distance < zbuffer[y, x]:
                    light = 0.32 + 0.48 * max(0, normal.dot(lamp)) + 0.20 * abs(normal.dot(ray))
                    pixels[y, x] = (color[0] * light, color[1] * light, color[2] * light)
                    zbuffer[y, x] = distance

    def project(point):
        offset = Vector(point) - center
        return [
            round(size * (0.5 + offset.dot(right) / span), 2),
            round(size * (0.5 - offset.dot(up) / span), 2),
        ]

    return {
        "rgb": base64.b64encode(zlib.compress(pixels.tobytes())).decode(),
        "size": size,
        "view": view,
        "center_mm": list(center),
        "span_mm": span,
        "right": list(right),
        "up": list(up),
        "guides": [
            [name, project(head), project(tail)] for name, (head, tail, _) in guides.items()
        ],
    }


def inspect_pose(
    model_ids,
    prop_ids,
    guides,
    contacts,
    keep_clear,
    tolerance_mm,
    views,
    focus_mm,
    span_mm,
    show_bones,
    sections=(),
):
    objects = resolve(model_ids)
    rig = pose_rig(objects)
    info = {}
    segments = skeleton(guides)
    if rig:
        objects = pose_members(rig)
        info = rig_state(rig)
        contacts = pose_contacts(rig) + contacts
        keep_clear = json.loads(rig["mtp_clear"]) + keep_clear
        if show_bones and not segments:
            segments = {
                k: (v["head_mm"], v["tip_mm"], v["parent"]) for k, v in info["controls"].items()
            }
    keys = list(dict.fromkeys([*prop_ids, *(c["prop_id"] for c in contacts)]))
    if set(keys).intersection(map(object_id, objects)):
        raise ValueError("Give the surrounding objects separately.")
    regions = {c["bone"] for c in contacts} if rig else set()
    models = {o: pose_surface(o, regions) for o in objects}
    props = {object_id(o): pose_surface(o) for o in (resolve(keys) if keys else [])}
    fit = pose_fit(models, props, contacts, keep_clear, tolerance_mm)
    surfaces = [(s, (76, 157, 203)) for s in models.values()] + [
        (s, (220, 165, 93)) for s in props.values()
    ]
    low = Vector(tuple(map(min, zip(*(s.low for s, _ in surfaces)))))
    high = Vector(tuple(map(max, zip(*(s.high for s, _ in surfaces)))))
    center = Vector(focus_mm) if focus_mm is not None else (low + high) / 2
    span = span_mm or max((high - low).length * 1.05, 0.001)
    images = [pose_picture(surfaces, center, span, name, segments) for name in views]
    extents = {
        key: {"low_mm": list(s.low), "high_mm": list(s.high), "closed": s.closed}
        for key, s in {**{object_id(o): m for o, m in models.items()}, **props}.items()
    }
    return dict(
        info,
        model_ids=list(map(object_id, objects)),
        bounds=extents,
        sections=[
            dict(section, model_id=object_id(obj), contours=pose_sections(surface, section))
            for section in sections
            for obj, surface in models.items()
        ],
        fit=fit,
        _pictures=images,
    )
