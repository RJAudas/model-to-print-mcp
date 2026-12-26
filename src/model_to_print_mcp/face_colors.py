"""Carry checked Blender face assignments through a single painted Studio part."""

import json
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Annotated
from zipfile import ZIP_DEFLATED, ZipFile

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from .process import SETTINGS
from .validation.bed import facets
from .validation.sections import apply, meshes
from .validation.slice import SliceError


class FaceColor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    material_slot: int = Field(strict=True, ge=0)
    color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")


FaceColors = Annotated[list[FaceColor], Field(min_length=2, max_length=16)]


def validate_colors(request, parts):
    colors = TypeAdapter(FaceColors).validate_python(request)
    if len(parts) != 1:
        raise ValueError("Check one part for face colors.")
    (part,) = parts.values()
    used = part.get("material_slots", [])
    if (
        not part.get("material_fingerprint")
        or not all(slot["name"] for slot in used)
        or sorted(c.material_slot for c in colors) != [s["material_slot"] for s in used]
        or len({c.color.upper() for c in colors}) != len(colors)
    ):
        raise ValueError("Map every used material slot exactly once to a distinct filament color.")
    return colors


def paint_code(slot):
    # Studio whole-triangle paint has zero split bits. State 3 is the escape
    # for a second nibble, serialized before the first in the XML attribute.
    return f"{slot << 2:X}" if slot < 3 else f"{slot - 3:X}C"


@dataclass
class PaintedPart:
    colors: list[FaceColor]
    vertices: list[tuple[float, float, float]]
    triangles: list[tuple[tuple[int, int, int], str]]

    @classmethod
    def from_stl(cls, path, colors, assigned):
        # bed.place only transforms coordinates. It never reorders facets.
        paint = {c.material_slot: paint_code(i) for i, c in enumerate(colors, 1)}
        if (
            not isinstance(assigned, list)
            or not all(type(i) is int for i in assigned)
            or set(assigned) != paint.keys()
        ):
            raise ValueError("Missing or unknown staged face materials.")
        vertices = {}
        triangles = []
        for face, slot in zip(facets(path.read_bytes()), assigned, strict=True):
            indices = tuple(vertices.setdefault(p, len(vertices)) for p in face)
            triangles.append((indices, paint[slot]))
        return cls(colors, list(vertices), triangles)

    @property
    def palette(self):
        return [c.color.upper() for c in self.colors]

    def draft_args(self, draft, filename):
        """Import painted geometry so Studio itself produces the color project and previews."""
        model = ET.Element(
            "model",
            unit="millimeter",
            xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02",
        )
        obj = ET.SubElement(
            ET.SubElement(model, "resources"), "object", id="1", type="model", name=filename
        )
        mesh = ET.SubElement(obj, "mesh")
        points = ET.SubElement(mesh, "vertices")
        for x, y, z in self.vertices:
            ET.SubElement(points, "vertex", x=str(x), y=str(y), z=str(z))
        faces = ET.SubElement(mesh, "triangles")
        for (a, b, c), paint in self.triangles:
            ET.SubElement(faces, "triangle", v1=str(a), v2=str(b), v3=str(c), paint_color=paint)
        ET.SubElement(ET.SubElement(model, "build"), "item", objectid="1")
        path = draft / "painted.3mf"
        with ZipFile(path, "x", compression=ZIP_DEFLATED) as out:
            out.writestr(
                "[Content_Types].xml",
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
                "</Types>",
            )
            out.writestr(
                "_rels/.rels",
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
                'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>',
            )
            out.writestr(
                "3D/3dmodel.model", ET.tostring(model, encoding="utf-8", xml_declaration=True)
            )
        return [
            "--load-filaments",
            ";".join([str(draft.parent / "filament.json")] * len(self.colors)),
            "--filament-colour",
            ";".join(self.palette),
            "--arrange",
            "1",
        ], path

    def check(self, archive, filament, plates=None):
        settings = json.loads(archive.read(SETTINGS))
        count = len(self.colors)
        if (
            settings["filament_settings_id"] != [filament["name"]] * count
            or settings["filament_colour"] != self.palette
            or filament.get("filament_id")
            and settings["filament_ids"] != [filament["filament_id"]] * count
        ):
            raise SliceError("Studio changed the face color palette.")
        model = ET.fromstring(archive.read("3D/3dmodel.model"))
        (item,) = model.findall("{*}build/{*}item")
        (obj,) = model.findall("{*}resources/{*}object")
        if item.get("objectid") != obj.attrib["id"]:
            raise SliceError("Expected one painted part.")
        ((mesh, matrix),) = meshes(archive, model, obj)
        vertices = [
            apply(matrix, tuple(float(v.attrib[k]) for k in "xyz"))
            for v in mesh.findall("{*}vertices/{*}vertex")
        ]
        # Studio centers the component before arranging its build instance.
        # Compare in part space so an XY rotation on the plate is immaterial.
        shift = [min(v[k] for v in vertices) - min(v[k] for v in self.vertices) for k in range(3)]
        faces = mesh.findall("{*}triangles/{*}triangle")
        for face, (indices, paint) in zip(faces, self.triangles, strict=True):
            if face.get("paint_color") != paint:
                raise SliceError("Studio changed a face color.")
            for key, expected in zip(("v1", "v2", "v3"), indices):
                actual = int(face.attrib[key])
                point = tuple(a + b for a, b in zip(self.vertices[expected], shift))
                if not (
                    0 <= actual < len(vertices) and math.dist(point, vertices[actual]) <= 0.001
                ):
                    raise SliceError("Studio changed a painted triangle.")
        if plates is not None:
            (plate,) = plates
            used = plate["filaments"]
            info = json.loads(archive.read(f"Metadata/plate_{plate['id']}.json"))
            palette = zip(info["filament_ids"], info["filament_colors"], strict=True)
            if (
                sorted(palette) != list(enumerate(self.palette))
                or sorted(f["id"] for f in used) != list(range(1, count + 1))
                or not all(
                    type(f["main_used_g"]) in (int, float) and 0 < f["main_used_g"] < math.inf
                    for f in used
                )
            ):
                raise SliceError("Studio did not slice the part with every requested face color.")
