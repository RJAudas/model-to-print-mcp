"""Recover independent layer contours from the positioned Studio project."""

import math
import xml.etree.ElementTree as ET
from collections import defaultdict

IDENTITY = "1 0 0 0 1 0 0 0 1 0 0 0"


def metadata(node):
    return {m.get("key"): m.get("value") for m in node.findall("metadata")}


def transform(node):
    matrix = list(map(float, node.get("transform", IDENTITY).split()))
    if len(matrix) != 12 or not all(map(math.isfinite, matrix)):
        raise ValueError("Invalid project transform.")
    return matrix


def apply(m, p):
    x, y, z = p
    return tuple(m[i] * x + m[i + 3] * y + m[i + 6] * z + m[i + 9] for i in range(3))


def meshes(archive, model, obj):
    direct = obj.find("{*}mesh")
    if direct is not None:
        yield direct, list(map(float, IDENTITY.split()))
        return
    for comp in obj.findall("{*}components/{*}component"):
        path = next((v for k, v in comp.attrib.items() if k.endswith("}path")), None)
        source = ET.fromstring(archive.read(path.lstrip("/"))) if path else model
        ref = comp.attrib["objectid"]
        if source.get("unit", "millimeter") != "millimeter" or not ref.isdecimal():
            raise ValueError("Expected a millimeter component.")
        mesh = source.find(f"{{*}}resources/{{*}}object[@id='{ref}']/{{*}}mesh")
        if mesh is None:
            raise ValueError("Expected direct Studio mesh components.")
        yield mesh, transform(comp)


def contours(triangles, height):
    """Intersect an oriented closed mesh with a horizontal plane, solid on left."""
    following = {}
    for tri in triangles:
        entry = exit_point = None
        for a, b in zip(tri, (tri[1], tri[2], tri[0])):
            low, high = (a, b) if a[2] < b[2] else (b, a)
            if not low[2] <= height < high[2]:
                continue
            t = (height - low[2]) / (high[2] - low[2])
            point = complex(*(round(low[k] + (high[k] - low[k]) * t, 5) for k in (0, 1)))
            if a[2] > b[2]:
                entry = point
            else:
                exit_point = point
        if entry == exit_point:
            continue
        if entry is None or exit_point is None or entry in following:
            raise ValueError("Ambiguous layer contour. Check touching or overlapping volumes.")
        following[entry] = exit_point
    while following:
        first = p = next(iter(following))
        loop = []
        while True:
            loop.append(p)
            if p not in following:
                raise ValueError("Open section in the positioned mesh.")
            p = following.pop(p)
            if p == first:
                break
        # A flat wall can be split across hundreds of triangles.
        corners = []
        for i, p in enumerate(loop):
            a, b = p - loop[i - 1], loop[(i + 1) % len(loop)] - p
            if abs((a.conjugate() * b).imag) > 0.00003 * (abs(a) + abs(b)):
                corners.append(p)
        if len(corners) < 3:
            raise ValueError("Degenerate section at a print layer.")
        yield corners


class Instance:
    def __init__(self, archive, model, obj, item, info):
        self.name = info["name"]
        self.pose = transform(item)
        pieces = []
        for mesh, m in meshes(archive, model, obj):
            vertices = [
                apply(m, tuple(float(v.attrib[k]) for k in "xyz"))
                for v in mesh.findall("{*}vertices/{*}vertex")
            ]
            faces = [
                tuple(int(t.attrib[k]) for k in ("v1", "v2", "v3"))
                for t in mesh.findall("{*}triangles/{*}triangle")
            ]
            if any(i < 0 or i >= len(vertices) for f in faces for i in f):
                raise ValueError("Invalid mesh index.")
            pieces.append((vertices, faces))
        if not pieces or not all(v and f for v, f in pieces):
            raise ValueError("Empty mesh in project.")
        self.origin = [min(v[i] for vs, _ in pieces for v in vs) for i in range(3)]
        positioned = [([apply(self.pose, v) for v in vs], fs) for vs, fs in pieces]
        box = info["bbox"]
        self.height = box["height"]
        self.offset = []
        for i, (key, extent) in enumerate(zip("xyz", ("width", "depth", "height"))):
            values = [v[i] for vs, _ in positioned for v in vs]
            if abs(max(values) - min(values) - box[extent]) > 0.005:
                raise ValueError(f"Cannot match {self.name} to slice dimensions.")
            self.offset.append(box[key] - min(values))
        if abs(box["z"]) > 0.005:
            raise ValueError("Expected a part on the bed.")
        self.pending = []
        self.active = {}
        for vs, fs in positioned:
            points = [tuple(v[i] + self.offset[i] for i in range(3)) for v in vs]
            for f in fs:
                tri = tuple(points[idx] for idx in f)
                lo, hi = min(p[2] for p in tri), max(p[2] for p in tri)
                if hi > lo:
                    self.pending.append((lo, hi, tri))
        self.pending.sort(key=lambda row: row[0], reverse=True)

    def xy(self, point):
        """From part-local print XY, measured from its bounding minimum, to plate XY."""
        if any(abs(self.pose[k]) > 1e-6 for k in (2, 5, 6, 7)) or abs(self.pose[8] - 1) > 1e-6:
            raise ValueError("Bake the chosen bed face into the mesh before specifying bends.")
        p = apply(self.pose, (point[0] + self.origin[0], point[1] + self.origin[1], self.origin[2]))
        return complex(p[0] + self.offset[0], p[1] + self.offset[1])

    def section(self, z):
        while self.pending and self.pending[-1][0] <= z:
            _, hi, tri = self.pending.pop()
            self.active[len(self.pending)] = (hi, tri)
        self.active = {i: row for i, row in self.active.items() if row[0] > z}
        return contours((tri for hi, tri in self.active.values()), z)


def plate_numbers(archive):
    config = ET.fromstring(archive.read("Metadata/model_settings.config"))
    return sorted(metadata(p)["plater_id"] for p in config.findall("plate"))


def instances(archive, plate):
    config = ET.fromstring(archive.read("Metadata/model_settings.config"))
    model = ET.fromstring(archive.read("3D/3dmodel.model"))
    if model.get("unit", "millimeter") != "millimeter":
        raise ValueError("Expected a millimeter project.")
    objects = {o.attrib["id"]: o for o in model.findall("{*}resources/{*}object")}
    names = {o.attrib["id"]: metadata(o)["name"] for o in config.findall("object")}
    items = defaultdict(list)
    for item in model.findall("{*}build/{*}item"):
        items[item.attrib["objectid"]].append(item)
    number = str(plate["id"])
    selected = [p for p in config.findall("plate") if metadata(p)["plater_id"] == number]
    if len(selected) != 1:
        raise ValueError(f"Cannot identify project plate {number}.")
    by_name = {o["name"]: o for o in plate["objects"]}
    if len(by_name) != len(plate["objects"]):
        raise ValueError("Use unique object names per plate for bend verification.")
    found = {}
    for node in selected[0].findall("model_instance"):
        data = metadata(node)
        key, label = data["object_id"], data["identify_id"]
        name = names[key]
        index = int(data["instance_id"])
        if label in found or name not in by_name or not 0 <= index < len(items[key]):
            raise ValueError(f"Ambiguous object label on plate {number}.")
        found[label] = Instance(archive, model, objects[key], items[key][index], by_name.pop(name))
    if by_name or not found:
        raise ValueError("Missing model instances in wall check.")
    return found
