"""Build both maker records from the same staged, successful Studio export."""

import hashlib
import json
import re
from pathlib import Path


def digest(path):
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        raise ValueError("Missing handoff file.")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(batch):
    """Detect replacement during the last live check without hashing large archives again."""
    result = {}
    for path in batch.iterdir():
        stat = path.lstat()
        result[path.name] = (stat.st_ino, stat.st_mode, stat.st_size, stat.st_mtime_ns)
    return result


def encode(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def label(value):
    """Keep names from Blender and Studio on one line and out of Markdown links."""
    if isinstance(value, list):
        return ", ".join(label(item) for item in value)
    return re.sub(r"([\\`*_\[\]()<>!|])", r"\\\1", " ".join(str(value).splitlines()))


def readme(index):
    state = "approved" if index["approved_revision"] else "direct export without recorded approval"
    lines = [
        "# Studio export",
        "",
        f"Open the [editable project]({index['editable_project']}) in Bambu Studio.",
        f"The [test slice]({index['sliced_copy']}) contains the checked G-code.",
        "Review the machine settings before printing.",
        "",
        f"Scene **{label(index['scene'])}** · Target `{index['target_id']}`",
        "",
        f"Design revision `{index['revision']}` · {state}",
        "",
        "[Scene index](scene-index.json) · [Wall evidence](wall-evidence.json)",
        "",
        "## Parts",
        "",
    ]
    for part in index["parts"]:
        lines.append(
            f"- Plate {part['plate']} · {label(part['name'])} "
            f"([{part['file']}]({part['file']})) · {part['wall_status'].replace('_', ' ')}"
        )
    if any(part.get("supports") for part in index["parts"]):
        lines.extend(
            [
                "",
                "## Removing temporary supports",
                "",
                (
                    "After printing, release the narrow contacts on the listed posts in order. "
                    "Slide each post out along the indicated Blender world axis. "
                    "Keep the surrounding walls, roof and all other part geometry intact. "
                    "Ease of removal has not been tested."
                ),
                "",
            ]
        )
        for part in index["parts"]:
            for post in part.get("supports", []):
                lines.append(
                    f"- {label(part['name'])} · {label(post['name'])} at plate XY "
                    f"{post['plate_xy_mm']} mm · remove toward {post['remove_toward']} "
                    f"· layers {post['first_layer']}–{post['last_layer']}"
                )
    if "color_plates" in index:
        lines.extend(["", "## Color plates", ""])
        for plate in index["color_plates"]:
            lines.append(
                f"- Plate {plate['plate']} · {label(plate['name'])} · "
                f"slot {plate['filament_slot']} · `{plate['color']}`"
            )
            for part in plate["parts"]:
                if "wall_loops" in part:
                    lines.append(f"  - Part {part['part_id']} · {part['wall_loops']} wall loops")
        if index["critical_bends"]:
            lines.extend(["", "The scene index keeps the original bend marks by STL name."])
    lines.extend(["", "## Saved project settings", ""])
    for key, value in index["settings"].items():
        lines.append(f"- `{key}` = {label(value)}")
    if index["seam_adjusted"]:
        lines.extend(["", "The rear seam retry passed."])
    return ("\n".join(lines) + "\n").encode()


def stage(batch, folder, job_id, review, approval, files, project, stls):
    """Use local filenames in the portable records and output-relative paths in MCP."""
    editable, sliced = f"{folder}.3mf", f"{folder}.gcode.3mf"
    hashes = project["sha256"]
    reports = project["wall_bends"]
    by_name = {r["part"]: r for r in reports}
    if (
        set(hashes) != {editable, sliced}
        or project["path"] != f"{folder}/{editable}"
        or project["slice_path"] != f"{folder}/{sliced}"
        or len(reports) != len(files)
        or by_name.keys() != stls.keys()
        or set(by_name) != {Path(item["path"]).name for item in files}
    ):
        raise ValueError("Incomplete handoff for this export.")

    parts = []
    for item in files:
        name = Path(item["path"]).name
        report = by_name[name]
        if name != f"part-{item['id']}.stl" or report != item["orientation"]["wall_continuity"]:
            raise ValueError("Part and wall evidence do not match.")
        parts.append(
            {
                "id": item["id"],
                "name": item["name"],
                "file": name,
                "plate": report["plate"],
                "wall_status": report["status"],
                **({"supports": report["support_paths"]} if report.get("support_paths") else {}),
            }
        )
    identity = {"job_id": job_id, "revision": review["revision"]}
    evidence = encode(dict(identity, sha256=hashes, wall_bends=reports))
    index = dict(
        identity,
        scene=review["scene"],
        target_id=review["target_id"],
        review_required=review["review_required"],
        review_state="approved" if approval else "direct",
        approved_revision=approval,
        settings=project["settings"],
        seam_adjusted=project["seam_adjusted"],
        parts=parts,
        editable_project=editable,
        sliced_copy=sliced,
        wall_evidence="wall-evidence.json",
        sha256={**hashes, "wall-evidence.json": hashlib.sha256(evidence).hexdigest()},
    )
    if "color_plates" in project:
        assigned = sorted(
            (p["part_id"], plate["plate"])
            for plate in project["color_plates"]
            for p in plate["parts"]
        )
        if assigned != sorted((p["id"], p["plate"]) for p in parts):
            raise ValueError("Color plates and verified assignments differ.")
        index.update(color_plates=project["color_plates"], critical_bends=project["critical_bends"])
    records = {
        "wall-evidence.json": evidence,
        "scene-index.json": encode(index),
        "README.md": readme(index),
    }
    if {p.name for p in batch.iterdir()} != (hashes.keys() | by_name.keys()):
        raise ValueError("Unexpected files in the staged export.")
    for name, data in records.items():
        (batch / name).write_bytes(data)

    # Recheck the final staged bytes, including both links back to the passing attempt.
    expected = {**stls, **hashes, **{k: hashlib.sha256(v).hexdigest() for k, v in records.items()}}
    staged = inventory(batch)
    if staged.keys() != expected.keys() or any(
        digest(batch / name) != value for name, value in expected.items()
    ):
        raise ValueError("Handoff files changed before release.")
    project.update(
        readme_path=f"{folder}/README.md",
        scene_index_path=f"{folder}/scene-index.json",
        wall_evidence_path=f"{folder}/wall-evidence.json",
    )
    return staged
