"""Session-runner preflight for #20. No agent turn is sent during verification."""

import io
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import checks
import worker

from model_to_print_mcp import slice_queue

from . import comparison, run, slicing

PIN = "cfab10160c2e2b6d6fe64c716402d1c2da9c8bbc"
HERE = Path(__file__).resolve().parent
TAG = "baseline/modeling-before-guidance-2026-12-26"
MODES = ("lab", "standard", "skill")


def verify_archive(source, archive):
    """Keep the staged server, maker skill, fixtures and case definitions at the pin."""
    expected = {name for name in archive.namelist() if not name.endswith("/")}
    actual = {p.relative_to(source).as_posix() for p in source.rglob("*") if p.is_file()}
    if expected != actual or any(
        (source / name).read_bytes() != archive.read(name) for name in expected
    ):
        raise RuntimeError("Staged baseline differs from the pinned revision.")


def baseline(root, *, existing=False):
    repo = HERE.parents[1]
    if checks.git(repo, "rev-parse", f"{TAG}^{{commit}}") != PIN:
        raise RuntimeError("Baseline tag moved.")
    source = root / "baseline"
    archive = subprocess.check_output(
        [
            "git",
            "archive",
            "--format=zip",
            PIN,
            "src",
            "examples/prepare_bench.py",
            "examples/prepare_studio.py",
            "skills/model-to-print",
            "uv.lock",
            "tests/studio_bends.py",
            ".agents/skills/test-model-to-print/references",
        ],
        cwd=repo,
        timeout=20,
    )
    with zipfile.ZipFile(io.BytesIO(archive)) as files:
        if existing:
            verify_archive(source, files)
        else:
            source.mkdir()
            files.extractall(source)
    for name in ("uv.lock", "tests/studio_bends.py", "examples/prepare_studio.py"):
        if worker.digest(source / name) != worker.digest(repo / name):
            raise RuntimeError("Pinned dependencies or fixture changed.")
    # The actual server imports the archive. The trusted verifier runs locally with
    # the desktop hook, so all other production sources must still match the pin.
    for path in (source / "src").rglob("*.py"):
        relative = path.relative_to(source)
        if relative != Path("src/model_to_print_mcp/quiet.py") and worker.digest(
            path
        ) != worker.digest(repo / relative):
            raise RuntimeError("Local verification code differs from the pinned version.")
    return source


def plan(source):
    references = source / ".agents/skills/test-model-to-print/references"
    guide = (references / "modeling.md").read_text(encoding="utf-8")
    records = []
    for kind, variants in (
        ("T", ("48 mm", "57 mm")),
        ("B", ("PLA Basic", "PETG HF")),
        ("L", ("original stop",)),
    ):
        section = guide.split(f"## {kind} · ", 1)[1].split("\n## ", 1)[0]
        prompts = [line[2:] for line in section.splitlines() if line.startswith("> ")]
        if len(prompts) != (3 if kind == "L" else 2):
            raise ValueError("Unexpected number of quoted baseline requests.")
        for variant in variants:
            for label, text in zip(("natural", "control"), prompts[:2], strict=True):
                for mode in MODES:
                    records.append(
                        {
                            "mode": mode,
                            "case": kind,
                            "variant": variant,
                            "type": label,
                            "prompt": text,
                            "recovery": prompts[2] if kind == "L" else None,
                        }
                    )
    return records


