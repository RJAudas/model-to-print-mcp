"""Opt-in engineering regression against two disposable copies of Print Bench."""

import argparse
import asyncio
import base64
import itertools
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from worker import TOOLS, Worker, read


@asynccontextmanager
async def client(worker):
    params = StdioServerParameters(**worker.config())
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        assert set(TOOLS) == {t.name for t in (await session.list_tools()).tools}
        yield session


async def call(c, name, **args):
    result = await c.call_tool(name, args)
    assert not result.isError, result.content[0]
    return result.structuredContent


def images(response, folder, name):
    data = [base64.b64decode(x.data) for x in response.content if x.type == "image"]
    assert data and all(d.startswith(b"\x89PNG") for d in data), response.content[0]
    for index, png in enumerate(data):
        (folder / f"{name}-{index}.png").write_bytes(png)
    return data


def launches(worker):
    active = []
    for log in (worker.root / "state" / "attempts").glob("*/launch.jsonl"):
        start, end = map(json.loads, log.read_bytes().splitlines())
        assert start["isolated"]
        active.append((start["start_ns"], end["end_ns"], worker.pid))
    return sorted(active)


async def exercise(root):
    a, b = Worker(root / "a"), Worker(root / "b")
    with a.running(), b.running():
        async with client(a) as first, client(b) as second:
            one, two = await asyncio.gather(
                call(first, "inspect_scene"), call(second, "inspect_scene")
            )
            assert one["pid"] == a.pid != b.pid == two["pid"]
            assert one["background"] and two["background"] and one["target_id"] != two["target_id"]

            def part(scene, name):
                return next(o["id"] for o in scene["objects"] if o["name"] == name)

            async def bracket(c, s, name="Bracket"):
                return await call(
                    c,
                    "check_mesh",
                    target_id=s["target_id"],
                    part_ids=[part(s, name)],
                    review_required=True,
                )

            def approval(job):
                return {
                    "job_id": job["job_id"],
                    "approved_revision": job["review"]["revision"],
                    "folder": "same",
                    "preview": True,
                }

            x, y = await asyncio.gather(bracket(first, one), bracket(second, two))
            wrong = approval(y)
            wrong["approved_revision"] = x["review"]["revision"]
            assert (await second.call_tool("export_stl", wrong)).isError
            ref = {"evidence_id": x["evidence"]["id"]}
            assert (await second.call_tool("inspect_scene", ref)).isError
            images(await first.call_tool("inspect_scene", ref), root, "bracket")
            assert not launches(a) and not launches(b)
            assert not list((b.root / "exports").iterdir())
            results = await asyncio.gather(
                first.call_tool("export_stl", approval(x)),
                second.call_tool("export_stl", approval(y)),
            )
            for worker, reply in zip((a, b), results, strict=True):
                assert not reply.isError, reply.content[0]
                assert reply.structuredContent["studio_project"]["desktop_overrides"]
                assert len(images(reply, worker.root, "pose")) == 2 + int(
                    reply.structuredContent["studio_project"]["seam_adjusted"]
                )
                assert (worker.root / "exports/same/same.3mf").is_file()
            slots = sorted(launches(a) + launches(b))
            if os.name == "nt":
                assert len(slots) >= 4
                assert all(x[1] <= y[0] for x, y in itertools.pairwise(slots))
                assert len([i for i, j in itertools.pairwise(slots) if i[2] != j[2]]) == 1

            job = await bracket(first, one, "Thin control")
            refused = await first.call_tool(
                "export_stl", {**approval(job), "folder": "rejected", "preview": False}
            )
            assert refused.isError and "inner wall" in refused.content[0].text
            assert not (a.root / "exports/rejected").exists()
            original = images(refused, root, "refusal")
            assert len(original) >= 2
            key = refused.structuredContent["evidence"]["id"]
            assert (
                images(await first.call_tool("inspect_scene", {"evidence_id": key}), root, "saved")
                == original
            )

            lid, base, stop = [part(two, k) for k in ("Lid", "Base", "Lid stop")]
            job = await call(second, "check_mesh", target_id=two["target_id"], part_ids=[lid, base])
            reply = await second.call_tool(
                "sample_linear_motion",
                {"job_id": job["job_id"], "moving": lid, "fixed": [base, stop]},
            )
            assert reply.structuredContent["first_blocked_mm"] == 4
            images(reply, root, "motion")
            b.control("move-stop")
            job = await call(second, "check_mesh", target_id=two["target_id"], part_ids=[lid, base])
            motion = await call(
                second, "sample_linear_motion", job_id=job["job_id"], moving=lid, fixed=[base, stop]
            )
            assert motion["passed"] and len(motion["samples"]) == 17
            before = launches(a)
            old = await bracket(first, one)
            a.control("edit")
            stale = await first.call_tool("export_stl", {**approval(old), "folder": "stale"})
            assert stale.isError and before == launches(a)
            assert not (a.root / "exports/stale").exists()
            assert a.control()["objects"] != read(a.root / "ready.json")["objects"]
            a.control("switch")
            assert (await first.call_tool("inspect_scene", {})).isError
            assert (await call(second, "inspect_scene"))["pid"] == b.pid
    print(
        "PASS isolated processes, guarded approvals, queued slices, images, stop recovery and file switch"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    asyncio.run(exercise(parser.parse_args().folder))
