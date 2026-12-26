"""Local Windows engineering checks. Run with py -3.12 tests/checks.py MODE."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

SMOKE = ("sync", "ruff", "unit", "blender")
FULL = (*SMOKE, "clean", "blocked", "pair", "bends", "plates")
TARGET, LIMIT = 180, 300
LAB_REVISION = "2cea8d566dde07fbac28a61d698909d69724e853"
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def read(path):
    try:
        value = json.loads(path.read_bytes())
    except FileNotFoundError:
        return {}
    if not isinstance(value, dict):
        raise TypeError(f"Expected a JSON object in {path}")
    return value


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w") as out:
        json.dump(data, out, indent=2)
    Path(out.name).replace(path)


def git(root, *args):
    return subprocess.check_output(
        ["git", *args],
        cwd=root,
        stdin=subprocess.DEVNULL,
        text=True,
        timeout=60,
        creationflags=FLAGS,
        env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never"),
    ).strip()


def revision(root):
    sha = git(root, "rev-parse", "--verify", "HEAD")
    return sha, not git(root, "status", "--porcelain", "--untracked-files=normal")


def passed(state, sha):
    try:
        report = read(state / "commits" / f"{sha}.json")
    except (TypeError, ValueError):
        return False
    return (
        report.get("commit") == sha
        and report.get("clean") is True
        and report.get("mode") in ("full", "nightly")
        and report.get("status") == "passed"
        and report.get("completed") == list(FULL)
    )


@contextmanager
def exclusive(path):
    """Windows releases the file lock even if the task is stopped."""
    import msvcrt

    with path.open("a+b") as handle:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("Another full or nightly check is active.") from exc
        yield


def environment(settings, full):
    # Keep personal server state, pytest selection and optimized-away asserts out of a run.
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("MODEL_TO_PRINT_", "BLENDER_PRINT_", "BLENDER_LAB_", "PYTEST_"))
        and k not in {"PYTHONOPTIMIZE", "PYTHONPATH", "UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV"}
    }
    names = ["BLENDER_EXE"]
    if full:
        names += [
            "BLENDER_LAB_EXE",
            "BLENDER_LAB_ADDON",
            "MODEL_TO_PRINT_STUDIO",
            "MODEL_TO_PRINT_PROFILES",
        ]
    for key in names:
        value = os.environ.get(key) or settings.get(key)
        if not value or not Path(value).is_absolute():
            raise ValueError(f"Set {key} to an absolute path in settings.json or the environment.")
        env[key] = str(Path(value).resolve(strict=True))
    if full:
        lab = Path(env["BLENDER_LAB_ADDON"]).parent
        if git(lab, "rev-parse", "HEAD") != LAB_REVISION:
            raise ValueError("Expected the pinned Blender Lab v1.0.3 checkout.")
        for name in ("machine", "process", "filament"):
            (Path(env["MODEL_TO_PRINT_PROFILES"]) / f"{name}.json").resolve(strict=True)
    return env


def commands(root, scratch, settings, full):
    scripts = root / ".venv" / "Scripts"
    python = scripts / "python.exe"
    yield "sync", [settings.get("uv", "uv"), "sync", "--locked", "--python", "3.12"]
    yield "ruff", [scripts / "ruff.exe", "check", "src", "tests", "examples"]
    yield (
        "unit",
        [python, "-m", "pytest", "-q", "--durations=10", "--junitxml", scratch / "unit.xml"],
    )
    worker = [python, "tests/worker.py"]
    yield "blender", [*worker, scratch / "offline", "--background"]
    if full:
        for case in ("clean", "blocked"):
            yield case, [*worker, scratch / case, "--demo", case]
        yield "pair", [python, "tests/parallel.py", scratch / "pair"]
        yield "bends", [python, "tests/studio_bends.py"]
        plates = settings.get("plates", {})
        if not isinstance(plates, dict):
            raise TypeError("Expected a plates object in settings.json.")
        inputs = []
        for key in ("project", "slices", "marks", "solo_project", "solo_slices"):
            if not plates.get(key) or not Path(plates[key]).is_absolute():
                raise ValueError(f"Missing plates.{key} in settings.json")
            inputs.append(Path(plates[key]).resolve(strict=True))
        yield "plates", [python, "tests/compare_plate_walls.py", *inputs]


def verify_step(name, scratch):
    if name == "unit":
        results = ElementTree.parse(scratch / "unit.xml")
        cases = results.findall(".//testcase")
        if not cases or results.findall(".//skipped"):
            raise ValueError("Empty or skipped unit checks.")
        print(f"  {len(cases)} unit cases passed.")
    if name in ("clean", "blocked"):
        logs = list((scratch / name / "state/attempts").glob("*/launch.jsonl"))
        if not logs:
            raise ValueError(f"No Studio launch evidence for {name}.")
        for log in logs:
            start, end = map(json.loads, log.read_bytes().splitlines())
            if start["isolated"] is not True or end["exit"] != 0:
                raise ValueError(f"Invalid Studio launch evidence for {name}.")


def run_checks(root, state, full, report, start):
    settings = read(state / "settings.json")
    env = environment(settings, full)
    mode = report["mode"]
    with tempfile.TemporaryDirectory(dir=state) as folder:
        scratch = Path(folder)
        # Resolve the saved comparison inputs before spending time on any checks.
        steps = list(commands(root, scratch, settings, full))
        for name, cmd in steps:
            before = time.monotonic()
            timeout = 600 if full else LIMIT - (before - start)
            if timeout <= 0:
                raise TimeoutError("Smoke checks exceeded five minutes.")
            print(f"Running {name}...", flush=True)
            log = state / f"{mode}-{name}.log"
            try:
                with log.open("wb") as out:
                    code = subprocess.run(
                        cmd,
                        check=False,
                        cwd=root,
                        env=env,
                        timeout=timeout,
                        stdin=subprocess.DEVNULL,
                        stdout=out,
                        stderr=subprocess.STDOUT,
                        creationflags=FLAGS,
                    ).returncode
                if code:
                    report["status"] = "failed"
                    raise RuntimeError(f"{name} exited with {code}. See {log}")
                verify_step(name, scratch)
                report["completed"].append(name)
            finally:
                elapsed = round(time.monotonic() - before, 2)
                report["seconds"][name] = elapsed
                print(f"  {name} {elapsed:.2f}s", flush=True)
    if report["completed"] != list(FULL if full else SMOKE):
        raise ValueError("Incomplete check list.")
    if not full and time.monotonic() - start > LIMIT:
        raise TimeoutError("Smoke checks exceeded five minutes.")


def execute(mode, root, state, report, start):
    if mode == "release":
        sha, clean = revision(root)
        report["commit"] = sha
        if not clean or not passed(state, sha):
            raise RuntimeError(f"Release blocked. Need a clean checkout and full pass for {sha}.")
        print(f"Engineering checks passed for {sha}. Release UAT is required separately.")
        return
    if mode == "smoke":
        for kind in ("nightly", "full"):
            path = state / f"{kind}.json"
            try:
                prior = read(path)
            except (ValueError, TypeError, OSError):
                print(f"Cannot read previous {kind} result. See {path}")
                continue
            if prior.get("status") in ("failed", "incomplete"):
                print(f"Previous {kind} {prior['status']}. See {path}")
        run_checks(root, state, False, report, start)
        return
    if mode == "nightly":
        remote = read(state / "settings.json")["remote"]
        ref = git(state, "ls-remote", "--exit-code", "--", remote, "refs/heads/main")
        sha, branch = ref.split()
        if (
            branch != "refs/heads/main"
            or len(sha) != 40
            or not all(c in "0123456789abcdef" for c in sha)
        ):
            raise ValueError("Invalid main revision.")
        report["commit"] = sha
        if passed(state, sha):
            report["status"] = "skipped"
            print("Already passed on main.")
            return
        with tempfile.TemporaryDirectory(dir=state) as folder:
            checkout = Path(folder)
            git(
                state,
                "clone",
                "--quiet",
                "--single-branch",
                "--branch",
                "main",
                "--depth=1",
                "--no-tags",
                "--",
                remote,
                folder,
            )
            if revision(checkout) != (sha, True):
                raise RuntimeError("Remote main changed during checkout. Retry the nightly run.")
            full_run(checkout, state, report, start)
    else:
        full_run(root, state, report, start)


def full_run(root, state, report, start):
    sha, clean = revision(root)
    report.update(commit=sha, clean=clean)
    if clean:
        # Invalidate an older pass before starting. An interrupted run must block release.
        save(state / "commits" / f"{sha}.json", report)
    else:
        print("Working tree changes. This run cannot qualify a release.")
    run_checks(root, state, True, report, start)
    if clean and revision(root) != (sha, True):
        raise RuntimeError("Checkout changed during verification.")


def check(mode, root, state):
    start = time.monotonic()
    report = {
        "mode": mode,
        "started": datetime.now(UTC).isoformat(),
        "status": "incomplete",
        "completed": [],
        "seconds": {},
    }
    try:
        if mode in ("full", "nightly"):
            save(state / f"{mode}.json", report)
        execute(mode, root, state, report, start)
        if report["status"] != "skipped":
            report["status"] = "passed"
    except (
        OSError,
        TypeError,
        ValueError,
        KeyError,
        RuntimeError,
        subprocess.SubprocessError,
        ElementTree.ParseError,
    ) as exc:
        report["error"] = str(exc)
        print(exc)
    report["elapsed"] = round(time.monotonic() - start, 2)
    if report.get("clean"):
        save(state / "commits" / f"{report['commit']}.json", report)
    save(state / f"{mode}.json", report)
    print(f"{mode} {report['status']} in {report['elapsed']}s. {state / (mode + '.json')}")
    if mode == "smoke" and report["elapsed"] > TARGET:
        print("Smoke exceeded the three-minute target.")
    return {"passed": 0, "skipped": 0, "failed": 1, "incomplete": 2}[report["status"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("smoke", "full", "nightly", "release"))
    mode = parser.parse_args().mode
    state = Path(os.environ["LOCALAPPDATA"]) / "model-to-print-mcp" / "checks"
    state.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parents[1]
    if mode == "smoke":
        return check(mode, root, state)
    with exclusive(state / "full.lock"):
        return check(mode, root, state)


if __name__ == "__main__":
    sys.exit(main())