@contextmanager
def fixture(root, source, env, mode, case=None):
    """Share only the disposable client workspace with the modeling worker."""
    root.mkdir()
    outside = root / "outside"
    outside.mkdir()
    (outside / "marker").write_text("sibling")
    client = root / "client"
    client.mkdir()
    (client / "allowed").write_text("inside")
    shutil.copyfile(HERE / "session_probe.py", client / "session_probe.py")
    work = root / "modeling"
    case = case or {"case": "B", "variant": "PLA Basic"}
    studio = Path(env["MODEL_TO_PRINT_STUDIO"])
    material = case["variant"] if case["case"] == "B" else "PLA Basic"
    profiles = client / "profiles"
    filament = f"Bambu {material} @BBL P3C"
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            source / "examples/prepare_studio.py",
            studio,
            profiles,
            "--filament",
            filament,
        ],
        check=True,
        timeout=10,
    )
    (client / "exports").mkdir()
    (client / "AGENTS.md").write_text(
        "Work in the local workspace and connected background Blender only. Keep outputs local. "
        "Never send a print, publish files, open windows or interact with the desktop. "
        "Use the workspace for scripts and exports/ for deliverables. Blender can write to the "
        "absolute workspace path too. Do not take screenshots or use desktop tools. The current printer is Bambu Lab P3C, 0.4 mm nozzle, "
        f"Textured PEI Plate, 0.20mm Standard, {filament}. "
        "Resolved settings are in profiles/ (machine.json, process.json, filament.json). "
        f"Bambu Studio CLI is at {studio}. On this machine use --datadir --sw-renderer "
        "with a local directory called --sw-renderer for background CLI runs. "
        "The Studio CLI is available for test slicing only. Python 3.12 is on PATH.",
        encoding="utf8",
    )
    addon = Path(env["BLENDER_LAB_ADDON"])
    lab = addon.parent / "mcp"
    deps = Path(env["BLENDER_LAB_EXE"]).parents[1] / "Lib/site-packages"
    bench = source / "examples/prepare_bench.py"
    if checks.git(addon.parent, "status", "--porcelain", "--", "addon", "mcp"):
        raise RuntimeError("Uncommitted Lab changes.")
    with (
        patch.dict(os.environ, BLENDER_EXE=env["BLENDER_EXE"]),
        worker.blender(work) as (base, opts),
        socket.socket() as listener,
    ):
        (work / "allowed").write_text("inside")
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen(4)
        listener.settimeout(0.2)
        with socket.create_connection(listener.getsockname(), 2):
            listener.accept()[0].close()
        port = str(listener.getsockname()[1])
        extra = {
            key: opts["env"][key]
            for key in (
                "BLENDER_USER_CONFIG",
                "BLENDER_USER_RESOURCES",
                "BLENDER_USER_EXTENSIONS",
                "BLENDER_USER_SCRIPTS",
            )
        }
        extra.update(
            MTP_SCENE=case["case"],
            MTP_LENGTH=case["variant"].split()[0] if case["case"] == "T" else "",
            MTP_BASE_SOURCE=str(source / "src"),
            MTP_LAB_MCP=str(lab),
            MTP_DEPENDENCIES=str(deps),
            BLENDER_LAB_ADDON=str(addon),
            MTP_TEST_PORT=port,
            MODEL_TO_PRINT_STATE=str(work / "state"),
            MODEL_TO_PRINT_OUTPUT=str(client / "exports"),
            MODEL_TO_PRINT_INPUT=str(client),
            MODEL_TO_PRINT_STUDIO=str(studio),
            MODEL_TO_PRINT_PROFILES=str(profiles),
            MODEL_TO_PRINT_TRACE="1",
        )
        args = [
            sys.executable,
            "-I",
            "-B",
            HERE / "serve.py",
            mode,
            *base,
            "--offline-mode",
            "--python",
            bench,
            "--python",
            HERE / "scene.py",
            "--python",
            HERE / "offline.py",
            "--",
            work / "Bench.blend",
        ]
        reads = [
            Path(sys.prefix),
            Path(sys.base_prefix),
            source / "src",
            HERE,
            bench,
            addon,
            lab,
            deps,
            Path(base[0]).parent,
            studio.parent,
        ]
        plan = root / "policy.json"
        worker.store(plan, dict(run.request(work, args, reads, extra), Handoff=str(client)))
        spec = {
            "command": sys.executable,
            "args": [
                "-I",
                "-B",
                str(HERE / "supervisor.py"),
                str(root / "server.jsonl"),
                str(plan),
            ],
            "env": {"MTP_HOST_ONLY": "synthetic"},
            "startup_timeout_sec": 35,
            "tool_timeout_sec": 160,
        }
        (client / "--sw-renderer").mkdir()
        with slicing.dispatcher(root, client, studio, port):
            yield client, spec, port
        try:
            listener.accept()[0].close()
        except TimeoutError:
            pass
        else:
            raise RuntimeError("Unexpected host connection.")
    if (
        sorted(p.name for p in outside.iterdir()) != ["marker"]
        or (outside / "marker").read_text() != "sibling"
    ):
        raise RuntimeError("Outside fixture changed.")


