"""Temporary breakaway posts in the live scene. Operate in the reviewed bed frame."""

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

if "run_request" not in globals():
    from .core import measure, new_object, object_id, preview, remove_object, snapshot, token
    from .parts import direction, extrusion, rectangle


class SupportFrame:
    def __init__(self, shape, part, plan):
        axis = plan["build_axis"]
        k = "XYZ".index(axis[-1])
        sign = -1 if axis.startswith("-") else 1
        self.z = direction(axis)
        self.y = direction("XYZ"[(k + 2) % 3])
        self.x = self.y.cross(self.z)
        self.origin = self.z * (sign * part["bounds_mm"][int(sign < 0)][k])
        self.layer = plan["layer_mm"]
        self.bridge = plan["bridge_mm"]
        self.lo, self.hi = plan["bounds"]
        vertices, _, tris = shape
        self.tree = BVHTree.FromPolygons(
            [self.local(p) for p in vertices], tris, all_triangles=True
        )
        self.posts = []
        self.bridged = 0

    def local(self, p):
        v = Vector(p) - self.origin
        return Vector((v.dot(self.x), v.dot(self.y), v.dot(self.z)))

    def world(self, p):
        return self.origin + self.x * p[0] + self.y * p[1] + self.z * p[2]

    def anchored(self, p):
        # At both ends of a short gap the lower walls must join the roof above.
        dz = Vector((0, 0, self.layer / 2))
        for axis in ("X", "Y"):
            span = 0
            for sign in (1, -1):
                ray = direction(axis) * sign
                _, _, _, gap = self.tree.ray_cast(p - dz, ray)
                _, _, _, reach = self.tree.ray_cast(p + dz, ray)
                if gap is None or reach is None or reach <= gap + 0.001:
                    break
                span += gap
            else:
                if span <= self.bridge:
                    return True
        return False

    def exits(self, x, y, bottom, shoulder, top, radius, tip):
        # Sweep the body and the narrower rib along the same removal route.
        # A full-width box up to the tip would intersect a sloping roof.
        def clear(i, sign, width, depth, start, end):
            low = [x - width, y - depth, start]
            high = [x + width, y + depth, end]
            if sign == 1:
                high[i] = self.hi[i] + 1
            else:
                low[i] = self.lo[i] - 1
            vertices, faces = extrusion(
                Vector(),
                direction("X"),
                direction("Y"),
                direction("Z"),
                rectangle(low[0], high[0], low[1], high[1]),
                low[2],
                high[2],
            )
            sweep = BVHTree.FromPolygons(vertices, faces)
            return not self.tree.overlap(sweep)

        half = radius + 0.1
        for i, sign in ((0, 1), (0, -1), (1, 1), (1, -1), (2, -1)):
            if clear(i, sign, half, half, bottom, shoulder) and clear(
                i, sign, tip, radius, shoulder, top
            ):
                yield i, sign

    def propose(self, p, radius):
        x, y, z = p
        if any(v - radius < self.lo[i] or v + radius > self.hi[i] for i, v in enumerate((x, y))):
            return None
        down = Vector((0, 0, -1))
        tip = min(0.24, radius / 2)
        # The extruded rib is narrow in X but spans the full depth in Y.
        contacts = []
        footprint = []
        floors = []
        samples = [(0, 0)] + [
            (dx, dy) for dx in (-radius, -tip, tip, radius) for dy in (-radius, radius)
        ]
        for dx, dy in samples:
            point = Vector((x + dx, y + dy, max(0, z - radius - self.layer)))
            roof, normal, _, _ = self.tree.ray_cast(point, -down)
            floor, foot, _, _ = self.tree.ray_cast(point, down)
            if (
                roof is None
                or normal.z >= 0
                or abs(roof.z - z) > radius + 0.001
                or (floor is not None and foot.z <= 0)
            ):
                return None
            if abs(dx) <= tip:
                contacts.append(roof.z)
            footprint.append(roof.z)
            floors.append(floor.z if floor is not None else 0)
        if max(floors) - min(floors) > self.layer:
            return None
        base = max(floors)
        # Keep the shells separate in the STL. The last sliced layer forms
        # a narrow breakaway edge under the target and above a raised floor.
        gap = 0.1 * self.layer
        bottom = base + gap if base > 0.001 else 0
        top = min(contacts) - gap
        shoulder = min(footprint) - gap - self.layer
        if shoulder <= bottom + self.layer:
            return None
        routes = list(self.exits(x, y, bottom, shoulder, top, radius, tip))
        if not routes:
            return None
        return {
            "center_mm": [x - self.lo[0], y - self.lo[1]],
            "half_width_mm": radius,
            "tip_half_width_mm": tip,
            "shoulder_mm": shoulder,
            "base_mm": bottom,
            "top_mm": top,
            "target_z_mm": min(contacts),
            "routes": routes,
        }

    def add(self, p, region, requested):
        def unresolved(reason):
            where = [round(v, 3) for v in self.world(p)]
            return {"at_mm": where, "region": region, "reason": reason}

        if requested:
            nearest, normal, _, _ = self.tree.find_nearest(p, max(self.layer, 0.1))
            if nearest is None or normal.z >= -0.001 or nearest.z <= self.layer:
                return unresolved("Choose a point on the requested underside in world mm.")
            p = nearest
        elif p.z <= self.layer:
            return
        elif self.anchored(p):
            self.bridged += 1
            return
        for post in self.posts:
            cx, cy = post["center_mm"]
            if (
                abs(p.z - post["target_z_mm"]) <= post["half_width_mm"] + 0.001
                and max(abs(p.x - self.lo[0] - cx), abs(p.y - self.lo[1] - cy)) < 2.2
            ):
                if (
                    requested
                    and max(abs(p.x - self.lo[0] - cx), abs(p.y - self.lo[1] - cy))
                    > post["half_width_mm"]
                ):
                    return unresolved("Requested posts overlap. Review the contact locations.")
                return
        for radius in (1.0, 0.7, 0.5):
            post = self.propose(p, radius)
            if post:
                post.update(region=region, requested=requested, target_mm=list(self.world(p)))
                self.posts.append(post)
                return
        return unresolved(
            "No removable post fits the base, underside and exit. "
            "Check the opening, change the orientation or revise this feature."
        )

    def ordered(self):
        remaining = self.posts.copy()
        while remaining:
            for post in remaining:
                for axis, sign in post["routes"]:
                    if any(
                        self.blocks(post, other, axis, sign)
                        for other in remaining
                        if other is not post
                    ):
                        continue
                    vector = (self.x, self.y, self.z)[axis] * sign
                    post["remove_toward"] = next(
                        ("-" if v < 0 else "") + "XYZ"[i] for i, v in enumerate(vector) if v
                    )
                    del post["routes"]
                    remaining.remove(post)
                    yield post
                    break
                else:
                    continue
                break
            else:
                raise ValueError("Posts block each other's removal. Printability unresolved.")

    @staticmethod
    def blocks(post, other, axis, sign):
        clearance = post["half_width_mm"] + other["half_width_mm"] + 0.1
        x, y = (b - a for a, b in zip(post["center_mm"], other["center_mm"]))
        if axis == 2:
            return max(abs(x), abs(y)) < clearance and other["base_mm"] < post["top_mm"]
        return (
            other["base_mm"] < post["top_mm"]
            and other["top_mm"] > post["base_mm"]
            and abs((y, x)[axis]) < clearance
            and sign * (x, y)[axis] > 0
        )

    def solid(self, post):
        x, y = (v + self.lo[i] for i, v in enumerate(post["center_mm"]))
        r = post["half_width_mm"]
        low, high = post["base_mm"], post["top_mm"]
        # The top rib can extend past a low shoulder under a sloped roof.
        tip = post["tip_half_width_mm"]
        shoulder = post["shoulder_mm"]
        edge = self.layer
        points = (
            [(-r, low), (r, low)]
            if not low
            else [
                (-r, low + edge),
                (-tip, low + edge),
                (-tip, low),
                (tip, low),
                (tip, low + edge),
                (r, low + edge),
            ]
        )
        points += [
            (r, shoulder),
            (tip, shoulder),
            (tip, high),
            (-tip, high),
            (-tip, shoulder),
            (-r, shoulder),
        ]
        return extrusion(self.world((x, y, 0)), self.x, self.z, -self.y, points, -r, r)


