"""Read and extend a Studio single-plate project with one rectangular clamp collar."""

import json
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from uuid import uuid4
from xml.dom import minidom
from zipfile import ZipFile

from .process import SETTINGS
from .validation.sections import (
    IDENTITY,
    POSITION_TOLERANCE,
    apply,
    identity,
    instances,
    meshes,
    transform,
)

MODEL = "3D/3dmodel.model"
CONFIG = "Metadata/model_settings.config"
PATH = "{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}path"
TITLE = "Clamp collar"
AXES = list(map(float, IDENTITY.split()))[:9]
PART_METADATA = {
    "name",
    "matrix",
    "source_file",
    "source_object_id",
    "source_volume_id",
    "source_offset_x",
    "source_offset_y",
    "source_offset_z",
}


@dataclass(frozen=True)
class Band:
    name: str
    low: float
    high: float

    def box(self, part):
        """Return center in object coordinates and half extents. Overhang XY by 1 mm."""
        if not 0 < self.low < self.high < part.height:
            raise ValueError("Select an interior band with three-wall material on both sides.")
        lo, hi = corners(part)
        center = [(lo[i] + hi[i]) / 2 for i in range(2)] + [(self.low + self.high) / 2]
        half = [(hi[i] - lo[i]) / 2 + 1 for i in range(2)] + [(self.high - self.low) / 2]
        return [x - t for x, t in zip(center, part.pose[9:])], half


def corners(part):
    ((points, faces),) = part.positioned
    lo, hi = [tuple(map(f, zip(*points))) for f in (min, max)]
    edges = {(a, b) for f in faces for a, b in zip(f, (*f[1:], f[0]))}
    if (
        part.pose[:9] != AXES
        or len(set(points)) != 8
        or len(points) != 8
        or len(faces) != 12
        or len(edges) != 36
        or any(a == b or (b, a) not in edges for a, b in edges)
        or any(x not in (a, b) for p in points for x, a, b in zip(p, lo, hi))
        or any(
            not any(len(set(axis)) == 1 for axis in zip(*(points[i] for i in face)))
            for face in faces
        )
    ):
        raise ValueError("Expected translated, axis-aligned rectangular solids.")
    return lo, hi


def translation_only(value):
    # Studio rewrites the source matrix translation on save. The component
    # and build transforms below determine the actual position.
    m = [float(x) for x in value.split()]
    return (
        len(m) == 16
        and all(map(math.isfinite, m))
        and all(x == int(i % 5 == 0) for i, x in enumerate(m) if i not in (3, 7, 11))
    )


def settings(archive, *, editable):
    files = archive.namelist()
    gcode = [n for n in files if n.lower().endswith((".gcode", ".bgcode"))]
    if (
        len(files) != len(set(files))
        or gcode != ([] if editable else ["Metadata/plate_1.gcode"])
        or "Metadata/layer_config_ranges.xml" in files
    ):
        raise ValueError("Unexpected slice contents, duplicates or layer overrides.")
    data = json.loads(archive.read(SETTINGS))
    groups = data["different_settings_to_system"]
    if (
        data.get("from") != "project"
        or data.get("wall_generator") != "arachne"
        or data.get("wall_loops") != "3"
        or data.get("nozzle_diameter") != ["0.4"]
        or not isinstance(data["filament_settings_id"], list)
        or len(data["filament_settings_id"]) != 1
        or not isinstance(groups, list)
        or len(groups) != 3
        or not all(isinstance(g, str) for g in groups)
        or not {"wall_generator", "wall_loops"} <= set(groups[0].split(";"))
    ):
        raise ValueError("Use an editable single-filament 0.4 mm Arachne project with three walls.")
    (plate,) = ET.fromstring(archive.read(CONFIG)).findall("plate")
    metadata = identity(plate)
    if metadata.pop("gcode_file", "") != ("" if editable else "Metadata/plate_1.gcode"):
        raise ValueError("Unexpected plate G-code link.")
    if metadata.keys() - {
        "plater_id",
        "plater_name",
        "locked",
        "filament_map_mode",
        "filament_maps",
        "filament_volume_maps",
        "thumbnail_file",
        "thumbnail_no_light_file",
        "top_file",
        "pick_file",
    }:
        raise ValueError("Unsupported plate override.")
    return data, metadata


