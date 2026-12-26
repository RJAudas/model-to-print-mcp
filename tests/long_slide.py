"""Opt-in background export comparison for the generated 50/20 mm dovetail."""

import argparse
import asyncio
import json
import math
import os
from pathlib import Path
from zipfile import ZipFile

from audit_run import check, check_project, files
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from worker import Worker, read, store

from model_to_print_mcp.process import SETTINGS
from model_to_print_mcp.studio_run import load_profiles
from model_to_print_mcp.validation.bends import automatic
from model_to_print_mcp.validation.placement import plate_origins
from model_to_print_mcp.validation.sections import instances
from model_to_print_mcp.validation.toolpaths import layers
from model_to_print_mcp.validation.walls import InterruptedWall, check_turn, verify_walls

WIDTH = "initial_layer_line_width"
COMP = "elefant_foot_compensation"
SEAM = "seam_position"
STOCK = {WIDTH: "0.5", COMP: "0.18", SEAM: "aligned"}
REFERENCE = {WIDTH: "0.4", COMP: "0.08", SEAM: "back"}
TRIALS = {
    "stock": STOCK,
    "width": {**STOCK, WIDTH: "0.4"},
    "compensation": {**STOCK, COMP: "0.08"},
    "both": {**STOCK, WIDTH: "0.4", COMP: "0.08"},
}


async def generate(call, target, rail, carriage):
    pair = await call(
        "create_dovetail_slide",
        target_id=target,
        rail_mm=rail,
        carriage_mm=carriage,
        gap_mm=0.25,
        collection=f"Slide{rail}",
    )
    ids = [pair["rail_id"], pair["carriage_id"]]
    check(pair["gap_mm"] == 0.25, "Changed clearance.")
    mesh = await call("check_mesh", target_id=target, part_ids=ids)
    check(mesh["passed"], "Mesh check failed.")
    for key, dims in zip(ids, ([rail, 16, 6], [carriage, 14, 6.5]), strict=True):
        part = mesh["parts"][key]
        check(math.dist(part["dimensions_mm"], dims) < 0.001, "Changed dimensions.")
        check(part["fingerprint"] == pair["parts"][key]["fingerprint"], "Mesh changed.")
    motion = await call(
        "sample_linear_motion",
        job_id=mesh["job_id"],
        moving=ids[1],
        fixed=[ids[0]],
        axis="X",
        travel_mm=16,
        step_mm=1,
        reverse_mm=0,
    )
    check(
        motion["passed"] and [s["mm"] for s in motion["samples"]] == list(range(17)),
        "Expected 17 clear positions from 0 to +16 mm.",
    )
    return motion


async def collect(worker, profiles, process):
    root = worker.root
    attempts = root / "state/attempts"
    worker.env["MODEL_TO_PRINT_PROFILES"] = str(profiles)
    store(root / "server.json", worker.config())
    params = StdioServerParameters(**worker.config())
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(tool, **args):
            reply = await client.call_tool(tool, args)
            with (root / "calls.jsonl").open("a", encoding="utf8") as log:
                print(json.dumps([tool, args, reply.model_dump(mode="json")]), file=log)
            data = reply.structuredContent
            if not data or (reply.isError and (tool != "export_stl" or "error" not in data)):
                raise RuntimeError(str(reply.content[0]))
            return data

        async def export(name, settings, motion):
            store(profiles / "process.json", {**process, **settings})
            before = set(attempts.glob("*"))
            result = await call("export_stl", job_id=motion["job_id"], folder=name)
            stages = sorted(p.name for p in set(attempts.glob("*")) - before)
            print(name, stages, result.get("error", "released"), flush=True)
            store(root / f"{name}.json", {"result": result, "stages": stages, "settings": settings})
            return result

        target = (await call("inspect_scene"))["target_id"]
        slide = await generate(call, target, 50, 20)
        store(root / "long.json", slide)
        for name, settings in TRIALS.items():
            result = await export(name, settings, slide)
            if "error" not in result and not result["studio_project"]["seam_adjusted"]:
                # A successful first reopen needs a separate matched rear-seam run.
                await export(name + "-back", {**settings, SEAM: "back"}, slide)

        reference = await generate(call, target, 36, 10)
        store(root / "short.json", reference)
        await export("reference", STOCK, reference)


