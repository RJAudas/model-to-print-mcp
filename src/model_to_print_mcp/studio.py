"""Build and test an editable project from the verified local batch only."""

import json
import math
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

from .process import SETTINGS, _settings, prepare, prepare_project
from .settings import setting
from .validation.coupon import check
from .validation.placement import checking, gcode_path
from .validation.walls import InterruptedWall, verify_walls


def reference_pair(records, parts):
    """Reserve the calibrated first layer and fixed G-code probes for the demo."""
    if len(records) != 2:
        return False
    expected = {"rail": ([16, 6, 36], [6]), "carriage": ([14, 6.5, 10], [1.625, 1.625])}
    for item in records:
        part = parts[item["id"]]
        if not part["slide"] or part["role"] not in expected:
            return False
        dims, widths = expected.pop(part["role"])
        pose = item["orientation"]
        if (
            item["dimensions_mm"] != dims
            or pose["build_axis"] != "X"
            or pose["shoulders"][0]["root_widths_mm"] != widths
        ):
            return False
    return True


def run(studio, work, output, args, deadline):
    output.mkdir()
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ValueError("Studio exceeded its slice budget.")
    try:
        subprocess.run(
            [
                str(studio),
                "--debug",
                "2",
                "--orient",
                "0",
                "--outputdir",
                str(output),
                *map(str, args),
            ],
            cwd=output,
            timeout=remaining,
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=dict(os.environ, APPDATA=str(work), LOCALAPPDATA=str(work)),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (subprocess.SubprocessError, OSError) as exc:
        raise ValueError(
            "Studio failed or timed out. Check the configured profiles and bed fit."
        ) from exc


def editable(source, target):
    """Discard temporary slice products, keeping Studio's resolved nozzle metadata."""
    with ZipFile(source) as archive, ZipFile(target, "x") as out:
        for entry in archive.infolist():
            name = entry.filename
            if (
                name.endswith((".gcode", ".gcode.md5", ".bgcode"))
                or name == "Metadata/_rels/model_settings.config.rels"
                or re.fullmatch(r"Metadata/plate_\d+\.json", name)
            ):
                continue
            data = archive.read(entry)
            if name in ("Metadata/slice_info.config", "Metadata/model_settings.config"):
                root = ET.fromstring(data)
                if name.endswith("slice_info.config"):
                    for plate in root.findall("plate"):
                        root.remove(plate)
                else:
                    for node in root.findall(".//metadata[@key='gcode_file']"):
                        node.set("value", "")
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            out.writestr(entry, data)


def validate_slice(folder, records, plates):
    """Check the export contract in the same plate order as placement verification."""
    pending = {Path(f["path"]).name: f for f in records}
    for plate in plates:
        if plate["warning_message"]:
            raise ValueError("Studio reported a warning. Review the plate before exporting.")
        with checking(plate), gcode_path(folder, plate).open(encoding="utf8") as fp:
            arachne = any(line.strip() == "; wall_generator = arachne" for line in fp)
        if not arachne:
            raise ValueError("Studio did not slice with Arachne.")
        for obj in plate["objects"]:
            with checking(plate):
                item = pending.pop(obj["name"], None)
                if item is None or obj["triangle_count"] != item["triangles"]:
                    raise ValueError("Unexpected or repaired part in the slice.")
                box = obj["bbox"]
                x, y, z = item["dimensions_mm"]
                # Studio can rotate the arrangement on the bed. It must keep Z.
                actual = sorted([box["width"], box["depth"]]) + [box["height"], box["z"]]
                if not all(
                    math.isclose(a, b, abs_tol=0.001)
                    for a, b in zip(actual, sorted([x, y]) + [z, 0])
                ):
                    raise ValueError("Studio changed the expected pose or scale.")
        yield plate
    if pending:
        raise ValueError("Studio skipped a part.")


def make_project(batch, folder, records, parts, wall_bends=None, *, before_slice=None):
    """Only the operator's trusted configuration can select the executable or presets."""
    path = setting("STUDIO")
    profiles = setting("PROFILES")
    if not path and not profiles:
        if wall_bends:
            raise ValueError("Configure Studio to verify required bends.")
        return {
            "status": "unconfigured",
            "review": "STL only. Configure Studio for Arachne projects.",
        }
    if not path or not profiles:
        raise ValueError("Configure both Studio and its local profile directory.")
    studio, presets = Path(path), Path(profiles)
    if not all(p.is_absolute() and not str(p).startswith("\\\\") for p in (studio, presets)):
        raise ValueError("Use absolute local Studio and profile paths.")
    if not studio.is_file() or not presets.is_dir():
        raise ValueError("Missing Studio or local profile folder.")
    files = [batch / Path(f["path"]).name for f in records]
    work = batch.parent / "studio"
    work.mkdir()
    machine, process, filament = (presets / f"{p}.json" for p in ("machine", "process", "filament"))
    profile = json.loads(process.read_text(encoding="utf-8-sig"))
    reference = (
        reference_pair(records, parts)
        and profile.get("name") == "0.20mm Standard @BBL P3C"
        and profile.get("curr_bed_type") == "Textured PEI Plate"
        and json.loads(machine.read_text(encoding="utf-8-sig")).get("name")
        == "Bambu Lab P3C 0.4 nozzle"
        and json.loads(filament.read_text(encoding="utf-8-sig")).get("name")
        == "Bambu PLA Basic @BBL P3C"
    )
    resolved = work / "process.json"
    resolved.write_text(json.dumps(prepare(profile, coupon=reference)), encoding="utf8")
    draft = work / "draft"
    deadline = time.monotonic() + 100
    if before_slice is not None:
        before_slice()
    run(
        studio,
        work,
        draft,
        [
            "--load-settings",
            f"{machine};{resolved}",
            "--load-filaments",
            filament,
            "--arrange",
            "1",
            "--slice",
            "0",
            "--export-3mf",
            "draft.3mf",
            *files,
        ],
        deadline,
    )
    source = work / "editable.3mf"
    editable(draft / "draft.3mf", source)
    final = batch / f"{folder}.3mf"
    marks = {f"part-{key}.stl": value for key, value in (wall_bends or {}).items()}

    def inspect_copy(name, rear_seam):
        candidate = work / f"{name}.3mf"
        prepare_project(source, candidate, coupon=reference, rear_seam=rear_seam)
        with ZipFile(candidate) as z:
            settings = json.loads(z.read(SETTINGS))
            keys = set(settings["different_settings_to_system"][0].split(";"))
            expected = _settings(profile, reference)
            if rear_seam:
                expected["seam_position"] = "back"
            if not expected.keys() <= keys or any(settings[k] != v for k, v in expected.items()):
                raise ValueError("Desktop process overrides were lost.")
            if len(ET.fromstring(z.read("3D/3dmodel.model")).findall("{*}build/{*}item")) != len(
                files
            ):
                raise ValueError("Incomplete 3MF.")
        test = work / name
        if before_slice is not None:
            before_slice()
        run(
            studio,
            work,
            test,
            ["--arrange", "0", "--slice", "0", "--export-3mf", "slice.3mf", candidate],
            deadline,
        )
        reports = verify_walls(
            candidate,
            test,
            marks,
            require_archive=True,
            validate=lambda plates: validate_slice(test, records, plates),
        )
        count = len({r["plate"] for r in reports})
        if reference and check(test):
            raise ValueError("A reference dovetail bend lost a continuous wall.")
        candidate.rename(final)
        return settings, count, reports

    adjusted = False
    try:
        settings, count, reports = inspect_copy("reopen", False)
    except InterruptedWall:
        if reference or profile.get("seam_position") == "back":
            raise
        # Try once on a fresh private copy. All plates must pass together.
        adjusted = True
        settings, count, reports = inspect_copy("rear", True)
    by_name = {report["part"]: report for report in reports}
    for item in records:
        report = by_name[Path(item["path"]).name]
        pose = item["orientation"]
        pose["wall_continuity"] = report
        pose["toolpaths_verified"] = report["status"] == "verified"
        if pose["roots_checked"] and not pose["toolpaths_verified"]:
            raise ValueError(f"Could not locate the expected roots on {report['part']}.")
    return {
        "status": "sliced",
        "path": f"{folder}/{final.name}",
        "plates": count,
        "wall_generator": "arachne",
        "desktop_overrides": True,
        "printer": settings["printer_settings_id"],
        "process": settings["print_settings_id"],
        "filament": settings["filament_settings_id"],
        "wall_bends": reports,
        "seam_adjusted": adjusted,
        "seam_position": settings.get("seam_position"),
        "reference_cross_check": reference,
    }
