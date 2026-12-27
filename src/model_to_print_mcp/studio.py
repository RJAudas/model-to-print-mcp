"""Build and test an editable project from the verified local batch only."""

import json
import math
import re
import shutil
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

from .evidence import current
from .handoff import digest
from .plates import assembly_args, check_layout, restore_names
from .process import PRINT_DEFAULTS, SETTINGS, Coupon, _settings, prepare, prepare_project
from .settings import setting
from .slice_queue import slot
from .studio_run import attempt, load_profiles, run, stage_errors, valid_height
from .validation.coupon import check
from .validation.placement import check_member, checking, gcode_path, preflight
from .validation.slice import SliceError, read_report, require_output
from .validation.walls import InterruptedWall, WallBend, verify_walls


def reference_coupon(records, parts, inputs):
    """Choose a calibration from measured sections and a matching printer setup."""
    if len(records) != 2:
        return None
    profile = inputs["process"]
    if not (
        profile["name"] == "0.20mm Standard @BBL P3C"
        and profile.get("curr_bed_type") == "Textured PEI Plate"
        and inputs["machine"]["name"] == "Bambu Lab P3C 0.4 nozzle"
        and inputs["machine"].get("nozzle_diameter") == ["0.4"]
        and inputs["filament"]["name"] == "Bambu PLA Basic @BBL P3C"
    ):
        return None
    slide = parts[records[0]["id"]]["slide"]
    sections = {}
    for item in records:
        part = parts[item["id"]]
        pose = item["orientation"]
        if (
            not slide
            or part["slide"] != slide
            or item["triangles"] != 28
            or pose["build_axis"] != "X"
            or pose["section_rise_axis"] != "Y"
            or len(pose["shoulders"]) != 1
        ):
            return None
        shoulder = pose["shoulders"][0]
        sections[part["role"]] = (
            *item["dimensions_mm"],
            pose["end_face_mm2"],
            shoulder["at_mm"],
            *shoulder["root_widths_mm"],
        )

    def matches(role, expected):
        measured = sections.get(role, ())
        # STL vertices are float32. Allow rounding at the 2.3 and 8.8 mm faces.
        return len(measured) == len(expected) and math.dist(measured, expected) <= 1e-5

    if matches("rail", (16, 6, 36, 64, 2, 6)):
        if matches("carriage", (14, 6.5, 10, 56, 4, 1.625, 1.625)):
            return Coupon.GAP_025
        if matches("carriage", (14, 6.5, 10, 55.4, 4, 1.55, 1.55)):
            return Coupon.GAP_030
    return None


def editable(source, target, color_plates=None):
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
                    if color_plates:
                        restore_names(root, color_plates)
                    for node in root.findall(".//metadata[@key='gcode_file']"):
                        node.set("value", "")
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            out.writestr(entry, data)


def validate_slice(folder, records, plates, *, blender=False):
    """Check the export contract in the same plate order as placement verification."""
    pending = {Path(f["path"]).name: f for f in records}
    for plate in plates:
        if plate.get("warning_message") != "":
            raise SliceError("Studio reported a warning. Review the plate before exporting.")
        with checking(plate), gcode_path(folder, plate).open(encoding="utf8") as fp:
            config = {
                line.strip()
                for line in fp
                if line.startswith(("; wall_generator =", "; enable_support ="))
            }
        if "; wall_generator = arachne" not in config:
            raise SliceError("Studio did not slice with Arachne.")
        if blender and {line for line in config if line.startswith("; enable_support")} != {
            "; enable_support = 0"
        }:
            raise SliceError("Could not confirm slicer support generation is off.")
        for obj in plate["objects"]:
            with checking(plate):
                item = pending.pop(obj["name"], None)
                if item is None or obj["triangle_count"] != item["triangles"]:
                    raise SliceError("Unexpected or repaired part in the slice.")
                box = obj["bbox"]
                x, y, z = item["dimensions_mm"]
                # Studio can rotate the arrangement on the bed. It must keep Z.
                actual = sorted([box["width"], box["depth"]]) + [box["height"], box["z"]]
                if not all(
                    math.isclose(a, b, abs_tol=0.001)
                    for a, b in zip(actual, sorted([x, y]) + [z, 0])
                ):
                    raise SliceError("Studio changed the expected pose or scale.")
        yield plate
    if pending:
        raise SliceError("Studio skipped a part.")


