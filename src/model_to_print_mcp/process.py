"""Prepare a new Bambu Studio process JSON or editable 3MF without editing presets."""

import argparse
import json
import re
import xml.etree.ElementTree as ET
from enum import Enum
from pathlib import Path
from zipfile import ZipFile

PRINT_DEFAULTS = {
    "wall_generator": "arachne",
    "wall_loops": "2",
    "top_one_wall_type": "not apply",
    "only_one_wall_first_layer": "0",
    "enable_support": "1",
    "enable_prime_tower": "1",
}
BLENDER_DEFAULTS = {**PRINT_DEFAULTS, "enable_support": "0"}


class Coupon(Enum):
    """Horizontal clearance per side on the calibrated full-size slides."""

    GAP_025 = 0.25
    GAP_030 = 0.30


# Only for the supplied full-size coupons, 0.4 mm nozzle and 0.20 mm layers.
# The jaws open toward -Y so a rear seam lands on the solid back.
COUPON = {
    "seam_position": "back",
    "initial_layer_line_width": "0.4",
    "elefant_foot_compensation": "0.08",
}


def _settings(profile, coupon, *, blender=False):
    settings = (BLENDER_DEFAULTS if blender else PRINT_DEFAULTS).copy()
    settings["wall_loops"] = str(max(int(profile.get("wall_loops", 2)), 2))
    if coupon:
        if coupon is not True and not isinstance(coupon, Coupon):
            raise ValueError("Unknown reference coupon.")
        if float(profile["layer_height"]) != 0.2:
            raise ValueError("Use the 0.20 mm process for the reference coupon.")
        settings.update(COUPON)
        # The 0.30 mm cavity leaves 1.55 mm at each root. Compensating
        # 0.08 mm splits both inner runs there. Keep the legacy True/CLI
        # option on the original 0.25 mm calibration.
        if coupon is Coupon.GAP_030:
            settings["elefant_foot_compensation"] = "0.04"
    return settings


def prepare(profile, *, coupon=False, blender=False):
    if profile.get("type") != "process" or profile.get("inherits") or profile.get("include"):
        raise ValueError("Supply a resolved Bambu Studio process JSON.")
    result = {**profile, **_settings(profile, coupon, blender=blender)}
    result.pop("only_one_wall_top", None)
    return result


SETTINGS = "Metadata/project_settings.config"


def _project_settings(archive, coupon, rear_seam, object_walls, blender):
    config = json.loads(archive.read(SETTINGS))
    changes = _settings(config, coupon, blender=blender)
    if rear_seam:
        changes["seam_position"] = "back"
    filaments = config.get("filament_settings_id")
    if config.get("from") != "project" or not isinstance(filaments, list) or not filaments:
        raise ValueError("Expected a Bambu Studio project with filament settings.")
    # Studio's GUI merges with installed presets. Group zero lists the process
    # keys to keep. A successful CLI slice alone does not test this merge.
    groups = config.get("different_settings_to_system") or [""] * (len(filaments) + 2)
    if (
        not isinstance(groups, list)
        or len(groups) != len(filaments) + 2
        or not all(isinstance(g, str) for g in groups)
        or not re.fullmatch(r"[a-zA-Z0-9_;]*", groups[0])
    ):
        raise ValueError("Unexpected preset override groups. Inspect the project in Studio.")
    keys = set(groups[0].split(";")) - {""}
    keys.discard("only_one_wall_top")
    config.pop("only_one_wall_top", None)
    groups[0] = ";".join(sorted(keys | changes.keys()))
    config["different_settings_to_system"] = groups
    config.update(changes)
    for name, tag, attr in (
        ("Metadata/model_settings.config", "metadata", "key"),
        ("Metadata/layer_config_ranges.xml", "option", "opt_key"),
    ):
        if name.endswith(".xml") and name not in archive.namelist():
            continue
        root = ET.fromstring(archive.read(name))
        approved = set()
        if object_walls and tag == "metadata":
            # A color job can request extra loops on a specific object. Never
            # exempt volume, layer, or unrelated overrides from conflict checks.
            for obj in root.findall("object"):
                label = obj.find("metadata[@key='name']")
                count = object_walls.get(label.get("value")) if label is not None else None
                if count and count >= int(changes["wall_loops"]):
                    for node in obj.findall("metadata[@key='wall_loops']"):
                        if node.get("value") == str(count):
                            approved.add(node)
        for node in root.iter(tag):
            if node in approved:
                continue
            key = node.get(attr)
            if key in changes and node.get("value", node.text) != changes[key]:
                raise ValueError(f"Conflicting local override for {key}. Review it in Studio.")
    return config


def prepare_project(
    source, destination, *, coupon=False, rear_seam=False, object_walls=None, blender=False
):
    """Record explicit project overrides after the slicer's final 3MF export."""
    if destination.suffix.lower() != ".3mf":
        raise ValueError("Use a new .3mf destination.")
    with ZipFile(source) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names) or any(
            n.lower().endswith((".gcode", ".bgcode")) for n in names
        ):
            raise ValueError("Use an editable project without duplicates or embedded G-code.")
        if not ET.fromstring(archive.read("3D/3dmodel.model")).findall("{*}build/{*}item"):
            raise ValueError("Expected editable parts.")
        config = _project_settings(archive, coupon, rear_seam, object_walls, blender)
        payload = json.dumps(config, indent=2, ensure_ascii=False).encode()
        with ZipFile(destination, "x") as output:
            for entry in archive.infolist():
                output.writestr(
                    entry, payload if entry.filename == SETTINGS else archive.read(entry)
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--coupon", action="store_true", help="Apply demo-specific changes too.")
    args = parser.parse_args()
    if args.source.suffix.lower() == ".3mf":
        prepare_project(args.source, args.destination, coupon=args.coupon)
        return
    if args.destination.suffix.lower() == ".3mf":
        parser.error("Use a 3MF source for a 3MF destination.")
    profile = json.loads(args.source.read_text(encoding="utf-8-sig"))
    result = prepare(profile, coupon=args.coupon)
    with args.destination.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)


if __name__ == "__main__":
    main()
