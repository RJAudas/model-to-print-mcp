"""Compare requested wall settings to a verified Studio slice, without reslicing."""

import json
import math
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass
from typing import Annotated, Literal
from zipfile import ZipFile

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from ..process import SETTINGS
from .placement import gcode_path
from .sections import identity
from .toolpaths import NUMBER, WALLS

MODEL_SETTINGS = "Metadata/model_settings.config"


class MotionSetting(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    plate: int = Field(gt=0)
    part: str = Field(min_length=1)
    setting: Literal[
        "outer_wall_speed", "outer_wall_acceleration", "inner_wall_speed", "inner_wall_acceleration"
    ]
    requested: float = Field(gt=0, allow_inf_nan=False)


MotionSettings = Annotated[list[MotionSetting], Field(min_length=1, max_length=128)]


def positive(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def saved_value(value, project):
    """Studio can store one value per extruder variant, even on a single-nozzle machine."""
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list):
        return positive(value)
    values = list(map(positive, value))
    if len(set(values)) == 1:
        return values[0]
    variants = project.get("print_extruder_variant")
    drive = project.get("extruder_type")
    nozzle = project.get("nozzle_volume_type")
    if (
        isinstance(variants, list)
        and len(variants) == len(values)
        and isinstance(drive, list)
        and len(drive) == 1
        and isinstance(nozzle, list)
        and len(nozzle) == 1
    ):
        active = f"{drive[0]} {nozzle[0]}"
        if variants.count(active) == 1:
            return values[variants.index(active)]
    return None


def project_values(pairs):
    """A repeated project key has no unique saved value."""
    values = {}
    for key, value in pairs:
        values[key] = None if key in values else value
    return values


def project_objects(archive):
    """Use the same plate-local labels already matched to the slice by verify_walls."""
    config = ET.fromstring(archive.read(MODEL_SETTINGS))
    objects = {obj.attrib["id"]: obj for obj in config.findall("object")}
    result = {}
    for plate in config.findall("plate"):
        number = int(identity(plate)["plater_id"])
        for instance in plate.findall("model_instance"):
            data = identity(instance)
            obj = identity(objects[data["object_id"]])
            result[number, obj["name"]] = data["identify_id"], obj
    return result


def wall_commands(lines):
    """Sample modal commands only on labeled wall deposits accepted by the wall reader."""
    layer = 0
    label = feature = feed = acceleration = None
    point = (None, None)
    wiping = False
    for line_number, raw in enumerate(lines, 1):
        line = raw.strip()
        if line == "; CHANGE_LAYER":
            layer += 1
            label = feature = None
            wiping = False
        elif line.startswith(("; OBJECT_ID:", "; start printing object,")):
            label = line.rsplit(":", 1)[-1].strip()
            feature = None
        elif line.startswith("; stop printing object"):
            label = feature = None
        elif line.startswith("; FEATURE:"):
            feature = line[11:]
        elif line.startswith(("; WIPE_START", "; WIPE_END")):
            wiping = line.startswith("; WIPE_START")
        elif line.startswith(("G", "M204")):
            code = line.partition(";")[0]
            cmd, *args = code.split()
            if cmd == "M204":
                # S sets both accelerations. P sets print only. T and R are not print.
                values = [arg[1:] for arg in args if arg[0] in "SP"]
                if args and all(arg[0] in "TR" for arg in args):
                    continue
                acceleration = positive(values[0]) if len(values) == 1 else None
            elif cmd in ("G0", "G1", "G2", "G3", "G92"):
                if cmd != "G92" and "F" in code:
                    rates = [arg[1:] for arg in args if arg.startswith("F")]
                    feed = positive(rates[0]) if len(rates) == 1 else None
                coords = {k: float(v) for k, v in NUMBER.findall(code)}
                start = point
                point = coords.get("X", point[0]), coords.get("Y", point[1])
                if (
                    layer > 1
                    and label
                    and feature in WALLS
                    and not wiping
                    and cmd in ("G1", "G2", "G3")
                    and coords.get("E", 0) > 0
                    and (start != point or cmd != "G1" and ("I" in coords or "J" in coords))
                ):
                    yield label, feature, layer, line_number, feed, acceleration


@dataclass
class Observation:
    request: MotionSetting
    moves: int = 0
    unknown: int = 0
    minimum: float | None = None
    maximum: float | None = None
    difference: dict | None = None

    def record(self, value, layer, line):
        self.moves += 1
        if value is None:
            self.unknown += 1
            return
        self.minimum = value if self.minimum is None else min(self.minimum, value)
        self.maximum = value if self.maximum is None else max(self.maximum, value)
        if self.difference is None and not math.isclose(
            value, self.request.requested, rel_tol=1e-12
        ):
            self.difference = {"value": value, "layer": layer, "line": line}

    def report(self, obj, project):
        key = self.request.setting
        default = saved_value(project.get(key), project)
        saved = saved_value(obj[key], project) if key in obj else default
        saved_status = "unknown"
        if saved is not None:
            saved_status = "match" if saved == self.request.requested else "different"
        commands = "unknown" if not self.moves or self.unknown else "match"
        return {
            **self.request.model_dump(),
            "unit": "mm/s" if key.endswith("_speed") else "mm/s²",
            "saved": saved,
            "saved_source": "object" if key in obj else "project",
            "global": default,
            "saved_status": saved_status,
            "command_status": "different" if self.difference else commands,
            "commanded_min": self.minimum,
            "commanded_max": self.maximum,
            "moves": self.moves,
            "unknown_moves": self.unknown,
            "first_difference": self.difference,
            "matches_global_instead_of_override": (
                saved is not None
                and default is not None
                and saved != default
                and not self.unknown
                and self.moves > 0
                and self.minimum == self.maximum
                and math.isclose(self.minimum, default, rel_tol=1e-12)
            ),
        }


def compare_motion(source, folder, reports, requests):
    """Run after whole-slice verification. Read each requested plate only once."""
    rows = TypeAdapter(MotionSettings).validate_python(requests)
    verified = {(int(r["plate"]), r["part"]) for r in reports}
    with ZipFile(source) as archive:
        files = archive.namelist()
        if files.count(SETTINGS) != 1 or files.count(MODEL_SETTINGS) != 1:
            raise ValueError("Motion comparison needs unique project and model settings files.")
        project = json.loads(archive.read(SETTINGS), object_pairs_hook=project_values)
        objects = project_objects(archive)
    observations = []
    plates = defaultdict(dict)
    for row in rows:
        key = row.plate, row.part
        if key not in verified:
            raise ValueError(f"Plate {row.plate}, {row.part}. Unknown motion target.")
        label, obj = objects[key]
        target = plates[row.plate]
        if (label, row.setting) in target:
            raise ValueError(f"Duplicate motion setting on plate {row.plate}, {row.part}.")
        observation = Observation(row)
        target[label, row.setting] = observation
        observations.append((observation, obj))
    for number, target in plates.items():
        with gcode_path(folder, {"id": number}).open(encoding="utf8") as lines:
            for label, feature, layer, line, feed, acceleration in wall_commands(lines):
                wall = feature.lower().replace(" ", "_")
                if speed := target.get((label, wall + "_speed")):
                    speed.record(feed / 60 if feed is not None else None, layer, line)
                if accel := target.get((label, wall + "_acceleration")):
                    accel.record(acceleration, layer, line)
    return [obs.report(obj, project) for obs, obj in observations]