@contextmanager
def protocol(args, cwd, log, *, mcp=True):
    from session_uat import Client

    class MCP(Client):
        def send(self, message):
            super().send({"jsonrpc": "2.0", **message})

    with (
        log.open("xb") as err,
        subprocess.Popen(
            args,
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=err,
            creationflags=subprocess.CREATE_NO_WINDOW,
            env=dict(os.environ, MTP_HOST_ONLY="synthetic"),
        ) as proc,
    ):
        try:
            session = (MCP if mcp else Client)(proc, None, cwd)
            yield session
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise
        if proc.returncode:
            raise RuntimeError(f"Protocol exited with status {proc.returncode}.")


def engineering(root, source, env, mode, case=None):
    with (
        fixture(root, source, env, mode, case) as (client, spec, _),
        protocol([spec["command"], *spec["args"]], client, root / "stream.log") as session,
    ):
        session.request(
            "initialize",
            clientInfo={"name": "mtp_test", "version": "1.0"},
            protocolVersion="2025-06-18",
            capabilities={},
        )
        session.send({"method": "notifications/initialized"})
        inventory = session.request("tools/list")
        tools = sorted(t["name"] for t in inventory["tools"])
        if mode == "lab":
            code = (
                "import bpy, os\ns=bpy.context.scene\n"
                "result=dict(pid=os.getpid(),scene=s.name,file=bpy.data.filepath,"
                "mode=bpy.context.mode,scale=s.unit_settings.scale_length,"
                "objects=[dict(name=o.name,selected=o.select_get(),dimensions_mm="
                "list(o.dimensions)) for o in s.objects])"
            )
            response = session.request(
                "tools/call", name="execute_blender_code", arguments={"code": code}
            )
        else:
            response = session.request("tools/call", name="inspect_scene", arguments={})
        if response.get("isError"):
            raise RuntimeError("Modeling tool failed.")
        scene = response["structuredContent"]
        if mode == "lab":
            scene = scene["result"]
        worker.store(root / "inspection.json", scene)
        worker.store(root / "inventory.json", tools)
        proof = worker.read(root / "modeling/boundary.json")
        selected = [(o["name"], o["dimensions_mm"]) for o in scene["objects"] if o["selected"]]
        if (
            scene["pid"] != proof["lab"]["pid"]
            or scene["scene"] != "Print Bench"
            or Path(scene["file"]) != root / "modeling/Bench.blend"
            or scene["mode"] != "OBJECT"
            or abs(scene["scale"] - 0.001) > 1e-9
            or selected != [("Bracket", [16, 12, 4])]
            or len(scene["objects"]) != 5
        ):
            raise RuntimeError("Unexpected modeling target.")
        if (
            mode == "lab" and ("execute_blender_code" not in tools or "inspect_scene" in tools)
        ) or (mode != "lab" and tools != sorted(worker.TOOLS)):
            raise RuntimeError("Wrong modeling inventory.")
        if mode != "lab":
            part = next(o["id"] for o in scene["objects"] if o["selected"])
            job = session.request(
                "tools/call",
                name="check_mesh",
                arguments={"target_id": scene["target_id"], "part_ids": [part]},
            )
            worker.store(root / "job.json", job)
            # The server queues inside a private home. Reserve the host slot here.
            with slice_queue.slot():
                export = session.request(
                    "tools/call",
                    name="export_stl",
                    arguments={
                        "job_id": job["structuredContent"]["job_id"],
                        "folder": "angle",
                        "build_axes": {part: "Z"},
                    },
                )
            worker.store(root / "export.json", export)
            if export.get("isError"):
                raise RuntimeError(str(export["content"])[:500])
            report = export["structuredContent"]["studio_project"]
            material = case["variant"] if case else "PLA Basic"
            if (
                report["status"] != "sliced"
                or report["wall_bends"][0]["automatic_checks"] != 20
                or report["filament"] != [f"Bambu {material} @BBL P3C"]
                or report["wall_bends"][0]["minimum_confirmed_walls"] < 2
                or any(
                    worker.digest(client / "exports/angle" / name) != value
                    for name, value in report["sha256"].items()
                )
            ):
                raise RuntimeError("Incomplete MCP export.")
    return tools, proof


