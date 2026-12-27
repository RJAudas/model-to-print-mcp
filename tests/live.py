"""Manual, opt-in exercise of both stdio servers against the open synthetic demo."""

import argparse
import asyncio
import os
import sys
from pathlib import Path
from uuid import uuid4

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def exercise(path, background=None):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "model_to_print_mcp.server"],
        env={k: v for k, v in os.environ.items() if k.startswith(("BLENDER_", "MODEL_TO_PRINT_"))},
    )
    if background:
        params = StdioServerParameters(**background)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        handshake = await client.initialize()
        assert handshake.serverInfo.name == "model-to-print-mcp"
        tools = await client.list_tools()
        assert {t.name for t in tools.tools} == {
            "inspect_scene",
            "check_mesh",
            "analyze_print_features",
            "inspect_pose",
            "rig_model",
            "pose_model",
            "make_print_parts",
            "check_assembly",
            "create_dovetail_slide",
            "sample_linear_motion",
            "export_stl",
            "verify_slice",
            "prepare_stl",
        }

        async def call(tool, **args):
            response = await client.call_tool(tool, args)
            if response.isError or not response.structuredContent:
                raise RuntimeError(str(response.content))
            return response.structuredContent

        data = await call("inspect_scene")
        objects = {o["name"]: o["id"] for o in data["objects"]}
        if (
            data["background"] != bool(background)
            or Path(data["file"]).resolve() != path
            or data["scene"] != "SlideDemo"
            or not {"Base", "Lid", "Lid stop", "Bracket"} <= objects.keys()
        ):
            raise ValueError("Open only the saved, disposable SlideDemo named on this command.")
        if path.stem in ("clean", "blocked") and (path.stem == "blocked") != ("Stop" in objects):
            raise ValueError(
                "Unexpected Stop fixture. Prepare blocked.blend with the blocked argument."
            )
        target = data["target_id"]
        batch = uuid4().hex[:8]
        bracket = await call(
            "check_mesh", target_id=target, part_ids=[objects["Bracket"]], review_required=True
        )
        review = bracket["review"]
        assert all(review[k] == data[k] for k in ("pid", "file", "scene", "target_id"))
        assert review["export_ids"] == [objects["Bracket"]] and review["review_required"]
        request = {"job_id": bracket["job_id"], "folder": "bracket-" + batch}
        refused = await client.call_tool("export_stl", request)
        assert refused.isError and "approval" in str(refused.content)
        assert not (Path(params.env["MODEL_TO_PRINT_OUTPUT"]) / request["folder"]).exists()
        one = await call("export_stl", **request, approved_revision=review["revision"])
        assert one["review"] == review and one["approved_revision"] == review["revision"]
        assert one["files"][0]["dimensions_mm"] == [20, 12, 4]
        assert len(one["files"][0]["orientation"]["candidates"]) == 6
        if os.getenv("MODEL_TO_PRINT_STUDIO"):
            assert one["studio_project"]["status"] == "sliced"
            assert one["studio_project"]["desktop_overrides"]
            assert one["studio_project"]["wall_bends"][0]["status"] == "no_bends_detected"
            assert not one["files"][0]["orientation"]["toolpaths_verified"]
            # Trace a deliberately selected exterior corner on a plain existing solid.
            mark = {
                "before": [0, 1.2],
                "corner": [0, 0],
                "after": [1.2, 0],
                "material_side": "left",
            }
            marked = await call(
                "export_stl",
                job_id=bracket["job_id"],
                folder="marked-" + batch,
                wall_bends={objects["Bracket"]: [mark]},
                approved_revision=review["revision"],
            )
            assert marked["studio_project"]["wall_bends"][0]["requested_checks"] == 20
            assert marked["files"][0]["orientation"]["toolpaths_verified"]
        pair = await call("create_dovetail_slide", target_id=target, collection="Test-" + batch)
        rail, cap = pair["rail_id"], pair["carriage_id"]
        job = (await call("check_mesh", target_id=target, part_ids=[rail, cap]))["job_id"]
        fixed = [rail] + ([objects["Stop"]] if "Stop" in objects else [])
        travel = await call("sample_linear_motion", job_id=job, moving=cap, fixed=fixed)
        assert len(travel["samples"]) == 17
        name = "slide-" + batch
        if len(fixed) > 1:
            assert not travel["passed"] and travel["first_blocked_mm"] == 4
            refused = await client.call_tool("export_stl", {"job_id": job, "folder": name})
            assert (
                refused.isError and not (Path(params.env["MODEL_TO_PRINT_OUTPUT"]) / name).exists()
            )
            print("Blocked at 4 mm. No slide files.")
        else:
            assert travel["passed"] and travel["peak_mm3"] <= 0.0001
            exports = await call("export_stl", job_id=job, folder=name)
            assert exports["slicer_defaults"]["wall_generator"] == "arachne"
            if os.getenv("MODEL_TO_PRINT_STUDIO"):
                assert exports["studio_project"]["reference_cross_check"]
                assert [r["automatic_checks"] for r in exports["studio_project"]["wall_bends"]] == [
                    360,
                    100,
                ]
                assert all(f["orientation"]["toolpaths_verified"] for f in exports["files"])
            for record, expected in zip(
                exports["files"], ([16, 6, 36], [14, 6.5, 10]), strict=True
            ):
                assert record["orientation"]["build_axis"] == "X"
                assert all(
                    abs(x - y) <= 0.001
                    for x, y in zip(record["dimensions_mm"], expected, strict=True)
                )
            print(exports)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo", required=True, type=Path, help="Absolute file to edit in the open Blender window"
    )
    asyncio.run(exercise(parser.parse_args().demo.resolve(strict=True)))
