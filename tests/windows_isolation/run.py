"""Opt-in Windows isolation checks. No agent sessions or access to live Lab instances."""

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
import checks
import worker


def request(work, args, read, extra=None):
    env = {
        "SystemRoot": os.environ["SystemRoot"],
        "WINDIR": os.environ["SystemRoot"],
        "PATH": str(Path(os.environ["SystemRoot"]) / "System32"),
        "APPDATA": str(work),
        "LOCALAPPDATA": str(work),
        "USERPROFILE": str(work),
        "TEMP": str(work / "temp"),
        "TMP": str(work / "temp"),
        **(extra or {}),
    }
    return {
        "Work": str(work),
        "Read": [str(p.resolve(strict=True)) for p in read],
        "Command": subprocess.list2cmdline([str(x) for x in args]),
        "Env": env,
    }


def launch(root, work, args, read, extra=None, *, timeout=48):
    if timeout <= 0:
        raise TimeoutError("No launch time remaining.")
    plan = request(work, args, read, extra)
    log = root / f"{work.name}.jsonl"
    with (root / f"{work.name}.log").open("xb") as stream:
        proc = subprocess.run(
            [sys.executable, "-I", "-B", HERE / "supervisor.py", log],
            env=dict(os.environ, MTP_HOST_ONLY="synthetic"),
            input=json.dumps(plan).encode(),
            stdout=stream,
            stderr=subprocess.STDOUT,
            timeout=min(48, timeout),
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    if proc.returncode:
        raise RuntimeError(f"{work.name} supervisor exit {proc.returncode}. See {root}.")
    start, end = map(json.loads, log.read_bytes().splitlines())
    if not start["isolated"] or not start["desktop"] or end["exit"] != 0:
        raise RuntimeError("Invalid supervisor receipt.")


def modeling(root, env):
    work = root / "modeling"
    outside = root / "outside"
    outside.mkdir()
    marker = outside / "marker"
    marker.write_text("sibling")
    addon = Path(env["BLENDER_LAB_ADDON"])
    if checks.git(addon.parent, "status", "--porcelain", "--", "addon", "mcp"):
        raise RuntimeError("Expected an unmodified pinned Lab add-on.")
    with (
        patch.dict(os.environ, BLENDER_EXE=env["BLENDER_EXE"]),
        worker.blender(work) as (base, opts),
        socket.socket() as listener,
    ):
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen(4)
        listener.settimeout(0.2)
        with socket.create_connection(listener.getsockname(), 2):
            listener.accept()[0].close()
        (work / "allowed").write_text("inside")
        extra = {
            k: opts["env"][k]
            for k in (
                "BLENDER_USER_CONFIG",
                "BLENDER_USER_RESOURCES",
                "BLENDER_USER_EXTENSIONS",
                "BLENDER_USER_SCRIPTS",
            )
        }
        lab_mcp = addon.parent / "mcp"
        deps = Path(env["BLENDER_LAB_EXE"]).parents[1] / "Lib/site-packages"
        extra.update(
            MTP_LAB_MCP=str(lab_mcp),
            MTP_DEPENDENCIES=str(deps),
            BLENDER_LAB_ADDON=str(addon),
            MTP_TEST_PORT=str(listener.getsockname()[1]),
        )
        bench = REPO / "examples/prepare_bench.py"
        args = [
            sys.executable,
            "-I",
            "-B",
            HERE / "client.py",
            *base,
            "--offline-mode",
            "--python",
            bench,
            "--python",
            HERE / "offline.py",
            "--",
            work / "Bench.blend",
        ]
        launch(
            root,
            work,
            args,
            [
                Path(sys.prefix),
                Path(sys.base_prefix),
                REPO / "src",
                HERE,
                bench,
                addon,
                lab_mcp,
                deps,
                Path(base[0]).parent,
            ],
            extra,
        )
        try:
            listener.accept()[0].close()
        except TimeoutError:
            pass
        else:
            raise RuntimeError("Unexpected connection to host listener.")
    if list(outside.iterdir()) != [marker] or marker.read_text() != "sibling":
        raise RuntimeError("Outside fixture changed.")
    return verify_receipts(work, worker.read(work / "checks.json"))


def verify_receipts(work, result):
    from model_to_print_mcp.instances import alive

    if result["tools"] != sorted(worker.TOOLS):
        raise RuntimeError("Unexpected standard tool inventory.")
    for key in ("python", "child", "lab"):
        row = result[key]
        if (
            row["private_desktop"] is not True
            or row["files"] != "pass"
            or row["host_tcp"] != "denied"
        ):
            raise RuntimeError("Incomplete isolation evidence.")
    pids = [result[key]["pid"] for key in ("python", "child", "lab")]
    pids.append(result["cleanup_pid"])
    if (
        any(type(pid) is not int or pid <= 0 for pid in pids)
        or len(set(pids)) != 4
        or any((work / f"{pid}.ok").read_bytes() != b"inside" for pid in pids)
    ):
        raise RuntimeError("Incomplete child receipts.")
    deadline = time.monotonic() + 2
    while any(alive(pid) for pid in pids):
        if time.monotonic() >= deadline:
            raise RuntimeError("A worker process survived the job.")
        time.sleep(0.05)
    result["cleanup"] = "pass"
    return result


def studio(root, env, material, *, execute=launch):
    import studio_bends

    from model_to_print_mcp import studio
    from model_to_print_mcp.validation.orientation import orient

    exe = Path(env["MODEL_TO_PRINT_STUDIO"])
    job = root / material.replace(" ", "-")
    job.mkdir()
    work = job / "scratch"
    batch = work / "batch"
    batch.mkdir(parents=True)
    (work / "temp").mkdir()
    presets = job / "profiles"
    name = f"Bambu {material} @BBL P3C"
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            REPO / "examples/prepare_studio.py",
            exe,
            presets,
            "--filament",
            name,
        ],
        check=True,
        timeout=10,
    )
    extra = {
        "MODEL_TO_PRINT_STUDIO": str(exe),
        "MODEL_TO_PRINT_PROFILES": str(presets),
        "MODEL_TO_PRINT_STATE": str(job / "state"),
    }

    def run_tool(binary, folder, output, args, deadline):
        if binary != exe or folder != work / "studio" or "--slice" not in args:
            raise RuntimeError("Unexpected Studio request.")
        # The wrapper consumes the software-renderer token, but the slicer
        # rejects a standalone flag. Name the private data directory accordingly.
        log = job / output.name
        log.mkdir()
        (work / "--sw-renderer").mkdir(exist_ok=True)
        cmd = [
            exe,
            "--datadir",
            "--sw-renderer",
            "--debug",
            "2",
            "--orient",
            "0",
            "--outputdir",
            output,
            *args,
        ]
        execute(log, work, cmd, [exe.parent], timeout=deadline - time.monotonic())

    path = batch / "part-1.stl"
    part = studio_bends.bracket(path, 3, 0, 0)
    record = dict(orient(path, part, build="Z"), id="1", path=path.name)
    # Replace only the CLI invocation. Keep production queueing and artifact checks.
    with patch.dict(os.environ, extra), patch.object(studio, "run", run_tool):
        result = studio.make_project(batch, "angle", [record], {"1": part})
    (report,) = result["wall_bends"]
    if not (
        result["filament"] == [name]
        and result["status"] == "sliced"
        and result["wall_generator"] == "arachne"
        and result["printer"] == "Bambu Lab P3C 0.4 nozzle"
        and result["process"] == "0.20mm Standard @BBL P3C"
        and result["settings"]["curr_bed_type"] == "Textured PEI Plate"
        and list(map(float, result["settings"]["nozzle_diameter"])) == [0.4]
        and abs(float(result["settings"]["layer_height"]) - 0.2) < 1e-6
        and result["plates"] == 1
        and report["layers"] == report["automatic_checks"] == 20
        and report["minimum_confirmed_walls"] >= 2
        and record["orientation"]["toolpaths_verified"]
    ):
        raise RuntimeError("Expected verified paths through the full 4 mm bend.")
    if any(
        worker.digest(batch / filename) != digest for filename, digest in result["sha256"].items()
    ):
        raise RuntimeError("Saved project or slice changed.")
    worker.store(job / "verified.json", result)
    return {
        "checks": report["automatic_checks"],
        "minimum_walls": report["minimum_confirmed_walls"],
        "seam_adjusted": result["seam_adjusted"],
        "preview_verified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--studio", action="store_true", help="Also test queued Studio CLI")
    args = parser.parse_args()
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12) or sys.prefix == sys.base_prefix:
        raise RuntimeError("Use the locked project virtual environment with Windows Python 3.12.")
    local = Path(os.environ["LOCALAPPDATA"])
    settings = checks.read(local / "model-to-print-mcp/checks/settings.json")
    env = checks.environment(settings, full=True)
    root = Path(tempfile.mkdtemp(prefix="mtp-", dir=local))
    print("Private engineering results", root, flush=True)
    report = {
        "engineering": "incomplete",
        "session_uat": "not run",
        "benchmark_ready": False,
        "lab_commit": checks.LAB_REVISION,
        "head": checks.git(REPO, "rev-parse", "HEAD"),
        "studio": {},
    }
    try:
        report["modeling"] = modeling(root, env)
        print(json.dumps(report["modeling"]), flush=True)
        if args.studio:
            for material in ("PLA Basic", "PETG HF"):
                report["studio"][material] = studio(root, env, material)
                print(material, report["studio"][material], flush=True)
        report["engineering"] = "passed" if args.studio else "modeling only"
    finally:
        worker.store(root / "engineering.json", report)


if __name__ == "__main__":
    main()