def receipt(folder, evidence, expected):
    data = read(folder / "attempt.json")
    start, end = map(json.loads, (folder / "launch.jsonl").read_bytes().splitlines())
    check(
        data["sha256"] == files(folder)
        and data["evidence_id"] == evidence["id"]
        and data["source"] == {k: evidence[k] for k in ("check", "target_id", "job_id", "revision")}
        and start["isolated"]
        and end["exit"] == 0
        and data["started_ns"] <= start["start_ns"] <= end["end_ns"] <= data["ended_ns"],
        f"Invalid attempt or launch for {folder.name}.",
    )
    settings = read(folder / "project.json")
    expected = dict(expected, wall_generator="arachne", wall_loops="2", layer_height="0.2")
    with (folder / "plate_1.gcode").open(encoding="utf8") as stream:
        config = {line.strip() for line in stream if line.startswith("; ") and " = " in line}
    for key, value in expected.items():
        check(settings[key] == value and f"; {key} = {value}" in config, f"Different {key}.")
    return data


def first_layer(project, folder, poses):
    """A rejected batch has no per-part reports. Probe each root even on those attempts."""
    plates = read(folder / "result.json")["sliced_plates"]
    with ZipFile(project) as archive:
        [(plate, origin)] = plate_origins(
            archive, folder, plates, True, None, project.stat().st_mtime_ns, folder / "slice.3mf"
        )
        parts = instances(archive, plate, origin)
    with (folder / "plate_1.gcode").open(encoding="utf8") as stream:
        layer = next(layers(stream, parts))
    check(layer.index == 1 and layer.top == 0.2, "Expected the first 0.20 mm layer.")
    results = {}
    for label, part in parts.items():
        baseline = poses.setdefault(part.name, part)
        check(part.matches(baseline) and part.pose == baseline.pose, "Changed mesh or pose.")
        loops = list(part.section(layer.middle))
        runs = [(kind, [complex(*p) for p in points]) for kind, points in layer.runs[label]]
        roots = [b for loop in loops for b in automatic(loop, 0.4)]
        check(len(roots) == 2, "Expected two roots.")
        results[part.name] = [
            check_turn(b, runs, layer, label, 0.4, loops)[0] or "verified"
            for b in sorted(roots, key=lambda b: b.corner.real)
        ]
    return results


def verify_release(project, folder, result, motion, reference, retried):
    check_project(project, folder, result, {})
    info = result["studio_project"]
    check(
        result["review"] == motion["review"]
        and [item["id"] for item in result["files"]] == motion["review"]["export_ids"]
        and info["reference_cross_check"] is reference
        and info["seam_adjusted"] is retried,
        "Wrong revision, calibration or seam retry.",
    )
    reports = {r["part"]: r for r in info["wall_bends"]}
    for item in result["files"]:
        part = motion["parts"][item["id"]]
        count = round(part["dimensions_mm"][0] / 0.2)
        pose = item["orientation"]
        report = reports[f"part-{item['id']}.stl"]
        check(
            pose["build_axis"] == "X"
            and pose["print_axes"] == "YZX"
            and pose["toolpaths_verified"]
            and pose["wall_continuity"] == report
            and report["minimum_confirmed_walls"] == 2
            and report["layers"] == count
            and report["automatic_checks"] == 2 * count
            and len(report["locations"]) == 2
            and all(
                p["first_layer"] == 1 and p["last_layer"] == count for p in report["locations"]
            ),
            f"Incomplete coverage on {part['role']}.",
        )


