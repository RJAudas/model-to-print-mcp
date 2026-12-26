"""Offline Blender side of the test pipe. Only paired with our fixed local harness."""

import json
import os
import sys

import bpy

sys.path.insert(0, os.environ["BLENDER_LAB_ADDON"])
from blender_mcp_addon import mcp_to_blender_server as lab

if not bpy.app.background or bpy.app.online_access or lab._state.sock is not None or lab.use_log:
    raise RuntimeError("Expected offline background Blender without a listener.")

for line in sys.stdin.buffer:
    reply, _ = lab._execute_code_from_request(line)
    if reply.check_fn or lab._state.sock is not None:
        raise RuntimeError("Expected synchronous offline execution.")
    print("\nMTP_REPLY " + json.dumps(reply.response), flush=True)
