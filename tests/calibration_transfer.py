"""Opt-in, isolated repeat of the 50/20 first-layer comparison on other geometry."""

import argparse
import asyncio
import json
import math
import os
from ctypes import c_float
from pathlib import Path
from zipfile import ZipFile

from audit_run import check, check_project
from long_slide import SEAM, STOCK, TRIALS, generate, receipt, verify_release
from parallel import client
from worker import Worker, read, store

from model_to_print_mcp.process import SETTINGS
from model_to_print_mcp.studio_run import load_profiles
from model_to_print_mcp.validation.bends import automatic
from model_to_print_mcp.validation.placement import plate_origins
from model_to_print_mcp.validation.sections import instances
from model_to_print_mcp.validation.toolpaths import layers
from model_to_print_mcp.validation.walls import InterruptedWall, check_turn, verify_walls

CASES = {"slide": TRIALS, "bracket": TRIALS, "thin": {"stock": STOCK}}
ARMS = {"bracket": 3, "thin": 0.72}
PRINT_MM = {
    "rail": [16, 6, 42],
    "carriage": [14, 6.5, 12],
    "bracket": [16, 12, 4],
    "thin": [16, 12, 4],
}
PROFILE = {
    "printer_settings_id": "Bambu Lab P3C 0.4 nozzle",
    "nozzle_diameter": ["0.4"],
    "filament_settings_id": ["Bambu PLA Basic @BBL P3C"],
    "print_settings_id": "0.20mm Standard @BBL P3C",
    "curr_bed_type": "Textured PEI Plate",
    "layer_height": "0.2",
    "initial_layer_print_height": "0.2",
    "only_one_wall_first_layer": "0",
    "wall_generator": "arachne",
    "wall_loops": "2",
}


async def collect(worker, profiles, process):
    root = worker.root
    attempts = root / "state/attempts"
    worker.env["MODEL_TO_PRINT_PROFILES"] = str(profiles)
    store(root / "server.json", worker.config())
    async with client(worker) as session:

        async def call(tool, **args):
            reply = await session.call_tool(tool, args)
            with (root / "calls.jsonl").open("a", encoding="utf8") as log:
                print(json.dumps([tool, args, reply.model_dump(mode="json")]), file=log)
            data = reply.structuredContent
            if not data or (reply.isError and (tool != "export_stl" or "error" not in data)):
                raise RuntimeError(str(reply.content[0]))
            return data

        async def export(job, name, settings):
            store(profiles / "process.json", {**process, **settings})
            before = set(attempts.glob("*"))
            result = await call("export_stl", job_id=job["job_id"], folder=name)
            stages = sorted(p.name for p in set(attempts.glob("*")) - before)
            store(root / f"{name}.json", {"result": result, "stages": stages})
            print(name, stages, "withheld" if "error" in result else "released", flush=True)
            return result

        scene = await call("inspect_scene")
        target = scene["target_id"]
        ids = {o["name"]: o["id"] for o in scene["objects"]}
        for case, trials in CASES.items():
            if case == "slide":
                job = await generate(call, target, 42, 12)
            else:
                key = ids["Bracket" if case == "bracket" else "Thin control"]
                job = await call("check_mesh", target_id=target, part_ids=[key])
                check(job["passed"], "Bracket mesh failed.")
            store(root / f"{case}.json", job)
            for trial, settings in trials.items():
                name = f"{case}-{trial}"
                result = await export(job, name, settings)
                if "error" not in result and not result["studio_project"]["seam_adjusted"]:
                    await export(job, name + "-back", {**settings, SEAM: "back"})


def check_layer(layer):
    # Five layers per mm. Studio writes the difference of float32 Z planes
    # with six significant digits, e.g. 0.199997 at Z 40.6. Keep Z exact.
    top = layer.index / 5
    delta = c_float(top).value - c_float((layer.index - 1) / 5).value
    check(
        layer.top == top and layer.height in (0.2, float(f"{delta:.6g}")),
        f"Unexpected layer height at layer {layer.index}.",
    )


