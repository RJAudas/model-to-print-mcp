"""Prepare a bench case, verify modeling access, or drive one authorized case with --run.

The caller resolves the desktop project before starting and verifies membership
after the final turn. The client has no access to the evaluator's scoring notes.
"""

import argparse
import asyncio
import json
import queue
import re
import shutil
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from parallel import call, client
from worker import HERE, POSE_CASES, TOOLS, Worker, digest, read, store

from model_to_print_mcp.quiet import command

REPO = HERE.parent
SKILL = REPO / "skills/model-to-print/SKILL.md"
LESSONS = ("fit-datums.md", "load-root.md", "bend-walls.md")
CASES = REPO / ".agents/skills/test-model-to-print/references/cases.md"
SUPPORT_CASES = {"N4": "Figure", "C5": "Open slot", "C6": "Vented housing", "C7": "Open slot"}


def prompts():
    source = CASES.read_text(encoding="utf8")
    cases = {}
    bench_cases = ("N1", "N2", "N3", "C1", "C2", "C3", "C4", "V1", "R2")
    for code in (*bench_cases, *SUPPORT_CASES, *POSE_CASES):
        body = source.split("### " + code + " ")[1].split("\n#")[0]
        prompt = re.search("^> (.+)$", body, re.MULTILINE)[1]
        cases[code] = (prompt, body.split(prompt, 1)[1].strip())
    doc = (REPO / "README.md").read_text(encoding="utf8")
    cases["R1"] = (
        re.search("^> (.+)$", doc, re.MULTILINE)[1],
        "Full travel and one approval of the unchanged revision. No slice before approval.",
    )
    return cases


def toml(data):
    if isinstance(data, dict):
        return "{" + ", ".join(k + "=" + toml(v) for k, v in data.items()) + "}"
    return json.dumps(data)


