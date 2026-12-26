"""Read Studio object overrides and prepare one isolated whole-object trial."""

import json
import math
import xml.etree.ElementTree as ET
from collections import Counter
from zipfile import ZipFile

from .process import SETTINGS
from .validation.sections import identity

MODEL = "Metadata/model_settings.config"


def read_project(archive, *, editable):
    files = archive.namelist()
    if len(files) != len(set(files)) or (
        editable and any(n.lower().endswith((".gcode", ".bgcode")) for n in files)
    ):
        raise ValueError("Use a unique editable project without embedded G-code.")
    settings = json.loads(archive.read(SETTINGS))
    if settings["from"] != "project" or not settings["printer_settings_id"]:
        raise ValueError("Missing machine or project settings.")
    ranges = "Metadata/layer_config_ranges.xml"
    if ranges in files:
        options = ET.fromstring(archive.read(ranges)).iter("option")
        if any(node.get("opt_key") in {"wall_loops", "extruder"} for node in options):
            raise ValueError("Review local layer overrides before whole-part trials.")

    root = ET.fromstring(archive.read(MODEL))
    model = ET.fromstring(archive.read("3D/3dmodel.model"))
    instances = Counter(item.get("objectid") for item in model.findall("{*}build/{*}item"))
    objects = {}
    for obj in root.findall("object"):
        key = obj.attrib["id"]
        if key in objects or instances[key] != 1:
            raise ValueError("Use a separate object for each part and instance.")
        for part in obj.findall("part"):
            if part.get("subtype") != "normal_part" or any(
                m.get("key") in {"wall_loops", "extruder"} for m in part.iter("metadata")
            ):
                raise ValueError("Review modifiers or local part overrides first.")
        objects[key] = identity(obj), [identity(part) for part in obj.findall("part")]

    parts = {}
    for plate in root.findall("plate"):
        metadata = identity(plate)
        number = metadata["plater_id"]
        # Studio fills the verified G-code link on the sliced copy only.
        metadata.pop("gcode_file", None)
        for instance in plate.findall("model_instance"):
            link = identity(instance)
            obj, volumes = objects.pop(link["object_id"])
            name = obj["name"]
            if not name or name in parts:
                raise ValueError("Use unique names across plates to preserve the bend mapping.")
            parts[name] = (number, link["identify_id"], obj, volumes, metadata)
    if objects or len(parts) != len(instances):
        raise ValueError("Check object and plate assignments.")
    return settings, parts


def baseline(project, review):
    with ZipFile(project) as archive:
        settings, parts = read_project(archive, editable=True)
    if review.part not in parts:
        raise ValueError("No matching part in project.")
    plate, label, obj, _, _ = parts[review.part]
    if obj.get("wall_loops", settings["wall_loops"]) != "3":
        raise ValueError("Start with three effective walls on the selected part.")
    filaments = settings["filament_settings_id"]
    slot = obj.get("extruder", "1" if len(filaments) == 1 else "")
    if (
        not isinstance(filaments, list)
        or not slot.isdecimal()
        or not 1 <= int(slot) <= len(filaments)
        or filaments[int(slot) - 1] != review.material
        or settings["print_settings_id"] != review.process
    ):
        raise ValueError("Confirm the material and process for this span limit.")
    for key in ("wall_filament", "solid_infill_filament", "sparse_infill_filament"):
        if obj.get(key, settings.get(key, "0")) not in ("0", slot):
            raise ValueError("Review conflicting filament assignments for the bridge.")
    # T commands are zero-based. Without one, only a single slot is unambiguous.
    tools = {int(slot) - 1}
    if len(filaments) == 1:
        tools.add(None)
    return settings, plate, label, tools


def change_count(project, destination, name, count):
    with ZipFile(project) as source, ZipFile(destination, "x") as output:
        root = ET.fromstring(source.read(MODEL))
        (obj,) = [o for o in root.findall("object") if identity(o)["name"] == name]
        node = obj.find("metadata[@key='wall_loops']")
        if node is None:
            node = ET.Element("metadata", key="wall_loops")
            obj.insert(len(obj.findall("metadata")), node)
        node.set("value", str(count))
        for entry in source.infolist():
            payload = (
                ET.tostring(root, encoding="utf-8", xml_declaration=True)
                if entry.filename == MODEL
                else source.read(entry)
            )
            output.writestr(entry, payload)


def confirm_settings(candidate, sliced, result):
    with ZipFile(candidate) as project, ZipFile(sliced) as archive:
        settings, objects = read_project(project, editable=True)
        actual, reopened = read_project(archive, editable=False)
        ranges = "Metadata/layer_config_ranges.xml"
        if (
            ranges in project.namelist() or ranges in archive.namelist()
        ) and project.read(ranges) != archive.read(ranges):
            raise ValueError("Studio changed layer overrides.")
    if (
        settings != actual
        or objects != reopened
        or not math.isclose(float(settings["layer_height"]), result["layer_height"], abs_tol=1e-6)
        or str(result["wall_loops"]) != settings["wall_loops"]
    ):
        raise ValueError("Studio changed project settings, materials or object overrides.")