def wall_samples(project, folder, roles, poses):
    """Include every root, even on withheld plates that have no handoff report."""
    plates = read(folder / "result.json")["sliced_plates"]
    with ZipFile(project) as archive:
        [(plate, origin)] = plate_origins(
            archive, folder, plates, True, None, project.stat().st_mtime_ns, folder / "slice.3mf"
        )
        parts = instances(archive, plate, origin)
    check({p.name for p in parts.values()} == roles.keys(), "Different parts.")
    samples = {}
    for part in parts.values():
        role = roles[part.name]
        baseline = poses.setdefault(role, part)
        check(part.matches(baseline) and part.pose == baseline.pose, "Changed mesh or pose.")
        box = next(o["bbox"] for o in plate["objects"] if o["name"] == part.name)
        dims = [box[k] for k in ("width", "depth", "height")]
        check(math.dist(dims, PRINT_MM[role]) < 0.001, "Unexpected print dimensions.")
        samples[role] = {"dimensions_mm": dims, "pose": part.pose, "layers": 0, "breaks": []}

    with (folder / "plate_1.gcode").open(encoding="utf8") as stream:
        # Studio serializes these two project arrays as scalar G-code settings.
        expected = {
            f"; nozzle_diameter = {PROFILE['nozzle_diameter'][0]}",
            f"; filament_settings_id = {json.dumps(PROFILE['filament_settings_id'][0])}",
        }
        check(
            not expected.difference(line.strip() for line in stream),
            "Different material or nozzle.",
        )
        stream.seek(0)
        for layer in layers(stream, parts):
            check_layer(layer)
            for label, part in parts.items():
                if layer.middle >= part.height:
                    continue
                role = roles[part.name]
                sample = samples[role]
                sample["layers"] += 1
                loops = list(part.section(layer.middle))
                roots = [b for loop in loops for b in automatic(loop, 0.4)]
                if role in ARMS:
                    corner = part.xy((ARMS[role], ARMS[role]))
                    check(len(roots) == 1 and abs(roots[0].corner - corner) < 0.001, "Wrong L.")
                else:
                    check(len(roots) == 2, "Missing slide root.")
                runs = [(k, [complex(*p) for p in points]) for k, points in layer.runs[label]]
                results = []
                for i, bend in enumerate(sorted(roots, key=lambda b: b.corner.real)):
                    reason, interrupted = check_turn(bend, runs, layer, label, 0.4, loops)
                    if reason:
                        check(interrupted, f"Unverified bend: {reason}")
                        sample["breaks"].append([layer.index, i, reason])
                    results.append(reason or "verified")
                if layer.index == 1:
                    sample["first"] = results
    for role, sample in samples.items():
        check(sample["layers"] == round(PRINT_MM[role][2] / 0.2), "Incomplete wall coverage.")
    return samples


def check_release(project, folder, result, job, retry, case):
    with ZipFile(project) as archive:
        check(
            json.loads(archive.read(SETTINGS)) == read(folder / "project.json"),
            "Different editable settings.",
        )
    if case == "slide":
        verify_release(project, folder, result, job, False, retry)
        return
    check_project(project, folder, result, {})
    info = result["studio_project"]
    [report] = info["wall_bends"]
    [item] = result["files"]
    check(
        result["review"] == job["review"]
        and [item["id"]] == job["review"]["export_ids"]
        and info["seam_adjusted"] is retry
        and not info["reference_cross_check"]
        and item["orientation"]["build_axis"] == "Z"
        and report["minimum_confirmed_walls"] == 2
        and report["automatic_checks"] == report["layers"] == 20,
        "Incomplete bracket verification.",
    )