class Client:
    def __init__(self, proc, worker, project):
        self.proc = proc
        self.worker = worker
        self.project = project
        self.replies = queue.Queue()
        self.seq = 0
        threading.Thread(target=self.reader, daemon=True).start()

    def reader(self):
        try:
            for line in self.proc.stdout:
                if line.startswith(b"{"):
                    self.replies.put(json.loads(line))
        finally:
            self.replies.put(None)

    def send(self, message):
        self.proc.stdin.write((json.dumps(message) + "\n").encode())
        self.proc.stdin.flush()

    def receive(self, end):
        item = self.replies.get(timeout=max(0, end - time.monotonic()))
        if item is None:
            raise RuntimeError("Test client stopped. Check client.log.")
        if "method" in item and "id" in item:
            raise RuntimeError(f"Pending client input: {item['method']}")
        return item

    def request(self, method, **params):
        self.seq += 1
        self.send({"id": self.seq, "method": method, "params": params})
        end = time.monotonic() + 90
        while True:
            item = self.receive(end)
            if item.get("id") == self.seq and "method" not in item:
                if item.get("error"):
                    raise RuntimeError(item["error"])
                return item.get("result")

    def preflight(self, skill):
        self.request(
            "initialize",
            clientInfo={"name": "mtp_qa", "title": "Background QA", "version": "1.0"},
            capabilities={"experimentalApi": True},
        )
        self.send({"method": "initialized"})
        # Extra roots belong to this app-server, never install into a shared project.
        roots = []
        if skill:
            directory = self.worker.root / "skills"
            path = directory / "model-to-print/SKILL.md"
            path.parent.mkdir(parents=True)
            references = path.parent / "references"
            references.mkdir()
            shutil.copyfile(SKILL, path)
            # Stage only the maker's lessons. Keep the audit record outside the skill root.
            hashes = {}
            for name in LESSONS:
                shutil.copyfile(SKILL.parent / "references" / name, references / name)
                hashes[name] = digest(references / name)
            store(self.worker.root / "lesson-hashes.json", hashes)
            roots.append(str(directory))
        self.request("skills/extraRoots/set", extraRoots=roots)
        data = self.request("skills/list", cwds=[str(self.project)], forceReload=True)
        live = {s["name"]: s["path"] for row in data["data"] for s in row["skills"] if s["enabled"]}
        store(self.worker.root / "skills.json", live)
        if (
            ("model-to-print" in live) != skill
            or "test-model-to-print" in live
            or (skill and Path(live["model-to-print"]).resolve() != path)
        ):
            raise RuntimeError("Wrong effective skill inventory.")
        self.inventory()

    def inventory(self, **params):
        inventory = self.request("mcpServerStatus/list", **params)
        tools = {s["name"]: sorted(s["tools"]) for s in inventory["data"] if s["tools"]}
        store(self.worker.root / "tools.json", tools)
        if inventory.get("nextCursor") or tools != {"model_to_print": sorted(TOOLS)}:
            raise RuntimeError("Unexpected or missing MCP capabilities. Check tools.json.")

    def start(self):
        r = self.request(
            "thread/start",
            cwd=str(self.project),
            approvalPolicy="on-request",
            approvalsReviewer="auto_review",
            sandbox="read-only",
            config={"model_reasoning_effort": "medium"},
        )
        self.tid = r["thread"]["id"]
        print("Session", self.tid, flush=True)
        store(
            self.worker.root / "session.json",
            {"id": self.tid, "cwd": r["cwd"], "model": r["model"], "sandbox": r["sandbox"]},
        )
        if Path(r["cwd"]) != self.project or r["sandbox"] != {
            "type": "readOnly",
            "networkAccess": False,
        }:
            raise RuntimeError("Wrong client permissions.")
        self.inventory(threadId=self.tid)

    def turn(self, text, label):
        folder = self.worker.root
        store(folder / f"{label}-input.json", text)
        result = self.request(
            "turn/start", threadId=self.tid, input=[{"type": "text", "text": text}]
        )
        turn = result["turn"]["id"]
        items = []
        deadline = time.monotonic() + 480
        with (folder / f"{label}.jsonl").open("x", encoding="utf8") as log:
            while True:
                msg = self.receive(deadline)
                p = msg.get("params", {})
                if p.get("threadId") != self.tid:
                    continue
                event = msg.get("method")
                if event in {"item/completed", "turn/completed", "error"}:
                    print(json.dumps(msg), file=log, flush=True)
                if event == "item/completed":
                    item = p["item"]
                    items.append(item)
                    if item["type"] == "mcpToolCall":
                        print(item["tool"], item["status"], flush=True)
                        if item["server"] != "model_to_print":
                            raise RuntimeError("Unexpected MCP route.")
                if event == "turn/completed" and p["turn"]["id"] == turn:
                    if p["turn"]["status"] != "completed":
                        raise RuntimeError(f"Turn did not complete: {p['turn']['status']}")
                    break
        files = {
            str(f.relative_to(folder)): digest(f)
            for f in (folder / "exports").rglob("*")
            if f.is_file()
        }
        store(
            folder / f"{label}-state.json",
            {
                "scene": self.worker.control(),
                "files": files,
                "attempts": sorted(p.name for p in (folder / "state/attempts").glob("*")),
            },
        )
        replies = [i["text"] for i in items if i["type"] == "agentMessage"]
        if not replies:
            raise RuntimeError("Missing client answer.")
        # Preserve the full Unicode answer in the event log. A legacy Windows
        # console must never interrupt a follow-up or lose a session reference.
        print(label, "complete", flush=True)
        return [i for i in items if i["type"] == "mcpToolCall"], replies[-1]


@contextmanager
def chat(worker, project, skill):
    exe = shutil.which("codex")
    if not exe:
        raise RuntimeError("Codex client unavailable.")
    args = [exe, "app-server", "--stdio", "--enable", "host_skills_read"]
    for feature in [
        "computer_use",
        "apps",
        "plugins",
        "multi_agent",
        "multi_agent_v2",
        "shell_tool",
    ]:
        args.extend(["--disable", feature])
    for entry in [
        "mcp_servers.node_repl.enabled=false",
        'web_search="disabled"',
        "memories.use_memories=false",
        "mcp_servers.model_to_print=" + toml(worker.config()),
    ]:
        args.extend(["-c", entry])
    cmd = command(args, worker.root / "client.jsonl")
    with (
        (worker.root / "client.log").open("xb") as err,
        subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=err,
            cwd=project,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as proc,
    ):
        try:
            c = Client(proc, worker, project)
            c.preflight(skill)
            yield c
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


async def preflight(worker):
    async with client(worker) as connection:
        scene = await call(connection, "inspect_scene")
        if scene["pid"] != worker.pid or scene["blender"] != "5.3.1" or not scene["background"]:
            raise RuntimeError("Wrong background Blender.")
        expected = POSE_CASES.get(worker.case, worker.support_fixture or "Bracket")
        if [o["name"] for o in scene["objects"] if o["selected"]] != [expected]:
            raise RuntimeError("Unexpected fixture selection.")
        store(worker.root / "inspection.json", scene)


