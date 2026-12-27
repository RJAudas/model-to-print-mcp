"""Match the editable project to one Studio slice before testing any bends."""

import json
import math
from collections import Counter
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from itertools import pairwise
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from .sections import POSITION_TOLERANCE as EPS
from .sections import instances, project_plates
from .slice import SliceError, require_output
from .toolpaths import layers


class UnverifiedPlacement(ValueError):
    """A coordinate or identity failure must never trigger a seam retry."""

    def __init__(self, number, message, names):
        super().__init__(message)
        self.number = str(number)
        self.names = names


def unverified(number, names, reason):
    parts = ", ".join(str(n) for n in names if n) or "unknown part"
    return UnverifiedPlacement(
        number,
        f"Plate {number or 'unknown'}, {parts}. Wall continuity unverified. {reason} "
        "Check the project and fresh slice together. No files were released.",
        names,
    )


@contextmanager
def checking(plate):
    try:
        yield
    except UnverifiedPlacement:
        raise
    except (
        LookupError,
        TypeError,
        ValueError,
        OSError,
        BadZipFile,
        ParseError,
        ArithmeticError,
    ) as exc:
        names = [o.get("name") for o in plate["objects"]]
        if isinstance(exc, OSError):
            reason = "Could not read Studio output."
        else:
            reason = f"Missing slice data: {exc}." if isinstance(exc, KeyError) else str(exc)
        raise unverified(plate["id"], names, reason) from exc


def ordered_plates(expected, reported):
    """Match all reported IDs and object names without using positions or paths."""
    ids = Counter(n for n, _, _ in expected)
    plates = []
    for number, names, problem in expected:
        if problem:
            raise unverified(number, names, problem)
        matches = [p for p in reported if isinstance(p, dict) and str(p.get("id")) == number]
        if (
            not number
            or not number.isascii()
            or not number.isdecimal()
            or number.startswith("0")
            or ids[number] != 1
            or len(matches) != 1
        ):
            raise unverified(number, names, "Slice does not uniquely cover all project plates.")
        plate = matches[0]
        objects = plate.get("objects")
        actual = (
            [o.get("name") if isinstance(o, dict) else None for o in objects]
            if isinstance(objects, list)
            else []
        )
        if (
            not all(names)
            or not names
            or not all(isinstance(n, str) for n in actual)
            or len(set(names)) != len(names)
            or len(actual) != len(names)
            or set(actual) != set(names)
        ):
            raise unverified(
                number,
                names if all(names) and names else actual,
                "Ambiguous project or slice membership.",
            )
        plates.append(plate)
        yield plate
    if not plates or len(plates) != len(reported):
        extra = next((p for p in reported if isinstance(p, dict) and p not in plates), {})
        raise unverified(extra.get("id"), [], "Unexpected slice plate.")


def gcode_path(folder, plate):
    return folder / f"plate_{int(plate['id'])}.gcode"


def check_member(archive, path):
    """Compare the streams themselves, not just a name or a stored checksum."""
    with archive.open("Metadata/" + path.name) as embedded, path.open("rb") as external:
        while chunk := external.read(1024 * 1024):
            if embedded.read(len(chunk)) != chunk:
                raise ValueError("Embedded G-code differs from this slice.")
        if embedded.read(1):
            raise ValueError("Embedded G-code differs from this slice.")


@dataclass(frozen=True)
class Footprints:
    parts: dict
    tower: dict | None

    def clearances(self, plate):
        """Check the tower only after identifying which archive to trust."""
        if self.tower is None:
            return {}
        tower = self.tower.get("bbox")
        if not valid_box(tower):
            raise SliceError("Invalid prime tower footprint.")
        evidence = {}
        for name, box in self.parts.items():
            gap = tower_clearance(tower, box)
            if not math.isfinite(gap):
                raise SliceError("Invalid prime tower footprint clearance.")
            if gap == 0:
                reason = SliceError("The prime tower footprint touches or overlaps this part.")
                raise unverified(plate["id"], [name], str(reason)) from reason
            evidence[name] = {"bbox_mm": tower, "clearance_mm": gap}
        return evidence


