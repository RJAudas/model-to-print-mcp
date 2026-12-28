"""Inspect a local restricted UAT run without opening Blender, Studio or any chat.

Checks supporting evidence only. The evaluator still judges the prompt and reply.
"""

import argparse
import base64
import json
from collections import Counter
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from PIL import Image
from worker import TOOLS, digest, read

from model_to_print_mcp.process import SETTINGS, Coupon
from model_to_print_mcp.validation.coupon import check as check_coupon
from model_to_print_mcp.validation.walls import verify_walls


def check(condition, message):
    if not condition:
        raise ValueError(message)


def files(root):
    return {p.name: digest(p) for p in root.iterdir() if p.is_file() and p.name != "attempt.json"}


def check_handoff(project, attempt, result, settings, reports):
    batch = project.parent
    info = result["studio_project"]
    names = {
        "readme_path": "README.md",
        "scene_index_path": "scene-index.json",
        "wall_evidence_path": "wall-evidence.json",
        "slice_path": f"{batch.name}.gcode.3mf",
    }
    for field, name in names.items():
        check(info[field] == f"{batch.name}/{name}", "Wrong handoff path.")
    readme = (batch / "README.md").read_text(encoding="utf8")
    index = read(batch / "scene-index.json")
    walls = read(batch / "wall-evidence.json")
    revision = result["review"]["revision"]
    check(
        revision in readme
        and index["revision"] == walls["revision"] == revision
        and index["job_id"] == walls["job_id"] == result["job_id"]
        and index["approved_revision"] == result["approved_revision"]
        and index["review_state"] == ("approved" if result["approved_revision"] else "direct"),
        "Handoff revision or approval differs.",
    )
    check(
        index["settings"] == info["settings"]
        and all(settings[key] == value for key, value in index["settings"].items()),
        "Handoff differs from the saved settings.",
    )
    check(walls["wall_bends"] == reports, "Different wall evidence.")
    check(
        {p["file"]: p["plate"] for p in index["parts"]} == {r["part"]: r["plate"] for r in reports},
        "Different plate assignments.",
    )
    hashes = {project.name: digest(project), names["slice_path"]: digest(attempt / "slice.3mf")}
    check(walls["sha256"] == hashes == info["sha256"], "Different project or slice.")
    for field, name in (
        ("editable_project", project.name),
        ("sliced_copy", names["slice_path"]),
        ("wall_evidence", names["wall_evidence_path"]),
    ):
        check(index[field] == name and f"({name})" in readme, "Different handoff links.")
        check(index["sha256"][name] == digest(batch / name), "Handoff hash mismatch.")
    check(digest(batch / names["slice_path"]) == hashes[names["slice_path"]], "Wrong slice.")


def check_project(project, folder, result, request):
    with ZipFile(project) as archive:
        settings = json.loads(archive.read(SETTINGS))
        check(
            not any(n.endswith((".gcode", ".bgcode")) for n in archive.namelist()),
            "Editable output contains G-code.",
        )
    keys = settings["different_settings_to_system"][0].split(";")
    check(
        "wall_generator" in keys and settings["wall_generator"] == "arachne",
        "Missing Arachne override.",
    )
    marks = {f"part-{key}.stl": value for key, value in (request.get("wall_bends") or {}).items()}
    check(
        "enable_support" in keys and settings["enable_support"] == "0",
        "Expected slicer support generation off for Blender.",
    )
    supports = {f"part-{k}.stl": v for k, v in result["review"].get("supports", {}).items()}
    reports = verify_walls(project, folder, marks, require_archive=True, supports=supports)
    info = result["studio_project"]
    check(reports == info["wall_bends"], "Wall reports differ.")
    check_handoff(project, folder, result, settings, reports)
    if info.get("reference_cross_check"):
        # Earlier runs only supported the 0.25 mm reference.
        coupon = Coupon(info.get("reference_gap_mm", 0.25))
        expected = {
            "initial_layer_line_width": "0.4",
            "elefant_foot_compensation": "0.04" if coupon is Coupon.GAP_030 else "0.08",
            "seam_position": "back",
        }
        with (folder / "plate_1.gcode").open(encoding="utf8") as stream:
            config = {line.strip() for line in stream if line.startswith("; ") and " = " in line}
        for key, value in expected.items():
            check(key in keys and settings[key] == value, f"Unverified override for {key}.")
            check(f"; {key} = {value}" in config, f"Unexpected slice value for {key}.")
        check(not check_coupon(folder, coupon=coupon), "Missing reference bend paths.")
    return [{"part": r["part"], "layers": r["layers"], "status": r["status"]} for r in reports]