def prepare_copy(
    work,
    source,
    inputs,
    reference,
    rear_seam,
    color_plates=None,
    thumbnails=None,
    paint=None,
    blender=False,
):
    candidate = work / ("rear.3mf" if rear_seam else "reopen.3mf")
    overrides = {
        part.filename: part.wall_loops
        for plate in color_plates or []
        for part in plate.parts
        if part.wall_loops
    }
    prepare_project(
        source,
        candidate,
        coupon=reference,
        rear_seam=rear_seam,
        object_walls=overrides,
        blender=blender,
    )
    with ZipFile(candidate) as z:
        settings = json.loads(z.read(SETTINGS))
        if color_plates:
            check_layout(z, color_plates, inputs["filament"], thumbnails=thumbnails)
        if paint:
            paint.check(z, inputs["filament"])
        if (
            settings.get("printer_settings_id") != inputs["machine"]["name"]
            or settings.get("print_settings_id") != inputs["process"]["name"]
            or (
                not color_plates
                and not paint
                and settings.get("filament_settings_id") != [inputs["filament"]["name"]]
            )
            or not valid_height(settings.get("layer_height"))
        ):
            raise SliceError("Check the draft project profile IDs and layer height.")
        keys = set(settings["different_settings_to_system"][0].split(";"))
        expected = _settings(inputs["process"], reference, blender=blender)
        if rear_seam:
            expected["seam_position"] = "back"
        if not expected.keys() <= keys or any(settings[k] != v for k, v in expected.items()):
            raise SliceError("Desktop process overrides were lost.")
    return candidate, settings, digest(candidate)


def make_project(
    batch,
    folder,
    records,
    parts,
    wall_bends=None,
    *,
    before_slice=None,
    color_plates=None,
    paint=None,
    blender=False,
):
    args = (batch, folder, records, parts, wall_bends, before_slice, color_plates, paint, blender)
    if setting("STUDIO") and setting("PROFILES"):
        with slot():
            return _project(*args)
    return _project(*args)