class Printable:
    """Give the existing section reader only solids, after identifying the exact modifier."""

    def __init__(self, archive, band, count):
        self.archive = archive
        self.model = ET.fromstring(archive.read(MODEL))
        self.config = ET.fromstring(archive.read(CONFIG))
        self.parts = {}
        self.modifier = None
        objects = self.model.findall("{*}resources/{*}object")
        items = self.model.findall("{*}build/{*}item")
        if (
            len(objects) != len(items)
            or len(objects) != len(self.config.findall("object"))
            or len(self.config.findall("plate")) != 1
            or {o.get("id") for o in objects} != {i.get("objectid") for i in items}
        ):
            raise ValueError("Expected one build item per object.")
        for obj in objects:
            key = obj.attrib["id"]
            if not key.isdecimal() or obj.find("{*}mesh") is not None:
                raise ValueError("Expected Studio component objects.")
            (info,) = self.config.findall(f"object[@id='{key}']")
            meta = identity(info)
            name = meta["name"]
            (group,) = obj.findall("{*}components")
            components = group.findall("{*}component")
            parts = info.findall("part")
            local = bool(count and name == band.name)
            if (
                not name
                or name in self.parts
                or set(meta) - {"name", "extruder", None}
                or meta.get("extruder", "1") != "1"
                or len(parts) != 1 + local
                or [p.get("id") for p in parts] != [c.get("objectid") for c in components]
                or parts[0].get("subtype") != "normal_part"
                or identity(parts[0]).keys() - PART_METADATA
                or transform(components[0])[:9] != AXES
            ):
                raise ValueError("Ambiguous Studio object, component or local override.")
            self.parts[name] = (key, components[0])
            if local:
                modifier = identity(parts[1])
                if (
                    parts[1].get("subtype") != "modifier_part"
                    or modifier
                    != {"name": TITLE, "matrix": modifier.get("matrix"), "wall_loops": str(count)}
                    or not translation_only(modifier["matrix"])
                    or components[1].get(PATH) != components[0].get(PATH)
                    or parts[0].get("id") == parts[1].get("id")
                ):
                    raise ValueError("Missing, printable or altered wall modifier.")
                _, self.modifier = meshes(archive, self.model, obj)
                group.remove(components[1])
        if band.name not in self.parts:
            raise ValueError("Select a unique object by its exact Studio name.")

    def read(self, path):
        return ET.tostring(self.model) if path == MODEL else self.archive.read(path)

    def inspect(self, plate, band):
        solids = instances(self, plate)
        if len(solids) != len(self.parts):
            raise ValueError("Missing or repeated printable instance.")
        for part in solids.values():
            corners(part)
            if part.name == band.name and self.modifier:
                mesh, matrix = self.modifier
                center, half = band.box(part)
                points = [
                    apply(matrix, tuple(float(v.attrib[k]) for k in "xyz"))
                    for v in mesh.findall("{*}vertices/{*}vertex")
                ]
                faces = [
                    tuple(int(t.attrib[k]) for k in ("v1", "v2", "v3"))
                    for t in mesh.findall("{*}triangles/{*}triangle")
                ]
                # The modifier uses the solid's triangulation and vertex order.
                ((original, triangles),) = part.positioned
                lo, _ = corners(part)
                expected = [
                    [c + (-d if x == a else d) for x, a, c, d in zip(p, lo, center, half)]
                    for p in original
                ]
                if (
                    faces != triangles
                    or len(points) != 8
                    or not all(
                        math.dist(a, b) <= POSITION_TOLERANCE for a, b in zip(points, expected)
                    )
                ):
                    raise ValueError("Studio moved or changed the modifier box.")
        return solids


def rewrite(archive, target, changes):
    with ZipFile(target, "x") as out:
        for name in archive.namelist():
            out.writestr(name, changes[name] if name in changes else archive.read(name))


def add_modifier(source, destination, plate, band):
    with ZipFile(source) as archive:
        view = Printable(archive, band, 0)
        part = next(p for p in view.inspect(plate, band).values() if p.name == band.name)
        center, half = band.box(part)
        key, component = view.parts[band.name]
        path = component.attrib[PATH].lstrip("/")
        ids = [int(n.attrib["id"]) for n in view.config.iter() if n.tag in ("object", "part")]
        ref = str(max(ids) + 1)

        # Preserve Studio's production namespace prefixes without registering global XML hooks.
        main = minidom.parseString(archive.read(MODEL))
        model = minidom.parseString(archive.read(path))
        (obj,) = [o for o in main.getElementsByTagName("object") if o.getAttribute("id") == key]
        (link,) = obj.getElementsByTagName("component")
        added = link.cloneNode(True)
        added.setAttribute("objectid", ref)
        added.setAttribute("p:UUID", str(uuid4()))
        added.setAttribute("transform", "1 0 0 0 1 0 0 0 1 " + " ".join(map(str, center)))
        link.parentNode.appendChild(added)

        (body,) = model.getElementsByTagName("object")
        volume = body.cloneNode(True)
        volume.setAttribute("id", ref)
        volume.setAttribute("p:UUID", str(uuid4()))
        points, _ = part.positioned[0]
        lo, _ = corners(part)
        for v, p in zip(volume.getElementsByTagName("vertex"), points, strict=True):
            for k, x, a, d in zip("xyz", p, lo, half):
                v.setAttribute(k, str(-d if x == a else d))
        body.parentNode.appendChild(volume)

        info = view.config.find(f"object[@id='{key}']")
        node = ET.SubElement(info, "part", id=ref, subtype="modifier_part", uuid=str(uuid4()))
        x, y, z = center
        matrix = f"1 0 0 {x} 0 1 0 {y} 0 0 1 {z} 0 0 0 1"
        for k, value in (("name", TITLE), ("matrix", matrix), ("wall_loops", "6")):
            ET.SubElement(node, "metadata", key=k, value=value)
        ET.SubElement(node, "mesh_stat", face_count="12")
        rewrite(
            archive,
            destination,
            {
                MODEL: main.toxml(encoding="utf-8"),
                path: model.toxml(encoding="utf-8"),
                CONFIG: ET.tostring(view.config, encoding="utf-8", xml_declaration=True),
            },
        )


def edit_again(reopened, target):
    """Change only the local count on a private copy of Studio's round trip."""
    with ZipFile(reopened) as archive:
        config = ET.fromstring(archive.read(CONFIG))
        (override,) = config.findall(
            "object/part[@subtype='modifier_part']/metadata[@key='wall_loops']"
        )
        override.set("value", "4")
        rewrite(
            archive, target, {CONFIG: ET.tostring(config, encoding="utf-8", xml_declaration=True)}
        )