def audit(root):
    case = read(root / "case.json")
    session = read(root / "session.json")
    target = read(root / "inspection.json")
    check(
        read(root / "closed.json") == {"unchanged": True, "exit": 0}, "Fixture not closed cleanly."
    )
    check(
        read(root / "tools.json") == {"model_to_print": sorted(TOOLS)}, "Unexpected tool inventory."
    )
    check(
        target["background"] and target["pid"] == read(root / "ready.json")["pid"],
        "Target mismatch.",
    )
    attempts = {}
    for folder in sorted((root / "state/attempts").glob("*")):
        data = read(folder / "attempt.json")
        check(data["sha256"] == files(folder), "Changed or missing slice evidence.")
        check(data["source"]["target_id"] == target["target_id"], "Unexpected slice target.")
        if (root / "host.jsonl").exists():
            start, end = map(json.loads, (folder / "launch.jsonl").read_bytes().splitlines())
            check(start["isolated"] and start["start_ns"] <= end["end_ns"], "Incomplete launch.")
            if data["stage_outcome"] == "passed":
                check(end["exit"] == 0, "Successful stage with failed launch.")
        attempts.setdefault(data["source"]["job_id"], []).append((folder, data))
    summary = {
        "session": session["id"],
        "case": case["case"],
        "skill": case["skill"],
        "calls": [],
        "images": 0,
        "projects": {},
        "attempts": sum(map(len, attempts.values())),
    }
    expected = set()
    events = sorted(root.glob("*-input.json"), key=lambda path: path.stat().st_mtime_ns)
    check(events, "No turns.")
    used = set()
    for event in events:
        turn = event.name.removesuffix("-input.json")
        state = read(root / f"{turn}-state.json")
        check(state["scene"]["pid"] == target["pid"], "Fixture changed during turn.")
        kinds = Counter()
        for line in (root / f"{turn}.jsonl").read_bytes().splitlines():
            message = json.loads(line)
            params = message["params"]
            check(params["threadId"] == session["id"], "Transcript belongs to another chat.")
            if message["method"] == "turn/completed":
                check(params["turn"]["status"] == "completed", "Incomplete turn.")
                kinds["done"] += 1
            item = params.get("item", {})
            if not item:
                continue
            kind = item["type"]
            check(
                kind not in {"commandExecution", "fileChange", "dynamicToolCall", "webSearch"},
                "Unexpected execution route.",
            )
            kinds[kind] += 1
            if kind != "mcpToolCall":
                continue
            name = item["tool"]
            check(item["server"] == "model_to_print" and name in TOOLS, "Unexpected tool call.")
            reply = item.get("result") or {}
            result = reply.get("structuredContent") or {}
            args = item["arguments"]
            summary["calls"].append([turn, name, item["status"]])
            for block in reply.get("content", []):
                if block["type"] == "image":
                    with Image.open(
                        BytesIO(base64.b64decode(block["data"], validate=True))
                    ) as image:
                        check(image.format == "PNG", "Invalid diagnostic format.")
                        image.verify()
                    summary["images"] += 1
            if name != "export_stl":
                continue
            job = args["job_id"]
            used.add(job)
            if item["status"] != "completed":
                continue
            check(result["job_id"] == job, "Different export job.")
            check(
                result["approved_revision"] == args.get("approved_revision"), "Different approval."
            )
            info = result["studio_project"]
            if info["status"] == "sliced":
                matched = [
                    (p, a)
                    for p, a in attempts.get(job, [])
                    if a["stage"] in {"reopen", "rear"}
                    and a["stage_outcome"] == "passed"
                    and a["source"]["revision"] == result["review"]["revision"]
                    and a["evidence_id"] == result.get("evidence", {}).get("id")
                ]
                check(len(matched) == 1, "No unique matching final slice.")
                project = root / "exports" / info["path"]
                check(
                    project.resolve().is_relative_to((root / "exports").resolve()),
                    "Invalid project location.",
                )
                summary["projects"][info["path"]] = check_project(
                    project, matched[0][0], result, args
                )
                expected.add(str(project.relative_to(root)))
                for field in (
                    "readme_path",
                    "scene_index_path",
                    "wall_evidence_path",
                    "slice_path",
                ):
                    expected.add(str(Path("exports") / info[field]))
            expected.update(str(Path("exports") / f["path"]) for f in result["files"])
        check(kinds["done"] == 1 and kinds["agentMessage"], "Missing final reply.")
        check(set(state["files"]) == expected, "Unexpected files after turn.")
        check(
            all(
                data["source"]["job_id"] in used
                for group in attempts.values()
                for p, data in group
                if p.name in state["attempts"]
            ),
            "Launch before export request.",
        )
    actual = {
        str(p.relative_to(root)): digest(p) for p in (root / "exports").rglob("*") if p.is_file()
    }
    check(actual == state["files"], "Changed or missing outputs.")
    check(
        {p.name for group in attempts.values() for p, _ in group} == set(state["attempts"]),
        "Missing or unexpected Studio attempt after the final turn.",
    )
    check(set(attempts) <= used, "Slice without an export request.")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(audit(parser.parse_args().folder.resolve()), indent=2))