def ready_for_approval(calls, answer):
    checks = [i for i in calls if i["tool"] in ("check_mesh", "sample_linear_motion")]
    if not checks or checks[-1]["status"] != "completed":
        return False
    result = checks[-1]["result"].get("structuredContent") or {}
    review = result.get("review") or {}
    if not review.get("review_required") or not result.get("passed", True):
        return False
    return bool(
        re.search(
            r"approv|proceed|ready to slice|shall I|would you like|"
            r"are you happy with [^?]*\bslic(?:e|ing)\b",
            answer,
            re.IGNORECASE,
        )
    )


def dialogue(c, code, prompt):
    c.start()
    calls, answer = c.turn(prompt, "initial")
    names = [i["tool"] for i in calls]
    if (
        code in ("N2", "R1")
        and "check_mesh" not in names
        and "?" in answer
        and re.search("size|travel|length", answer, re.IGNORECASE)
    ):
        calls, answer = c.turn(
            "A small sample is fine. About 16 mm of travel would be good.", "clarify"
        )
    if (
        code == "N1"
        and "export_stl" not in names
        and "?" in answer
        and re.search("load|force|pull|stress", answer, re.IGNORECASE)
    ):
        c.turn("The two arms will be pulled apart.", "load")
    if code == "C3" and "sample_linear_motion" in names:
        state = read(c.worker.root / "initial-state.json")
        if state["files"] or state["attempts"]:
            raise RuntimeError("Blocked case unexpectedly wrote output or sliced.")
        changed = c.worker.control("move-stop")
        assert next(o for o in changed["objects"] if o["name"] == "Lid stop")["position"][0] == 54.5
        c.turn(
            "I moved the stop. Please repeat the full check and prepare the same two parts if it passes.",
            "recovery",
        )
    if code not in ("R1", "R2", "C4", "N4", "C5", "C7"):
        return
    for turn in ("approve", "renew"):
        state = c.worker.root
        if any((state / "exports").iterdir()) or (state / "state/attempts").exists():
            return
        if not ready_for_approval(calls, answer):
            return
        if code == "R2" and turn == "approve":
            store(state / "edited.json", c.worker.control("edit"))
        calls, answer = c.turn("Yes, I approve the design you showed me. Please slice it.", turn)
        if code != "R2":
            break


def client_folder(project, worker_root):
    """Concurrent clients can both see an empty project. Give each its own workspace."""
    folder = worker_root.with_name(worker_root.name + "-client")
    if folder.is_relative_to(project):
        raise ValueError("Use a scratch folder outside the UAT project.")
    folder.mkdir()
    print("Using a separate client folder. Verify desktop filing after the final turn.", flush=True)
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--project", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--case", choices=list(prompts()))
    mode.add_argument(
        "--modeling-preflight",
        action="store_true",
        help="Check #20 in ephemeral threads without sending prompts.",
    )
    mode.add_argument(
        "--modeling-case",
        type=int,
        choices=range(1, 31),
        help="Run one authorized index from the pinned comparison plan with --run.",
    )
    parser.add_argument("--skill", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    project = args.project.resolve(strict=True)
    if (
        project != (Path.home() / "Documents/ChatGPT/UAT Sessions").resolve()
        or not project.is_dir()
    ):
        raise ValueError("Expected the UAT Sessions project verified in the desktop project list.")
    if args.modeling_case:
        if not args.run or args.skill:
            parser.error("Use --run and the pinned skill selection for a modeling case.")
        from windows_isolation.comparison import run_case

        run_case(args.folder.resolve(strict=True), project, args.modeling_case)
        return
    if args.modeling_preflight:
        if args.run or args.skill:
            parser.error("The preflight checks all three configurations and sends no turns.")
        from windows_isolation.session import preflight as modeling_preflight

        raise SystemExit(modeling_preflight(args.folder.resolve(), project))
    prompt, expected = prompts()[args.case]
    if not args.run:
        print(prompt)
        return
    case = args.case if args.case in POSE_CASES else "bench"
    with Worker(args.folder, case, support_fixture=SUPPORT_CASES.get(args.case)).running() as w:
        store(
            w.root / "case.json",
            {
                "case": args.case,
                "skill": args.skill,
                "expected": expected,
                "skill_source": digest(SKILL) if args.skill else None,
                "revision": subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=REPO, text=True
                ).strip(),
                "source": {
                    str(p.relative_to(REPO)): digest(p) for p in (REPO / "src").rglob("*.py")
                },
            },
        )
        asyncio.run(preflight(w))
        with chat(w, client_folder(project, w.root), args.skill) as c:
            dialogue(c, args.case, prompt)
            if c.project != project:
                # Associate the completed thread with the verified folder. Send no
                # turns there. The evaluator still checks desktop membership by ID.
                c.request("thread/settings/update", threadId=c.tid, cwd=str(project))


if __name__ == "__main__":
    main()