def audit_export(root, name, case, job, settings, poses, pending):
    trial = read(root / f"{name}.json")
    result = trial["result"]
    evidence = result["evidence"]
    review = job["review"]
    check(
        evidence["check"] == "export"
        and evidence["job_id"] == job["job_id"]
        and evidence["revision"] == review["revision"]
        and evidence["target_id"] == review["target_id"],
        "Wrong export revision.",
    )
    roles = {f"part-{key}.stl": part["role"] or case for key, part in job["parts"].items()}
    expected = {"rail", "carriage"} if case == "slide" else {case}
    check(len(roles) == len(expected) and set(roles.values()) == expected, "Different roles.")
    batch = root / "exports" / name
    released = "error" not in result
    check(released == batch.exists(), "Unexpected batch release or missing files.")
    stages = trial["stages"]
    retry = len(stages) == 3
    check(len(stages) == 2 or (retry and settings[SEAM] == "aligned"), "Unexpected retry.")
    check(released or retry or settings[SEAM] == "back", "Missing rear retry.")
    rows = []
    for index, stage in enumerate(stages):
        folder = root / "state/attempts" / stage
        pending.remove(folder)
        actual = {**settings, SEAM: "back"} if index == 2 else settings
        scalars = {k: v for k, v in PROFILE.items() if isinstance(v, str)}
        data = receipt(folder, evidence, {**scalars, **actual})
        saved = read(folder / "project.json")
        check(all(saved[k] == v for k, v in PROFILE.items()), "Different Studio setup.")
        passed = index == 0 or (released and index == len(stages) - 1)
        check(
            data["stage"] == ("draft", "reopen", "rear")[index]
            and data["stage_outcome"] == ("passed" if passed else "failed"),
            "Unexpected slice stage or outcome.",
        )
        if index == 0:
            draft = folder / "draft.3mf"
            continue
        if passed:
            project = batch / f"{name}.3mf"
            check_release(project, folder, result, job, retry, case)
        else:
            # Failed editable copies are discarded. Use only the draft's geometry.
            project = draft
            try:
                verify_walls(project, folder, require_archive=True)
            except InterruptedWall as exc:
                if index == len(stages) - 1:
                    check(str(exc) == result["error"], "Different final refusal.")
            else:
                raise ValueError("Could not reproduce the wall interruption.")
        walls = wall_samples(project, folder, roles, poses)
        check(passed == (not any(w["breaks"] for w in walls.values())), "Wall result mismatch.")
        rows.append({"stage": stage, "settings": actual, "passed": passed, "walls": walls})
    return rows


def check_pair(case, settings, rows):
    check(
        [r["settings"] for r in rows] == [settings, {**settings, SEAM: "back"}],
        "Missing matched seam comparison.",
    )
    if case == "thin":
        # The aligned seam cuts the outer path on layer one. At the rear even
        # that first layer shows the missing backing path seen on layers 2–20.
        for row, first in zip(rows, ("outer", "inner"), strict=True):
            reasons = [f"missing continuous {first} wall"] + ["missing continuous inner wall"] * 19
            walls = row["walls"]["thin"]
            check(
                not row["passed"]
                and walls["first"] == reasons[:1]
                and walls["breaks"] == [[i, 0, reason] for i, reason in enumerate(reasons, 1)],
                "Expected a withheld thin control with interruptions on all 20 layers.",
            )


def audit(root):
    check(read(root / "closed.json") == {"exit": 0, "unchanged": True}, "Fixture changed.")
    pending = set((root / "state/attempts").iterdir())
    results = {"profile": PROFILE, "cases": {}}
    for case, trials in CASES.items():
        poses = {}
        job = read(root / f"{case}.json")
        study = {"job_id": job["job_id"], "revision": job["review"]["revision"], "trials": {}}
        results["cases"][case] = study
        for trial, settings in trials.items():
            name = f"{case}-{trial}"
            rows = audit_export(root, name, case, job, settings, poses, pending)
            if (root / f"{name}-back.json").exists():
                back = {**settings, SEAM: "back"}
                rows.extend(audit_export(root, name + "-back", case, job, back, poses, pending))
            check_pair(case, settings, rows)
            study["trials"][trial] = rows
    check(not pending, "Unmatched Studio attempts.")
    store(root / "results.json", results)


def run(root):
    if root.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Keep profiles and evidence outside the checkout.")
    if os.name != "nt" or not os.environ.get("MODEL_TO_PRINT_STUDIO"):
        raise ValueError("Use the configured Windows background runner with Studio.")
    with Worker(root).running() as worker:
        profiles = root / "profiles"
        profiles.mkdir()
        inputs = load_profiles(Path(os.environ["MODEL_TO_PRINT_PROFILES"]), profiles)
        process = inputs["process"]
        check(
            inputs["machine"]["name"] == PROFILE["printer_settings_id"]
            and inputs["machine"]["nozzle_diameter"] == PROFILE["nozzle_diameter"]
            and [inputs["filament"]["name"]] == PROFILE["filament_settings_id"]
            and process["name"] == PROFILE["print_settings_id"]
            and process["curr_bed_type"] == PROFILE["curr_bed_type"]
            and process["layer_height"] == "0.2"
            and STOCK.items() <= process.items(),
            "Expected the original resolved P3C profiles.",
        )
        asyncio.run(collect(worker, profiles, process))
    audit(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Fresh private folder outside the checkout")
    run(parser.parse_args().folder.resolve())