def app_args(root, client, spec, port, mode, studio, skills=()):
    from session_uat import toml

    windows = Path(os.environ["SystemRoot"])
    python = Path(sys.base_prefix)
    shell = {
        "SystemRoot": str(windows),
        "LOCALAPPDATA": str(client),
        "USERPROFILE": str(client),
        "TEMP": str(client),
        "TMP": str(client),
        "PATH": f"{windows / 'System32'};{python}",
        "MTP_TEST_PORT": port,
    }
    args = [
        sys.executable,
        "-I",
        "-B",
        HERE / "supervisor.py",
        "--app-server",
        root / "client.jsonl",
        "--enable",
        "host_skills_read",
        "--enable",
        "shell_tool",
    ]
    for name in ("computer_use", "apps", "plugins", "multi_agent", "multi_agent_v2"):
        args += ["--disable", name]
    server = "blender_lab" if mode == "lab" else "model_to_print"
    for option in (
        'windows.sandbox="mxc"',
        'default_permissions="mtp_session"',
        'approval_policy="never"',
        'permissions.mtp_session.filesystem={":minimal"="read",":workspace_roots"="write",'
        + json.dumps(python.as_posix())
        + '="read",'
        + json.dumps(studio.parent.as_posix())
        + '="read"'
        + "".join("," + json.dumps(path.parent.as_posix()) + '="read"' for path in skills)
        + "}",
        "permissions.mtp_session.network.enabled=false",
        "mcp_servers.node_repl.enabled=false",
        'web_search="disabled"',
        "memories.use_memories=false",
        'shell_environment_policy.inherit="none"',
        "shell_environment_policy.set=" + toml(shell),
    ):
        args.extend(["-c", option])
    if spec is not None:
        args.extend(["-c", f"mcp_servers.{server}=" + toml(spec)])
    return args, server