def _project(batch, folder, records, parts, wall_bends, before_slice, color_plates, paint, blender):
    """Only the operator's trusted configuration can select the executable or presets."""
    for item in records:
        pose = item["orientation"]
        pose.pop("wall_continuity", None)
        pose["toolpaths_verified"] = False
    path = setting("STUDIO")
    profiles = setting("PROFILES")
    if not path and not profiles:
        if paint:
            raise ValueError("Configure Studio for face colors.")
        if color_plates:
            raise ValueError("Configure Studio for color plates.")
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
    try:
        work.mkdir()
    except OSError:
        raise SliceError("Could not create a fresh Studio workspace.") from None
    inputs = load_profiles(presets, work)
    profile = inputs["process"]
    reference = reference_coupon(records, parts, inputs)
    resolved = work / "process.json"
    try:
        resolved.write_text(
            json.dumps(prepare(profile, coupon=reference, blender=blender)), encoding="utf8"
        )
    except (ValueError, TypeError, OSError, OverflowError):
        raise SliceError("Check the resolved Studio process profile.") from None
    source = work / "editable.3mf"
    final = batch / f"{folder}.3mf"
    sliced = batch / f"{folder}.gcode.3mf"
    marks = {f"part-{key}.stl": value for key, value in (wall_bends or {}).items()}
    deadline = time.monotonic() + 100
    if before_slice is not None:
        before_slice()
    with attempt(work, "draft", records) as (draft, since):
        draft_records = records
        sources = files
        if color_plates:
            args = assembly_args(
                color_plates, batch, draft, _settings(profile, reference)["wall_loops"]
            )
            aliases = {part.part_id: part.alias for p in color_plates for part in p.parts}
            draft_records = [dict(r, path=aliases[r["id"]]) for r in records]
            sources = []
        elif paint:
            (file,) = files
            args, painted = paint.draft_args(draft, file.name)
            sources = [painted]
        else:
            args = ["--load-filaments", work / "filament.json", "--arrange", "1"]
        run(
            studio,
            work,
            draft,
            [
                "--load-settings",
                f"{work / 'machine.json'};{resolved}",
                *args,
                "--slice",
                "0",
                "--export-3mf",
                "draft.3mf",
                *sources,
            ],
            deadline,
        )
        result = read_report(draft, since)
        path = draft / "draft.3mf"
        require_output(path, "draft 3MF", since)
        with ZipFile(path) as archive:
            (draft / "project.json").write_bytes(archive.read(SETTINGS))
            _, plates = preflight(archive, draft, result["sliced_plates"], since, managed=True)
            embedded = [n for n in archive.namelist() if n.endswith((".gcode", ".bgcode"))]
            expected = [f"Metadata/{gcode_path(draft, p).name}" for p in plates]
            if sorted(embedded) != sorted(expected):
                raise SliceError("Unexpected or missing draft plate G-code.")
            model = ET.fromstring(archive.read("3D/3dmodel.model"))
            if len(model.findall("{*}build/{*}item")) != len(files):
                raise SliceError("Incomplete 3MF.")
            thumbnails = None
            if paint:
                paint.check(archive, inputs["filament"], plates)
            if color_plates:
                thumbnails = check_layout(
                    archive, color_plates, inputs["filament"], draft=True, sliced=True
                )
            names = [obj["name"] for p in plates for obj in p["objects"]]
            if sorted(names) != sorted(Path(r["path"]).name for r in draft_records):
                raise SliceError("Studio did not slice the complete batch.")
            for plate in validate_slice(draft, draft_records, plates, blender=blender):
                check_member(archive, gcode_path(draft, plate))
        editable(path, source, color_plates)
        candidate, settings, project_hash = prepare_copy(
            work, source, inputs, reference, False, color_plates, thumbnails, paint, blender
        )

    def inspect_copy(name, candidate, settings, project_hash):
        if evidence := current.get():
            evidence.stage = name
        if before_slice is not None:
            before_slice()
        with attempt(work, name, records) as (test, since):
            (test / "project.json").write_text(json.dumps(settings), encoding="utf8")
            run(
                studio,
                work,
                test,
                ["--arrange", "0", "--slice", "0", "--export-3mf", "slice.3mf", candidate],
                deadline,
            )
            archive = test / "slice.3mf"
            try:
                slice_hash = digest(archive)
            except (OSError, ValueError):
                # Let the verifier classify a rejected slice or missing output first.
                slice_hash = None

            def validate(plates):
                if paint:
                    with ZipFile(archive) as z:
                        paint.check(z, inputs["filament"], plates)
                if color_plates:
                    with ZipFile(archive) as z:
                        check_layout(
                            z, color_plates, inputs["filament"], sliced=True, thumbnails=thumbnails
                        )
                return validate_slice(test, records, plates, blender=blender)

            reports = verify_walls(
                candidate,
                test,
                marks,
                require_archive=True,
                archive_path=archive,
                since=since,
                validate=validate,
                supports={Path(r["path"]).name: r["supports"] for r in records if "supports" in r},
            )
            # The extra fixed-cut coupon check requires both parts on one bed.
            if reference and not color_plates and check(test, since=since, coupon=reference):
                raise SliceError("A reference dovetail bend lost a continuous wall.")
            by_name = {report["part"]: report for report in reports}
            for item in records:
                report = by_name[Path(item["path"]).name]
                if item["orientation"]["roots_checked"] and report["status"] != "verified":
                    raise SliceError(f"Could not locate the expected roots on {report['part']}.")
            # Keep the original in the attempt for private tracing, including on a retry.
            if not slice_hash:
                raise SliceError("Could not confirm the sliced archive.")
            hashes = {final.name: project_hash, sliced.name: slice_hash}
            with archive.open("rb") as source_file, sliced.open("xb") as target:
                shutil.copyfileobj(source_file, target)
            candidate.rename(final)
            return reports, by_name, hashes

    adjusted = False
    try:
        reports, by_name, hashes = inspect_copy("reopen", candidate, settings, project_hash)
    except InterruptedWall:
        if reference or profile.get("seam_position") == "back":
            raise
        # Try once on a fresh private copy. All plates must pass together.
        adjusted = True
        with stage_errors(work, "rear preparation", records):
            candidate, settings, project_hash = prepare_copy(
                work, source, inputs, reference, True, color_plates, thumbnails, paint, blender
            )
        reports, by_name, hashes = inspect_copy("rear", candidate, settings, project_hash)
    for item in records:
        report = by_name[Path(item["path"]).name]
        pose = item["orientation"]
        pose["wall_continuity"] = report
        pose["toolpaths_verified"] = report["status"] == "verified"
    saved_keys = (
        "printer_settings_id",
        "print_settings_id",
        "filament_settings_id",
        "nozzle_diameter",
        "curr_bed_type",
        "layer_height",
        *PRINT_DEFAULTS,
        "seam_position",
        "initial_layer_line_width",
        "elefant_foot_compensation",
    )
    result = {
        "status": "sliced",
        "path": f"{folder}/{final.name}",
        "slice_path": f"{folder}/{sliced.name}",
        "sha256": hashes,
        "settings": {key: settings[key] for key in saved_keys if key in settings},
        "plates": len({r["plate"] for r in reports}),
        "wall_generator": "arachne",
        "desktop_overrides": True,
        "printer": settings["printer_settings_id"],
        "process": settings["print_settings_id"],
        "filament": settings["filament_settings_id"],
        "wall_bends": reports,
        "seam_adjusted": adjusted,
        "seam_position": settings.get("seam_position"),
        "reference_cross_check": reference is not None and not color_plates,
        "reference_gap_mm": reference.value if reference else None,
        "initial_layer_line_width": settings.get("initial_layer_line_width"),
        "elefant_foot_compensation": settings.get("elefant_foot_compensation"),
    }
    if paint:
        result["face_colors"] = [
            {"material_slot": c.material_slot, "filament_slot": i, "color": c.color.upper()}
            for i, c in enumerate(paint.colors, 1)
        ]
    if color_plates or paint:
        result["settings"]["filament_colour"] = settings["filament_colour"]
    if color_plates:
        result["color_plates"] = [
            dict(plate.model_dump(exclude_none=True), plate=i, filament_slot=i)
            for i, plate in enumerate(color_plates, 1)
        ]
        result["critical_bends"] = {
            name: [WallBend.model_validate(b).model_dump(mode="json") for b in bends]
            for name, bends in marks.items()
        }
    return result
