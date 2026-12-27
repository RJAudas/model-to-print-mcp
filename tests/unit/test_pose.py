"""Character tool boundaries and evidence on the same live Session as printing."""

import asyncio
import base64
import zlib
from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image
from pydantic import TypeAdapter, ValidationError

from model_to_print_mcp import pose, server
from model_to_print_mcp.lab import program
from model_to_print_mcp.validation.session import Session


@pytest.mark.parametrize(
    "spec,value",
    [
        (pose.Chain, {"name": "leg", "joints_mm": [[0, 0, 1]]}),
        (pose.Chain, {"name": "leg", "joints_mm": [[0, 0, 1], [0, 0, float("nan")]]}),
        (pose.Region, {"low_mm": [0, 0, 0], "high_mm": [1, 0, 3]}),
        (pose.Moves, [{"bone": "hand", "axis": [0, 0, 0], "degrees": 20}]),
        (pose.Moves, [{"bone": "finger", "axis": [1, 0, 0], "degrees": 10, "script": "no"}]),
        (pose.Moves, [{"bone": "hand", "tip_mm": [0, 1, 2], "chain_length": 0}]),
    ],
)
def test_invalid_pose_spec(spec, value):
    with pytest.raises(ValidationError):
        TypeAdapter(spec).validate_python(value)


def test_live_pose_boundary(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_TO_PRINT_STATE", str(tmp_path))
    key = "a" * 32
    calls = []

    class Bridge:
        async def call(self, action, **args):
            assert args.pop("target") == key
            calls.append(action)
            if action == "inspect_pose":
                assert args["views"] == ["front", "right", "top"] and args["prop_ids"] == ["7"]
                picture = {
                    "size": 400,
                    "view": "front",
                    "center_mm": [0, 0, 0],
                    "span_mm": 60,
                    "guides": [["hand", [24, 24], [124, 128]]],
                    "rgb": base64.b64encode(zlib.compress(bytes(480000))).decode(),
                }
                return {"_pictures": [picture], "fit": {"verified": None}}
            assert args["recovery"] == str(tmp_path / "recovery")
            if action == "rig_model":
                assert args["chains"][0]["joints_mm"][0] == [1, 2, 3]
                return {"controls": {"a": {}}, "pose_revision": "b" * 32, "model_ids": ["1"]}
            assert action == "pose_model" and args["moves"][0]["degrees"] == 30
            raise ConnectionError("lost")

    async def exercise():
        service = Session(Bridge())
        service.scene = {"target_id": key}
        service.jobs["print"] = {"parts": {"7": {}}, "motion": {"fingerprints": {"1": "abc"}}}
        service.jobs["other"] = {"parts": {"3": {}}}
        ctx = SimpleNamespace(request_context=SimpleNamespace(lifespan_context=lambda: service))
        result = await server.inspect_pose(ctx, key, ["1"], prop_ids=["7"])
        assert "print" in service.jobs
        assert "_pictures" not in result.structuredContent and len(result.content) == 2
        with Image.open(BytesIO(base64.b64decode(result.content[1].data))) as image:
            assert image.size == (400, 484)
            image.verify()
        historical = service.evidence.find(result.structuredContent["evidence"]["id"])
        assert historical.content[1].data == result.content[1].data and calls == ["inspect_pose"]
        chain = pose.Chain(name="arm", joints_mm=[[1, 2, 3], [1, 3, 3]])
        with pytest.raises(ValueError, match="Inspect"):
            await server.rig_model(ctx, "f" * 32, ["1"], [chain])
        await server.rig_model(ctx, key, ["1"], [chain])
        assert set(service.jobs) == {"other"}
        with pytest.raises(RuntimeError, match="Write outcome unknown"):
            await server.pose_model(
                ctx, key, "2", "b" * 32, [pose.Turn(bone="arm", axis=[0, 0, 1], degrees=30)]
            )
        assert (
            service.scene is None
            and not service.jobs
            and calls == ["inspect_pose", "rig_model", "pose_model"]
        )

    asyncio.run(exercise())
    bundle = program("inspect_pose", {})
    assert (
        "def rig_model(" in bundle and "def pose_model(" in bundle and "def inspect_pose(" in bundle
    )