def audit_trial(root, name, poses):
    trial = read(root / f"{name}.json")
    reference = name == "reference"
    motion = read(root / ("short.json" if reference else "long.json"))
    result = trial["result"]
    evidence = result["evidence"]
    review = motion["review"]
    check(
        evidence["job_id"] == motion["job_id"]
        and evidence["revision"] == review["revision"]
        and evidence["target_id"] == review["target_id"],
        "Export did not use the sampled pair.",
    )
    roles = {f"part-{k}.stl": part["role"] for k, part in motion["parts"].items()}
    draft, *stages = [root / "state/attempts" / p for p in trial["stages"]]
    settings = REFERENCE if reference else trial["settings"]
    initial = receipt(draft, evidence, settings)
    check(initial["stage"] == "draft" and initial["stage_outcome"] == "passed", "No draft.")
    retried = len(stages) == 2
    check(len(stages) == 1 or retried and settings[SEAM] == "aligned", "Unexpected stage count.")
    batch = root / "exports" / name
    released = "error" not in result
    check(batch.exists() == released, "Unexpected batch release or missing files.")
    rows = []
    for index, folder in enumerate(stages):
        stage = "rear" if index else "reopen"
        expected = {**settings, SEAM: "back"} if index else settings
        data = receipt(folder, evidence, expected)
        passed = released and folder == stages[-1]
        check(
            data["stage"] == stage and data["stage_outcome"] == ("passed" if passed else "failed"),
            "Unexpected reopen or retry result.",
        )
        if passed:
            project = batch / f"{name}.3mf"
            verify_release(project, folder, result, motion, reference, retried)
            with ZipFile(project) as archive:
                check(
                    json.loads(archive.read(SETTINGS)) == read(folder / "project.json"),
                    "Different editable settings.",
                )
            failure = None
        else:
            # Staging discards refused projects. The traced draft retains their geometry.
            project = draft / "draft.3mf"
            try:
                verify_walls(project, folder, require_archive=True)
            except InterruptedWall as exc:
                failure = str(exc)
            else:
                raise ValueError("Refusal was not a reproducible wall interruption.")
            if folder == stages[-1]:
                check(failure == result["error"], "Different final refusal.")
        first = first_layer(project, folder, poses)
        check(first.keys() == roles.keys(), "Wrong first-layer parts.")
        if passed:
            check(all(v == ["verified", "verified"] for v in first.values()), "Failed first layer.")
        by_role = {roles[k]: v for k, v in first.items()}
        rows.append({"stage": stage, "settings": expected, "first": by_role, "failure": failure})
        print(name, stage, by_role)
    return rows


def audit(root):
    check(read(root / "closed.json") == {"exit": 0, "unchanged": True}, "Fixture changed.")
    poses = {}
    results = {}
    for name, settings in TRIALS.items():
        rows = audit_trial(root, name, poses)
        if (root / f"{name}-back.json").exists():
            rows.extend(audit_trial(root, name + "-back", poses))
        check(
            [r["settings"] for r in rows] == [settings, {**settings, SEAM: "back"}],
            f"Missing matched seam comparison for {name}.",
        )
        results[name] = rows
    results["reference"] = audit_trial(root, "reference", {})
    store(root / "results.json", results)
    for name, wall in (("stock", "outer"), ("width", "inner"), ("compensation", "inner")):
        rear = results[name][-1]
        check(
            rear["stage"] == "rear"
            and rear["failure"]
            and rear["first"]["rail"] == ["verified"] * 2
            and rear["first"]["carriage"] == [f"missing continuous {wall} wall"] * 2,
            f"Expected both carriage {wall} paths interrupted after the {name} retry.",
        )
    check(
        results["stock"][0]["first"]["carriage"] == ["missing continuous outer wall"] * 2,
        "Expected the original aligned first-layer refusal.",
    )
    check(results["both"][-1]["failure"] is None, "No verified long pair.")
    check(results["reference"][-1]["failure"] is None, "Reference failed.")


def run(root):
    if os.name != "nt" or not os.environ.get("MODEL_TO_PRINT_STUDIO"):
        raise ValueError("Use the configured Windows background runner with Studio.")
    with Worker(root).running() as worker:
        profiles = root / "profiles"
        profiles.mkdir()
        inputs = load_profiles(Path(os.environ["MODEL_TO_PRINT_PROFILES"]), profiles)
        process = inputs["process"]
        check(
            inputs["machine"]["name"] == "Bambu Lab P3C 0.4 nozzle"
            and inputs["machine"]["nozzle_diameter"] == ["0.4"]
            and inputs["filament"]["name"] == "Bambu PLA Basic @BBL P3C"
            and process["name"] == "0.20mm Standard @BBL P3C"
            and process["curr_bed_type"] == "Textured PEI Plate"
            and process["layer_height"] == "0.2"
            and STOCK.items() <= process.items(),
            "Expected the original resolved P3C profiles.",
        )
        asyncio.run(collect(worker, profiles, process))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Fresh private run folder outside the checkout")
    root = parser.parse_args().folder.resolve()
    run(root)
    audit(root)
