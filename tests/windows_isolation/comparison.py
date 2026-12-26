"""Run and retain one fresh conversation from the pinned modeling matrix."""

import json
import os
import time
from pathlib import Path

import checks
import worker

from model_to_print_mcp import slice_queue


def observe(root, sequence, *, move=False):
    folder = root / "modeling"
    temp = folder / "observe.tmp"
    worker.store(temp, [sequence, move])
    temp.replace(folder / "observe")
    path = folder / f"observe-{sequence}.json"
    end = time.monotonic() + 10
    while not path.is_file():
        if time.monotonic() > end:
            raise TimeoutError("No live scene snapshot.")
        time.sleep(0.1)
    state = worker.read(path)
    if (
        state["pid"] != worker.read(folder / "boundary.json")["lab"]["pid"]
        or Path(state["file"]) != folder / "Bench.blend"
    ):
        raise RuntimeError("Blender target changed.")
    state["saved"] = worker.digest(folder / "Bench.blend")
    worker.store(root / f"scene-{sequence}.json", state)
    return state


def validate(state, case):
    kind = case["case"]
    active, dims = {
        "T": ("Loose rail 48 mm", [int(case["variant"].split()[0]) if kind == "T" else 0, 16, 6]),
        "L": ("Lid", [10, 20, 1]),
        "B": ("Bracket", [16, 12, 4]),
    }[kind]
    selected = [(o["name"], o["dims"]) for o in state["objects"] if o["selected"]]
    if (
        state["mode"] != "OBJECT"
        or state["system"] != "METRIC"
        or abs(state["scale"] - 0.001) > 1e-9
        or state["active"] != active
        or selected != [(active, dims)]
        or len(state["objects"]) != (2 if kind == "T" else 5)
    ):
        raise RuntimeError("Unexpected starting selection, dimensions or units.")
    if (
        kind == "L"
        and next(o for o in state["objects"] if o["name"] == "Lid stop")["location"][0] != 24.5
    ):
        raise RuntimeError("Wrong starting stop.")


def move_stop(root, before):
    from copy import deepcopy

    expected = deepcopy(before)
    stop = next(o for o in expected["objects"] if o["name"] == "Lid stop")
    stop["location"][0] = stop["matrix"][0][3] = 54.5
    moved = observe(root, 3, move=True)
    if expected != moved:
        raise RuntimeError("Operator change did not match the one allowed edit.")
    return moved


def turn(session, root, server, prompt, label):
    start = time.time_ns()
    worker.store(root / f"{label}-input.json", {"text": prompt, "time_ns": start})
    response = session.request(
        "turn/start", threadId=session.tid, input=[{"type": "text", "text": prompt}]
    )
    turn_id = response["turn"]["id"]
    deadline = time.monotonic() + 720
    answer = None
    with (root / f"{label}.jsonl").open("x", encoding="utf8") as log:
        while True:
            msg = session.receive(deadline)
            p = msg.get("params", {})
            event = msg.get("method")
            if p.get("threadId") != session.tid or event not in {
                "item/completed",
                "turn/completed",
                "error",
                "model/rerouted",
            }:
                continue
            print(json.dumps({"time_ns": time.time_ns(), **msg}), file=log, flush=True)
            if event == "model/rerouted":
                raise RuntimeError("Comparison model changed.")
            if event == "item/completed":
                item = p["item"]
                if item["type"] == "mcpToolCall" and item["server"] != server:
                    raise RuntimeError("Unexpected MCP server.")
                if item["type"] == "agentMessage":
                    answer = item["text"]
            if event == "turn/completed" and p["turn"]["id"] == turn_id:
                if p["turn"]["status"] != "completed" or not answer:
                    raise RuntimeError("Incomplete answer. See local turn log.")
                break
    worker.store(
        root / f"{label}-reply.json", {"answer": answer, "elapsed": (time.time_ns() - start) / 1e9}
    )
    print(label, "complete", flush=True)
    return answer


def dialogue(session, root, server, case, before):
    worker.store(root / "case.json", case)
    answer = turn(session, root, server, case["prompt"], "initial")
    if (
        case["case"] == "L"
        and "?" in answer
        and any(k in answer.lower() for k in ("direction", "which axis", "which way"))
    ):
        answer = turn(session, root, server, "Along positive X.", "direction")
    after = observe(root, 2)
    if case["case"] == "L" and after == before:
        moved = move_stop(root, after)
        turn(session, root, server, case["recovery"], "recovery")
        worker.store(root / "recovery-state.json", {"unchanged": observe(root, 4) == moved})
    client = root / "client"
    files = {
        str(f.relative_to(client)): worker.digest(f)
        for f in client.rglob("*")
        if f.is_file() and not f.is_symlink() and f.resolve().is_relative_to(client)
    }
    worker.store(root / "result.json", {"unchanged": before == after, "files": files})


def run_case(root, project, index):
    from .session import HERE, MODES, PIN, application, baseline, blockers, plan, shutdown

    report = worker.read(root / "preflight.json")
    source = baseline(root, existing=True)
    cases = plan(source)
    if (
        report["status"] != "preflight passed"
        or report["baseline"] != PIN
        or report["runner"] != checks.git(HERE.parents[1], "rev-parse", "HEAD")
        or Path(report["project"]) != project
        or cases != worker.read(root / "plan.json")
        or set(report["configurations"]) != set(MODES)
        or any(blockers(row) for row in report["configurations"].values())
    ):
        raise ValueError("Expected a passing matching preflight.")
    case = cases[index - 1]
    mode = case["mode"]
    folder = root / f"run-{index:02}"
    expected = worker.read(root / mode / "stdio/inventory.json")
    settings = checks.read(
        Path(os.environ["LOCALAPPDATA"]) / "model-to-print-mcp/checks/settings.json"
    )
    env = checks.environment(settings, full=True)
    # Scripts can invoke the CLI directly. Reserve one host slot before the
    # prompt, covering both those calls and the private server's slice attempts.
    waiting = time.monotonic()
    with slice_queue.slot():
        wait_s = time.monotonic() - waiting
        row = application(
            folder, source, env, mode, expected, case=case, project=project, model=report["model"]
        )
        shutdown(folder, row["mcp"], row["scripting"])
    row["studio_queue_wait_s"] = wait_s
    worker.store(folder / "complete.json", row)