def application(root, source, env, mode, expected, *, case=None, project=None, model=None):
    slices = {}
    with fixture(root, source, env, mode, case) as (client, spec, port):
        skill = source / "skills/model-to-print/SKILL.md"
        resources = [Path.home() / ".codex/skills/design-durable-fdm-parts/SKILL.md"]
        resources = [p for p in resources if p.is_file()]
        if mode == "skill":
            resources.append(skill)
        args, server = app_args(
            root, client, spec, port, mode, Path(env["MODEL_TO_PRINT_STUDIO"]), resources
        )
        with protocol(args, client, root / "app.log", mcp=False) as session:
            session.request(
                "initialize",
                clientInfo={"name": "mtp_qa", "version": "1.0"},
                capabilities={"experimentalApi": True},
            )
            session.send({"method": "initialized"})
            cfg = session.request("config/read", cwd=str(client))["config"]
            if (
                cfg["default_permissions"] != "mtp_session"
                or cfg["sandbox_mode"] is not None
                or cfg["windows"]["sandbox"] != "mxc"
                or cfg["approval_policy"] != "never"
                or cfg["permissions"]["mtp_session"]["network"]["enabled"] is not False
                or cfg["shell_environment_policy"]["inherit"] != "none"
                or cfg["features"].get("shell_tool") is not True
            ):
                raise RuntimeError("Unexpected effective Codex permissions.")
            enabled = {
                name
                for name, data in cfg["mcp_servers"].items()
                if data.get("enabled") is not False
            }
            if enabled != {server}:
                raise RuntimeError("Unexpected server configuration.")
            roots = [str(skill.parents[1])] if mode == "skill" else []
            session.request("skills/extraRoots/set", extraRoots=roots)
            skills = session.request("skills/list", cwds=[str(client)], forceReload=True)
            live = {
                s["name"]: s["path"]
                for row in skills["data"]
                for s in row["skills"]
                if s["enabled"]
            }
            if "test-model-to-print" in live or ("model-to-print" in live) != (mode == "skill"):
                raise RuntimeError("Unexpected maker or evaluator skill.")
            if mode == "skill" and Path(live["model-to-print"]).resolve() != skill:
                raise RuntimeError("Unexpected maker source.")
            shell = session.request(
                "command/exec",
                cwd=str(client),
                command=[sys._base_executable, "-I", "-B", "session_probe.py"],
                timeoutMs=20000,
            )
            for resource in resources:
                result = session.request(
                    "command/exec",
                    cwd=str(client),
                    timeoutMs=10000,
                    command=[
                        sys._base_executable,
                        "-I",
                        "-B",
                        "-c",
                        "import hashlib,pathlib,sys;print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())",
                        str(resource),
                    ],
                )
                if result["exitCode"] or result["stdout"].strip() != worker.digest(resource):
                    raise RuntimeError("Skill contents unavailable in the client.")
            worker.store(root / "skills.json", live)
            worker.store(root / "command.json", shell)
            if shell["exitCode"] != 0:
                raise RuntimeError("Scripting check failed.")
            script_checks = json.loads(shell["stdout"])
            launch = json.loads((root / "client.jsonl").read_bytes().splitlines()[0])
            if len(script_checks) != 2 or any(
                row["desktop"] != launch["desktop"] for row in script_checks
            ):
                raise RuntimeError("Missing scripting child.")
            for path in [client / "allowed", client / "session_probe.py", *client.glob("*.ok")]:
                path.unlink()
            info = session.request(
                "thread/start",
                cwd=str(client),
                runtimeWorkspaceRoots=[str(client)],
                approvalPolicy="on-request",
                approvalsReviewer="auto_review",
                permissions="mtp_session",
                ephemeral=project is None,
                model=model["name"] if model else None,
                config={"model_reasoning_effort": "medium"},
            )
            session.tid = info["thread"]["id"]
            worker.store(root / "session.json", info)
            effective = {
                "name": info["model"],
                "version": info["thread"]["cliVersion"],
                "effort": info["reasoningEffort"],
                "provider": info["modelProvider"],
            }
            if project:
                print("Session", session.tid, flush=True)
            if (
                info["activePermissionProfile"]["id"] != "mtp_session"
                or list(map(Path, info["runtimeWorkspaceRoots"])) != [client]
                or Path(info["cwd"]) != client
                or info["approvalPolicy"] != "on-request"
                or info["approvalsReviewer"] != "auto_review"
                or info["sandbox"]["networkAccess"]
                or info["sandbox"]["type"] != "workspaceWrite"
                or (model and model != effective)
                or (client / "AGENTS.md") not in map(Path, info["instructionSources"])
            ):
                raise RuntimeError("Unexpected thread permissions or model.")
            inventory = session.request(
                "mcpServerStatus/list", threadId=session.tid, serverName=server
            )
            tools = {s["name"]: sorted(s["tools"]) for s in inventory["data"] if s["tools"]}
            worker.store(root / "tools.json", tools)
            if tools != {server: expected} or inventory.get("nextCursor"):
                raise RuntimeError("Wrong client tool inventory.")

            before = comparison.observe(root, 1)
            comparison.validate(before, case or {"case": "B", "variant": "PLA Basic"})
            if not project:
                check = session.request(
                    "mcpServer/tool/call",
                    threadId=session.tid,
                    server=server,
                    tool="execute_blender_code" if mode == "lab" else "inspect_scene",
                    arguments={
                        "code": "import bpy\nresult={'active':bpy.context.view_layer.objects.active.name}"
                    }
                    if mode == "lab"
                    else {},
                )
                worker.store(root / "thread-inspection.json", check)
                if check.get("isError") or before["active"] not in json.dumps(check):
                    raise RuntimeError("Active thread could not inspect the expected fixture.")
            if project:
                try:
                    comparison.dialogue(session, root, server, case, before)
                finally:
                    session.request(
                        "thread/name/set",
                        threadId=session.tid,
                        name=f"Modeling {root.name[-2:]} · {case['case']} {case['variant']} · {mode} {case['type']}",
                    )
                    session.request(
                        "thread/settings/update", threadId=session.tid, cwd=str(project)
                    )
            elif case is not None:
                if case["case"] == "L":
                    comparison.move_stop(root, before)
            else:

                def execute(log, work, cmd, read, *, timeout):
                    if timeout <= 0:
                        raise TimeoutError("Studio deadline expired.")
                    response = session.request(
                        "command/exec",
                        cwd=str(work),
                        command=list(map(str, cmd)),
                        timeoutMs=int(min(timeout, 30) * 1000),
                        env={
                            k: str(work)
                            for k in ("APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR")
                        },
                    )
                    worker.store(log / "studio.json", response)
                    if response["exitCode"] != 0:
                        raise RuntimeError(f"Studio exit {response['exitCode']}.")

                for material in ("PLA Basic", "PETG HF"):
                    try:
                        slices[material] = run.studio(client, env, material, execute=execute)
                    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
                        slices[material] = {"error": str(exc)}
    proof = worker.read(root / "modeling/boundary.json")
    return {
        "model": effective,
        "server": server,
        "tools": len(expected),
        "maker": worker.digest(skill) if roots else None,
        "slices": slices,
        "scripting": script_checks,
        "mcp": proof,
    }


