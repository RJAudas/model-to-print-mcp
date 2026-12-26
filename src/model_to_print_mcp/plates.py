"""Build a two-color Studio assembly from this batch's verified print copies."""

import json
import shutil
import xml.etree.ElementTree as ET
from io import BytesIO
from typing import Annotated

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from .process import SETTINGS
from .validation.sections import identity
from .validation.slice import SliceError


class PlatePart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    part_id: str = Field(pattern=r"^[0-9]{1,20}$")
    wall_loops: int | None = Field(default=None, strict=True, ge=2, le=100)

    @property
    def filename(self):
        return f"part-{self.part_id}.stl"

    @property
    def alias(self):
        # Studio appends an instance number when importing an assembly.
        return f"part-{self.part_id}_1"


class ColorPlate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=64, pattern=r"^[^\x00-\x1f\x7f]+$")
    color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    parts: list[PlatePart] = Field(min_length=1, max_length=32)


ColorPlates = Annotated[list[ColorPlate], Field(min_length=2, max_length=2)]


def validate_layout(request, ids):
    plates = TypeAdapter(ColorPlates).validate_python(request)
    if (
        any(p.name != p.name.strip() for p in plates)
        or len({p.name.casefold() for p in plates}) != 2
        or len({p.color.upper() for p in plates}) != 2
    ):
        raise ValueError("Use distinct plate names without outer spaces and two distinct colors.")
    if sorted(part.part_id for p in plates for part in p.parts) != sorted(set(ids)):
        raise ValueError("Assign every exported part ID to exactly one color plate.")
    return plates


def assembly_args(plates, batch, draft, minimum):
    assembly = []
    for slot, plate in enumerate(plates, 1):
        objects = []
        for part in plate.parts:
            # Studio uses each path stem as the object name. Never embed local paths.
            shutil.copyfile(batch / part.filename, draft / part.filename)
            obj = {"path": part.filename, "count": 1, "filaments": [slot]}
            if part.wall_loops is not None:
                if part.wall_loops < int(minimum):
                    raise SliceError("Part wall loops cannot reduce the configured wall count.")
                obj["print_params"] = {"wall_loops": str(part.wall_loops)}
            objects.append(obj)
        assembly.append({"plate_name": plate.name, "need_arrange": True, "objects": objects})
    path = draft / "assembly.json"
    path.write_text(json.dumps({"plates": assembly}), encoding="utf8")
    filament = draft.parent / "filament.json"
    return [
        "--load-filaments",
        f"{filament};{filament}",
        "--filament-colour",
        ";".join(p.color.upper() for p in plates),
        "--load-assemble-list",
        path,
    ]


def restore_names(root, plates):
    """Resolve the draft aliases in the editable model only. Slice reports stay raw."""
    names = {part.alias: part.filename for plate in plates for part in plate.parts}
    for node in root.findall("object"):
        filename = names.pop(identity(node)["name"])
        for item in node.findall(".//metadata[@key='name']"):
            item.set("value", filename)
    if names:
        raise SliceError("Missing color plate object.")


def check_thumbnails(archive, metadata, number, color):
    files = {
        "thumbnail_file": f"Metadata/plate_{number}.png",
        "thumbnail_no_light_file": f"Metadata/plate_no_light_{number}.png",
        "top_file": f"Metadata/top_{number}.png",
        "pick_file": f"Metadata/pick_{number}.png",
    }
    if any(metadata.get(key) != value for key, value in files.items()):
        raise SliceError(f"Incorrect thumbnail links on plate {number}.")
    previews = {}
    for name in [*files.values(), f"Metadata/plate_{number}_small.png"]:
        previews[name] = archive.read(name)
        with Image.open(BytesIO(previews[name]), formats=["PNG"]) as image:
            if not image.getbbox():
                raise SliceError(f"Empty thumbnail on plate {number}.")
            if name == files["thumbnail_no_light_file"]:
                # Studio's unlit preview encodes slot 1 as alpha 255, slot 2 as
                # 254. It can lift very dark colors to 20% gray for visibility.
                rgb = tuple(bytes.fromhex(color[1:]))
                allowed = {(*rgb, 256 - number)}
                if max(rgb) <= 51:
                    allowed.add((51, 51, 51, 256 - number))
                pixels = image.convert("RGBA").getcolors(image.width * image.height)
                if any(pixel[3] and pixel not in allowed for _, pixel in pixels):
                    raise SliceError(f"Thumbnail does not match the color on plate {number}.")
    return previews


def check_layout(archive, plates, filament, *, draft=False, sliced=False, thumbnails=None):
    """Check color identity separately from the wall checker's placement and geometry checks."""
    settings = json.loads(archive.read(SETTINGS))
    if (
        settings["filament_settings_id"] != [filament["name"]] * 2
        or settings["filament_colour"] != [p.color.upper() for p in plates]
        or (
            filament.get("filament_id")
            and settings["filament_ids"] != [filament["filament_id"]] * 2
        )
    ):
        raise SliceError("Studio changed the two filament slots.")
    root = ET.fromstring(archive.read("Metadata/model_settings.config"))
    objects = {obj.attrib["id"]: obj for obj in root.findall("object")}
    previews = {}
    for number, (plate, node) in enumerate(zip(plates, root.findall("plate"), strict=True), 1):
        info = identity(node)
        if (
            info["plater_id"] != str(number)
            or info["plater_name"] != plate.name
            or info["filament_maps"] != "1 1"
            or info["filament_volume_maps"] != "0 0"
        ):
            raise SliceError(f"Studio changed plate {number} or its material map.")
        previews.update(check_thumbnails(archive, info, number, plate.color))
        expected = {p.alias if draft else p.filename: p for p in plate.parts}
        for instance in node.findall("model_instance"):
            obj = objects.pop(identity(instance)["object_id"])
            values = identity(obj)
            part = expected.pop(values["name"])
            (volume,) = obj.findall("part")
            local = identity(volume)
            if (
                values["extruder"] != str(number)
                or local["source_file"] != part.filename
                or "extruder" in local
                or "wall_loops" in local
                or values.get("wall_loops") != (str(part.wall_loops) if part.wall_loops else None)
            ):
                raise SliceError(f"Studio changed a part assignment or override on plate {number}.")
        if expected:
            raise SliceError(f"Missing parts on plate {number}.")
        if sliced:
            data = json.loads(archive.read(f"Metadata/plate_{number}.json"))
            if (
                data["filament_ids"] != [number - 1]
                or data["first_extruder"] != number - 1
                or data["filament_colors"] != [plate.color.upper()]
            ):
                raise SliceError(f"Plate {number} sliced with an unexpected filament.")
    if objects:
        raise SliceError("Unexpected objects in color project.")
    if thumbnails is not None and previews != thumbnails:
        raise SliceError("Studio changed the plate thumbnails.")
    return previews