def valid_box(box):
    return (
        isinstance(box, list)
        and len(box) == 4
        and all(type(v) in (int, float) and math.isfinite(v) for v in box)
        and box[0] < box[2]
        and box[1] < box[3]
    )


def tower_clearance(tower, box):
    """Shortest XY distance between two closed first-layer rectangles."""
    dx = max(0, tower[0] - box[2], box[0] - tower[2])
    dy = max(0, tower[1] - box[3], box[1] - tower[3])
    return math.hypot(dx, dy)


def footprints(archive, plate):
    data = json.loads(archive.read(f"Metadata/plate_{plate['id']}.json"))
    objects = data["bbox_objects"]
    names = {o["name"] for o in plate["objects"]}
    rows = {item["name"]: item for item in objects}
    # A printable named wipe_tower still needs its own footprint and wall paths.
    extra = rows.keys() - names
    if len(rows) != len(objects) or names - rows.keys() or extra - {"wipe_tower"}:
        raise ValueError("Missing or ambiguous local object footprints.")
    tower = rows.pop("wipe_tower") if extra else None
    boxes = {name: item["bbox"] for name, item in rows.items()}
    for name, box in boxes.items():
        if not valid_box(box):
            raise ValueError(f"Invalid local footprint for {name}.")
    return Footprints(boxes, tower)


def slice_candidates(folder, expected, since, archive_path):
    """Managed runs use the exact requested file. Offline runs may rename a slice."""
    best = -1
    paths = []
    stale = False
    candidates = [archive_path] if archive_path else folder.glob("*.3mf", case_sensitive=False)
    for path in candidates:
        matched = 0
        try:
            require_output(path, "sliced 3MF", since)
            with ZipFile(path) as archive:
                files = archive.namelist()
                if not any(
                    name.endswith((".gcode", ".bgcode"))
                    or name.startswith("Metadata/plate_")
                    and name.endswith(".json")
                    for name in files
                ):
                    continue  # Editable project, not a slice.
                for number, _, _ in expected:
                    check_member(archive, folder / f"plate_{int(number)}.gcode")
                    matched += 1
        except SliceError:
            stale = True
            continue
        except (KeyError, OSError, ValueError, BadZipFile):
            pass  # Never fall back to an archive-free slice after a mismatch.
        if matched > best:
            best = matched
            paths = []
        if matched == best:
            paths.append(path)
    if not paths and stale:
        raise SliceError("Missing or stale sliced 3MF. Use a fresh slice.")
    return paths, best


def match_plate(archive, assignments, plate, source):
    """Check a plate in an already selected archive, including its tower."""
    boxes = match_footprints(archive, assignments, plate, source)
    boxes.clearances(plate)
    return boxes.parts


def match_footprints(archive, assignments, plate, source):
    number = str(plate["id"])
    entries = [(names, error) for n, names, error in assignments if n == number]
    if len(entries) != 1:
        raise ValueError("Missing or duplicate plate in sliced 3MF.")
    names, error = entries[0]
    if error:
        raise ValueError(error)
    if len(names) != len(source) or set(names) != {part.name for part in source.values()}:
        raise ValueError("Sliced model membership differs.")
    sliced = instances(archive, plate)
    if source.keys() != sliced.keys() or not all(
        part.matches(sliced[key]) for key, part in source.items()
    ):
        raise ValueError("Sliced model geometry or instance labels differ.")
    return footprints(archive, plate)


def bounds(loops):
    points = [v for loop in loops for v in loop]
    return (
        min(p.real for p in points),
        min(p.imag for p in points),
        max(p.real for p in points),
        max(p.imag for p in points),
    )


def translation(section, local):
    return tuple(((section[i] - local[i]) + (section[i + 2] - local[i + 2])) / 2 for i in (0, 1))


def straight_support(segments, axis):
    """Find straight runs at both extremes, with the width at each flank."""
    if not segments:
        return None
    values = [q[axis] for a, b, _ in segments for q in (a, b)]
    ends = min(values), max(values)
    widths = [set(), set()]
    for a, b, width in segments:
        length = abs(a[1 - axis] - b[1 - axis])
        # A narrow arm can end in two short, collinear extrusion moves.
        if length < 0.15 or abs(a[axis] - b[axis]) > 0.04 * length:
            continue
        for i, end in enumerate(ends):
            if min(abs(a[axis] - end), abs(b[axis] - end)) <= EPS:
                widths[i].add(width)
    if len(widths[0]) == 1 and widths[0] == widths[1]:
        return *ends, next(iter(widths[0]))
    return None