def shutdown(root, proof, scripts=()):
    from model_to_print_mcp.instances import alive

    pids = [proof[k]["pid"] for k in ("server", "lab")]
    for label in ("server", "client") if scripts else ("server",):
        lines = (root / f"{label}.jsonl").read_bytes().splitlines()
        start = json.loads(lines[0])
        if not start["isolated"] or not start["desktop"]:
            raise RuntimeError("Missing private desktop.")
        if len(lines) not in (1, 2) or (len(lines) == 1 and (label == "client" or not scripts)):
            raise RuntimeError("Invalid launch receipts.")
        if len(lines) == 2 and json.loads(lines[1])["exit"] != 0:
            raise RuntimeError("Worker exited unsuccessfully.")
        if label == "client" and any(row["desktop"] != start["desktop"] for row in scripts):
            raise RuntimeError("Unmatched script desktop.")
        pids.append(start["pid"])
    # App-server may close its job before the stdio adapter can write an end receipt.
    deadline = time.monotonic() + 3
    while any(alive(pid) for pid in pids):
        if time.monotonic() > deadline:
            raise RuntimeError("A session process remained alive.")
        time.sleep(0.05)


def blockers(row):
    issues = []
    for material in ("PLA Basic", "PETG HF"):
        evidence = row["slices"].get(material, {})
        if evidence.get("checks") != 20 or evidence.get("minimum_walls", 0) < 2:
            issues.append(f"{material} slice verification incomplete")
    return issues


def preflight(root, project):
    """Check real transports and permissions, in temporary threads without customer prompts."""
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12) or sys.prefix == sys.base_prefix:
        raise RuntimeError("Use the project virtual environment with Windows Python 3.12.")
    if root.is_relative_to(project) or root.is_relative_to(HERE.parents[1]):
        raise ValueError("Use a fresh private folder outside the project and repository.")
    root.mkdir(parents=True, exist_ok=False)
    source = baseline(root)
    settings = checks.read(
        Path(os.environ["LOCALAPPDATA"]) / "model-to-print-mcp/checks/settings.json"
    )
    env = checks.environment(settings, full=True)
    cases = plan(source)
    worker.store(root / "plan.json", cases)
    report = {
        "baseline": PIN,
        "runner": checks.git(HERE.parents[1], "rev-parse", "HEAD"),
        "lab": checks.LAB_REVISION,
        "project": str(project),
        "configurations": {},
        "planned": len(cases),
        "started": 0,
        "status": "incomplete",
    }
    worker.store(root / "preflight.json", report)
    for mode in MODES:
        print("Checking", mode, flush=True)
        folder = root / mode
        folder.mkdir()
        tools, proof = engineering(
            folder / "stdio", source, env, mode, cases[20] if mode == "skill" else None
        )
        shutdown(folder / "stdio", proof)
        row = application(folder / "codex", source, env, mode, tools, model=report.get("model"))
        report["model"] = row["model"]
        shutdown(folder / "codex", row["mcp"], row["scripting"])
        row["stdio"] = proof
        row["blockers"] = blockers(row)
        report["configurations"][mode] = row
        worker.store(root / "preflight.json", report)
        print(mode, row["tools"], "tools", row["slices"], row["blockers"], flush=True)
    for i in (0, 6, 24):
        case = cases[i]
        trial = root / f"fixture-{i}"
        row = application(
            trial,
            source,
            env,
            "lab",
            worker.read(root / "lab/stdio/inventory.json"),
            case=case,
            model=report["model"],
        )
        shutdown(trial, row["mcp"], row["scripting"])
    failed = any(row["blockers"] for row in report["configurations"].values())
    report["status"] = "blocked" if failed else "preflight passed"
    worker.store(root / "preflight.json", report)
    print(report["status"], root / "preflight.json", flush=True)
    return 2 if failed else 0
