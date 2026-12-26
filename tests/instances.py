"""Opt-in isolation regression against the production stdio server, without Studio."""

import argparse
import asyncio
import os
import shutil
import subprocess
import sys
from contextlib import ExitStack, asynccontextmanager, contextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from parallel import call
from worker import HERE, Worker, blender, digest, wait

from model_to_print_mcp.quiet import command


@asynccontextmanager
async def client(root, name, **options):
    args = command(
        [sys.executable, "-I", "-m", "model_to_print_mcp.server"], root / (name + ".jsonl")
    )
    env = {k: os.environ[k] for k in ("BLENDER_EXE", "BLENDER_LAB_EXE", "BLENDER_LAB_ADDON")}
    env.update(
        HOME=str(root),
        USERPROFILE=str(root),
        MODEL_TO_PRINT_STATE=str(root / "state"),
        MODEL_TO_PRINT_OUTPUT=str(root / "out"),
        **options,
    )
    params = StdioServerParameters(command=args[0], args=args[1:], env=env)
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        yield session


async def edit(session, path, length):
    data = await call(session, "inspect_scene", project=path.name)
    assert data["background"] and Path(data["file"]) == path
    target = data["target_id"]
    created = await call(session, "create_dovetail_slide", target_id=target, rail_mm=length)
    ids = [created["rail_id"], created["carriage_id"]]
    checked = await call(
        session, "check_mesh", target_id=target, part_ids=ids, review_required=True
    )
    travel = await call(
        session,
        "sample_linear_motion",
        job_id=checked["job_id"],
        moving=ids[1],
        fixed=ids[:1],
        **created["full_travel"],
    )
    assert travel["passed"]
    latest = await call(session, "inspect_scene")
    rail = next(o for o in latest["objects"] if o["id"] == ids[0])
    assert latest["pid"] == data["pid"] and rail["dimensions_mm"][0] == length
    return created, travel


async def export(session, motion, folder, length, root):
    result = await call(
        session,
        "export_stl",
        job_id=motion["job_id"],
        folder=folder,
        approved_revision=motion["review"]["revision"],
    )
    assert result["files"][0]["dimensions_mm"] == [16, 6, length]
    assert all((root / "out" / f["path"]).is_file() for f in result["files"])


@contextmanager
def replacement(root, source, port):
    """Restart a disposable Lab host on the exact port previously used by another worker."""
    worker = Worker(root)
    with blender(root) as (base, opts):
        shutil.copyfile(source, worker.path)
        opts["env"].update(
            MTP_FIXTURE=str(worker.path), MTP_WORKER=str(root), BLENDER_MCP_PORT=port
        )
        args = [*base, "--online-mode", str(worker.path), "--python", str(HERE / "bench_host.py")]
        with subprocess.Popen(command(args, root / "host.jsonl"), **opts) as proc:
            worker.proc = proc
            try:
                original = wait(proc, root / "ready.json")
                worker.pid = original["pid"]
                yield worker
                assert worker.control() == original
            finally:
                if proc.poll() is None:
                    worker.control("exit")
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                assert proc.wait() == 0


async def exercise(root):
    root.mkdir()
    folder = root / "projects"
    folder.mkdir()
    a, b = folder / "A.blend", folder / "B.blend"
    options = {"MODEL_TO_PRINT_PROJECTS": str(folder)}
    with ExitStack() as hosts:
        worker = hosts.enter_context(Worker(root / "live").running())
        port = worker.env["BLENDER_MCP_PORT"]
        for dest in (a, b):
            shutil.copyfile(worker.path, dest)
        async with (
            client(root, "first", **options) as one,
            client(root, "second", **options) as two,
            client(root, "third", BLENDER_MCP_PORT=port) as three,
        ):
            x, y = await asyncio.gather(edit(one, a, 36), edit(two, b, 42))
            first, second = x[1], y[1]
            assert first["review"]["pid"] != second["review"]["pid"]
            assert x[0]["recovery"] != y[0]["recovery"]
            for pair, _ in (x, y):
                assert (root / "state/recovery" / pair["recovery"]).is_file()
            wrong = {
                "job_id": second["job_id"],
                "folder": "wrong",
                "approved_revision": first["review"]["revision"],
            }
            assert (await two.call_tool("export_stl", wrong)).isError
            wrong["job_id"] = first["job_id"]
            assert (await two.call_tool("export_stl", wrong)).isError
            assert (
                await two.call_tool("inspect_scene", {"evidence_id": first["evidence"]["id"]})
            ).isError
            assert not (root / "out/wrong").exists()
            await export(one, first, "one", 36, root)
            async with client(root, "conflict", **options) as other:
                result = await other.call_tool("inspect_scene", {"project": a.name})
                assert result.isError and "Another session" in result.content[0].text
            old = await call(three, "inspect_scene")
            assert old["pid"] == worker.pid
            hosts.close()
            with replacement(root / "restart", worker.path, port) as fresh:
                assert fresh.pid != old["pid"]
                attempt = await three.call_tool(
                    "create_dovetail_slide", {"target_id": old["target_id"]}
                )
                assert attempt.isError
                await export(two, second, "two", 42, root)
                assert (await call(three, "inspect_scene"))["pid"] == fresh.pid
        assert digest(a) == digest(b) == digest(worker.path)
        assert len(list((root / "state/recovery").glob("*.blend"))) == 2
        assert not list((root / ".model-to-print-leases").glob("*.owner"))
    print(
        "PASS automatic pair, distinct edits and STL releases, cross-session refusal, "
        "same-file conflict, stale port refusal, peer continued and fresh inspection"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    asyncio.run(exercise(parser.parse_args().folder.resolve()))