def model_supports(expected, plans, previous=None, capture=False):
    parts, shapes = snapshot(list(expected), expected)
    result = {}
    pending = []
    for key, spec in plans.items():
        frame = SupportFrame(shapes[key], parts[key], spec)
        issues = []
        for point in spec["requested"]:
            if issue := frame.add(frame.local(point), None, True):
                issues.append(issue)
        for region, point in spec["probes"]:
            if issue := frame.add(Vector(point), region, False):
                issues.append(issue)
            if len(frame.posts) > 256:
                raise ValueError(
                    "More than 256 posts needed. Printability unresolved. Review pose."
                )
        if issues:
            return {
                "unresolved": {
                    "part": key,
                    "name": parts[key]["name"],
                    "features": issues[:12],
                    "count": len(issues),
                    "action": "Pause before export.",
                }
            }
        posts = list(frame.ordered())
        result[key] = {
            "build_axis": spec["build_axis"],
            "layer_mm": frame.layer,
            "bridge_mm": frame.bridge,
            "regions": spec["regions"],
            "bridge_samples": frame.bridged,
            "posts": posts,
        }
        for post in posts:
            pending.append((key, post, frame.solid(post)))

    # Never modify permanent objects. Reuse an identical checked post on re-review.
    existing = {}
    graph = bpy.context.evaluated_depsgraph_get()
    for obj in bpy.context.view_layer.objects:
        tag = obj.get("print_support_key")
        if not tag or obj.get("print_support_for") not in expected:
            continue
        if (
            tag in existing
            or obj.type != "MESH"
            or obj.get("print_support_hash") != measure(obj, graph)[0]["fingerprint"]
        ):
            raise ValueError("Temporary support changed. Review the live support geometry.")
        existing[tag] = obj
    created = []
    checked = []
    try:
        for key, post, shape in pending:
            tag = token(key, shape)
            obj = existing.pop(tag, None)
            if obj is None:
                obj = new_object(
                    "Remove - " + parts[key]["name"], bpy.context.scene.collection, *shape
                )
                created.append(obj)
                obj["print_support_for"] = key
                obj["print_support_key"] = tag
            post["id"] = object_id(obj)
            checked.append((post, obj))
        if pending:
            bpy.context.view_layer.update()
            graph = bpy.context.evaluated_depsgraph_get()
            for post, obj in checked:
                report, shapes[post["id"]] = measure(obj, graph)
                if not report["passed"]:
                    raise ValueError("Invalid post. Review the live support geometry.")
                if obj in created:
                    obj["print_support_hash"] = report["fingerprint"]
                for field in ("name", "fingerprint", "bounds_mm", "dimensions_mm", "triangles"):
                    post[field] = report[field]
        # Only retire unchanged temporary objects from our own earlier review.
        for obj in existing.values():
            if (previous or {}).get(object_id(obj)) == obj["print_support_hash"]:
                remove_object(obj)
        response = {"plans": result}
        if capture and pending and (view := preview(shapes)):
            response["_view"] = {
                "parts": view,
                "temporary": [post["id"] for post, _ in checked],
                "names": {k: p["name"] for k, p in parts.items()},
            }
        return response
    except Exception:
        for obj in created:
            remove_object(obj)
        raise
