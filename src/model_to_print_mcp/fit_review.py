"""Build a self-contained, read-only review from this operation's captured triangles."""

import json
from importlib.resources import files

from .evidence import current
from .validation.sections import contours


def section(parts, moving, report, station):
    along, side, lift = (
        "XYZ".index(axis[-1])
        for axis in (
            report["axis"],
            report["play"]["side_positive"]["axis"],
            report["play"]["lift"]["axis"],
        )
    )
    if station is None:
        xs = [p[along] for p in parts[moving][0]]
        station = (max(xs) + min(xs)) / 2
    outlines = {}
    spans = {}
    for key, (vertices, triangles) in parts.items():
        points = [(p[side], p[lift], p[along]) for p in vertices]
        faces = ([points[i] for i in tri] for tri in triangles)
        loops = list(contours(faces, station))
        if not loops:
            continue
        outlines[key] = [[[p.real, p.imag] for p in loop] for loop in loops]
        spans[key] = [
            round(max(coords) - min(coords), 5)
            for coords in zip(*(p for loop in outlines[key] for p in loop), strict=True)
        ]
    if moving not in outlines or len(outlines) < 2:
        raise ValueError("Choose a section through the mover and a fixed part.")
    return {
        "station_mm": station,
        "axes": ["XYZ"[side], "XYZ"[lift]],
        "spans_mm": spans,
    }, outlines


def fit_review_page(service, job_id, result, moving, fixed, station):
    """No live calls, user paths or approval state. A page failure can't hide a collision."""
    report = result["fit_review"]
    evidence = current.get()
    view = evidence.views.get("model", {}) if evidence else {}
    report.update(moving=moving, fixed=fixed, page=None)
    if (
        view.get("moving") != moving
        or view.get("axis") != report["axis"]
        or set(view.get("parts", {})) != {moving, *fixed}
    ):
        report["unavailable"] = "No bounded motion snapshot. Do not request approval."
        return
    try:
        parts = view["parts"]
        report["section"], outlines = section(parts, moving, report, station)
        identity = result.get("review") or {
            **{key: service.scene[key] for key in ("pid", "file", "scene", "target_id")},
            "export_ids": service.job(job_id)["exports"],
            "revision": None,
        }
        data = {
            "review": identity,
            "job": job_id,
            "names": {k: p["name"] for k, p in result["parts"].items()},
            "parts": parts,
            "outlines": outlines,
            "travel": result["samples"],
            "fit": report,
        }
        # Names and paths are untrusted text, including inside a JSON script element.
        payload = json.dumps(data, allow_nan=False).replace("<", r"\u003c")
        template = files(__package__).joinpath("fit_review.html").read_text(encoding="utf8")
        path = service.state / f"fit-{evidence.key}.html"
        with path.open("x", encoding="utf8") as page:
            page.write(template.replace("<!--snapshot-->", payload))
        report["page"] = str(path)
        evidence.source["fit_review_page"] = str(path)
    except (OSError, ValueError, IndexError, KeyError, TypeError):
        report["unavailable"] = (
            "Could not create the review. Check the section station and private state folder. "
            "Do not request approval."
        )
