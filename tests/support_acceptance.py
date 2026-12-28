"""Isolated software acceptance for #75. No chat, desktop or printer access."""

import argparse
import asyncio
import base64
import json
from pathlib import Path
from zipfile import ZipFile

from parallel import call, client
from worker import Worker, store

from model_to_print_mcp.process import SETTINGS
from model_to_print_mcp.validation.bed import facets


async def exercise(worker):
    async with client(worker) as c:
        scene = await call(c, "inspect_scene")
        ids = {o["name"]: o["id"] for o in scene["objects"]}
        target = scene["target_id"]
        figure, slot, spacer = ids["Figure"], ids["Open slot"], ids["Spacer"]

        async def check(names, axis="Z", **options):
            keys = [ids[n] for n in names]
            return await call(
                c,
                "check_mesh",
                target_id=target,
                part_ids=keys,
                build_axes={key: axis for key in keys},
                **options,
            )

        blocked = await check(["Vented housing"])
        assert not blocked["passed"] and not blocked["job_id"] and blocked["unresolved"]["features"]
        assert not any((worker.root / "exports").iterdir())
        assert not (worker.root / "state/attempts").exists()
        inspected = await call(c, "check_mesh", target_id=target, part_ids=[figure], mesh_only=True)
        assert inspected["passed"] and not inspected["job_id"]
        reversed_slot = await check(
            ["Open slot"], axis="-Z", support_points_mm={slot: [[12, 3, 2]]}
        )
        (post,) = reversed_slot["review"]["supports"][slot]["posts"]
        assert post["target_z_mm"] == 13 and len(worker.control()["objects"]) == 5
        clean = await check(["Open slot", "Spacer"])
        assert clean["passed"] and not clean["review"]["supports"][slot]["posts"]
        assert len(worker.control()["objects"]) == 4
        store(worker.root / "controls.json", [blocked, clean])
        response = await c.call_tool(
            "check_mesh",
            {
                "target_id": target,
                "part_ids": [figure, slot, spacer],
                "build_axes": {figure: "Z", slot: "Z", spacer: "Z"},
                "support_points_mm": {slot: [[12, 3, 12]]},
                "preview": True,
            },
        )
        assert not response.isError
        job = response.structuredContent
        (image,) = [b for b in response.content if b.type == "image"]
        (worker.root / "review.png").write_bytes(base64.b64decode(image.data, validate=True))
        store(worker.root / "review.json", job)
        assert job["passed"] and job["review"]["review_required"], job
        plans = job["review"]["supports"]
        assert plans[figure]["posts"] and plans[slot]["posts"][0]["requested"]
        objects = {o["id"]: o for o in worker.control("support-copy")["objects"]}
        for key, plan in plans.items():
            for post in plan["posts"]:
                assert objects[post["id"]]["name"] == post["name"]
                assert post["remove_toward"]
        args = {"job_id": job["job_id"], "approved_revision": job["review"]["revision"]}
        wrong = await c.call_tool(
            "export_stl", dict(args, folder="wrong", build_axes={figure: "X"})
        )
        assert wrong.isError and "pose changed" in wrong.content[0].text
        result = await call(c, "export_stl", **args, folder="checked")
        store(worker.root / "result.json", result)
        project = result["studio_project"]
        out = worker.root / "exports"
        guide = (out / project["readme_path"]).read_text(encoding="utf8")
        assert "Removing temporary supports" in guide and "walls" in guide
        assert result["slicer_defaults"]["enable_support"] == "0"
        with ZipFile(out / project["path"]) as archive:
            settings = json.loads(archive.read(SETTINGS))
            assert settings["enable_support"] == "0"
            assert "enable_support" in settings["different_settings_to_system"][0].split(";")
            assert not any(n.endswith(".gcode") for n in archive.namelist())
        with ZipFile(out / project["slice_path"]) as archive:
            assert json.loads(archive.read(SETTINGS))["enable_support"] == "0"
        assert {item["id"] for item in result["files"]} == {figure, slot, spacer}
        for item in result["files"]:
            key = item["id"]
            mesh = list(facets((out / item["path"]).read_bytes()))
            wall = item["orientation"]["wall_continuity"]
            if key == spacer:
                assert not wall.get("support_paths") and not item.get("supports", {}).get("posts")
                assert len(mesh) == clean["parts"][spacer]["triangles"] == 12
                continue
            posts = plans[key]["posts"]
            assert len(wall["support_paths"]) == len(posts)
            for post, paths in zip(posts, wall["support_paths"], strict=True):
                lo, hi = post["bounds_mm"]
                assert (
                    (-17 < lo[0] < hi[0] < -1 and 0 < lo[1] < hi[1] < 6 and hi[2] < 16)
                    if key == figure
                    else (8 < lo[0] < hi[0] < 16 and 2 < lo[2] < hi[2] < 12)
                )
                box = [
                    t for t in mesh if all(all(lo[i] <= v[i] <= hi[i] for i in range(3)) for v in t)
                ]
                assert len(box) == post["triangles"]
                assert paths["layers"] > 10 and paths["last_z_mm"] <= paths["target_z_mm"]
                assert paths["last_layer"] + 1 == paths["overhang_layer"]
            print(item["name"], len(posts), "posts", wall["support_paths"][0], flush=True)
        worker.control("move-post")
        stale = await c.call_tool("export_stl", dict(args, folder="stale"))
        assert stale.isError and not (out / "stale").exists()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    with Worker(parser.parse_args().folder, support_fixture="Figure").running() as w:
        asyncio.run(exercise(w))