def independent_shifts(loops, segments):
    """Opposite walls at the same width cancel the inset. No continuity score is used."""
    mesh = [
        ((a.real, a.imag), (b.real, b.imag), 0)
        for loop in loops
        for a, b in pairwise(loop + [loop[0]])
    ]
    for axis in (0, 1):
        faces = straight_support(mesh, axis)
        walls = straight_support(segments, axis)
        if not faces or not walls:
            continue
        left, right, width = walls
        if width is None or not math.isfinite(width) or width <= 0:
            continue
        low = faces[0] + width / 2 - left
        high = faces[1] - width / 2 - right
        if abs(low - high) <= 2 * EPS:
            yield axis, (low + high) / 2


def plate_origin(parts, folder, plate, boxes):
    candidates = {}
    origin = [None, None]
    expanded = {}
    checks = {key: [0, 0] for key in parts}
    with gcode_path(folder, plate).open(encoding="utf8") as stream:
        for layer in layers(stream, parts):
            for label, part in parts.items():
                if layer.middle >= part.height:
                    continue
                if layer.index == 1:
                    box = bounds(part.section(layer.middle))
                    if not layer.runs[label]:
                        raise ValueError(f"Missing labeled first-layer paths for {part.name}.")
                    if boxes is None:
                        candidates[label] = (0.0, 0.0)  # Must still be proven below.
                    else:
                        local = boxes[part.name]
                        if any(
                            not (
                                local[0] - EPS <= x <= local[2] + EPS
                                and local[1] - EPS <= y <= local[3] + EPS
                            )
                            for _, run in layer.runs[label]
                            for x, y in run
                        ):
                            raise ValueError(
                                f"First-layer paths disagree with the footprint of {part.name}."
                            )
                        # Auto brims around separate post feet can be clipped
                        # asymmetrically. In that case use the opposite walls
                        # on later layers, retaining the footprint as a bound.
                        if layer.brim and any(
                            local[i + 2] - local[i] > box[i + 2] - box[i] + EPS for i in (0, 1)
                        ):
                            expanded[label] = (box, local)
                            candidates[label] = [None, None]
                            continue
                        candidates[label] = translation(box, local)
                    if origin[0] is None:
                        origin[:] = candidates[label]
                    elif math.dist(candidates[label], origin) > EPS:
                        raise ValueError("Objects disagree on the plate origin.")
                    continue
                segments = layer.outer_segments[label]
                if segments:
                    for axis, measured in independent_shifts(part.section(layer.middle), segments):
                        if candidates[label][axis] is None:
                            candidates[label][axis] = measured
                        if origin[axis] is None:
                            origin[axis] = measured
                        # Never compound the tolerance through another part's estimate.
                        if (
                            abs(measured - candidates[label][axis]) > EPS
                            or abs(measured - origin[axis]) > EPS
                        ):
                            raise ValueError(
                                f"Conflicting local coordinates for {part.name} on layer {layer.index}."
                            )
                        checks[label][axis] += 1
    for label, part in parts.items():
        if label not in candidates or min(checks[label]) < 2:
            raise ValueError(f"Insufficient independent XY evidence for {part.name}.")
        if label in expanded:
            box, local = expanded[label]
            if math.dist(candidates[label], origin) > EPS or any(
                box[i] - origin[i] < local[i] - EPS or box[i + 2] - origin[i] > local[i + 2] + EPS
                for i in (0, 1)
            ):
                raise ValueError(f"Brim footprint disagrees with {part.name}.")
    return tuple(origin)


def placement_candidate(project, folder, plates, path):
    """Finish each plate before reading the next. Never combine two archives."""
    result = []
    with ExitStack() as stack:
        for index, plate in enumerate(plates):
            with checking(plate):
                source = instances(project, plate)
                boxes = None
                if path is not None:
                    if index == 0:
                        archive = stack.enter_context(ZipFile(path))
                        assignments = list(project_plates(archive))
                        files = archive.namelist()
                        duplicates = {f for f, n in Counter(files).items() if n > 1}
                        if any(not f.startswith("Metadata/plate_") for f in duplicates):
                            raise ValueError("Duplicate members in sliced 3MF.")
                    if any(f.startswith(f"Metadata/plate_{plate['id']}.") for f in duplicates):
                        raise ValueError("Duplicate plate data in sliced 3MF.")
                    boxes = match_footprints(archive, assignments, plate, source)
                origin = plate_origin(source, folder, plate, boxes.parts if boxes else None)
                result.append((plate, origin, boxes))
        if path is not None:
            expected = {f"Metadata/plate_{p['id']}.gcode" for p, _, _ in result}
            if (
                duplicates
                or len(assignments) != len(result)
                or {f for f in files if f.endswith((".gcode", ".bgcode"))} != expected
            ):
                with checking(result[0][0]):
                    raise ValueError("Unexpected plate data in sliced 3MF.")
    return result


def preflight(project, folder, reported, since, *, managed, archive_path=None):
    """Require the complete manifest and all files before reading any toolpaths."""
    first = next((p for p in reported if isinstance(p, dict)), {})
    try:
        expected = list(project_plates(project))
    except (KeyError, BadZipFile, ParseError) as exc:
        raise unverified(first.get("id"), [], "Missing project plate metadata.") from exc
    plates = list(ordered_plates(expected, reported))
    if archive_path:
        with checking(plates[0]):
            require_output(archive_path, "sliced 3MF", since)
    for plate in plates:
        with checking(plate):
            require_output(gcode_path(folder, plate), "plate G-code", since)
    for plate in plates:
        with checking(plate):
            if managed and plate.get("warning_message") != "":
                raise SliceError("Missing warning status or a Studio plate warning.")
            for obj in plate["objects"]:
                box = obj.get("bbox")
                if (
                    not isinstance(box, dict)
                    or not all(
                        type(box.get(k)) in (int, float) and math.isfinite(box[k])
                        for k in ("x", "y", "z", "width", "depth", "height")
                    )
                    or min(box["width"], box["depth"], box["height"]) <= 0
                ):
                    raise SliceError("Missing or invalid part bounds in the Studio report.")
                if managed and (
                    type(obj.get("triangle_count")) is not int or obj["triangle_count"] <= 0
                ):
                    raise SliceError("Missing or invalid Studio triangle count.")
    return expected, plates


def plate_origins(project, folder, reported, require_archive, validate, since, archive_path):
    placements = verified_placements(
        project, folder, reported, require_archive, validate, since, archive_path
    )
    return [(plate, origin) for plate, origin, _ in placements]


def verified_placements(project, folder, reported, require_archive, validate, since, archive_path):
    """Keep origins and tower clearances together from one uniquely matching slice."""
    expected, ordered = preflight(
        project, folder, reported, since, managed=validate is not None, archive_path=archive_path
    )
    try:
        paths, matched = slice_candidates(folder, expected, since, archive_path)
    except SliceError as exc:
        number, names, _ = expected[0]
        raise unverified(number, names, str(exc)) from exc
    if paths and matched < len(expected):
        number, names, _ = expected[matched]
        raise unverified(number, names, "Missing or mismatched embedded G-code.")
    if not paths:
        if archive_path or require_archive or len(expected) != 1:
            number, names, _ = expected[0]
            raise unverified(number, names, "Missing matching sliced 3MF.")
        paths = [None]
    match = None
    failures = []
    for path in paths:
        plates = validate(ordered) if validate else ordered
        try:
            candidate = placement_candidate(project, folder, plates, path)
        except UnverifiedPlacement as exc:
            failures.append(exc)
            continue
        if match is not None:
            number, names, _ = expected[0]
            raise unverified(number, names, "Multiple sliced 3MFs match this slice.")
        match = candidate
    if match is None:
        order = [n for n, _, _ in expected]

        def failure_order(exc):
            return (order.index(exc.number) if exc.number in order else len(order), str(exc))

        raise min(failures, key=failure_order)
    # Clearance cannot break a tie between otherwise identical slices.
    result = []
    for plate, origin, boxes in match:
        with checking(plate):
            result.append((plate, origin, boxes.clearances(plate) if boxes else {}))
    return result
