"""Opt-in P3C test. Slice unrelated angular, sloped and rounded brackets and a thin control."""

import math
import os
import struct
from pathlib import Path
from tempfile import TemporaryDirectory

from model_to_print_mcp.studio import make_project
from model_to_print_mcp.validation.orientation import orient
from model_to_print_mcp.validation.walls import InterruptedWall


def bracket(path, thickness, shift, radius):
    t = thickness
    profile = [(0, 0), (16, 0), (16, t)]
    if radius:
        # Quarter circle tangent to both inside edges.
        for i in range(9):
            a = i * math.pi / 16
            profile.append((t + radius * (1 - math.sin(a)), t + radius * (1 - math.cos(a))))
    else:
        profile.append((t, t))
    profile.extend([(t, 12), (0, 12)])
    n = len(profile)
    vertices = [(x + shift * z / 4, y, z) for z in (0, 4) for x, y in profile]
    faces = [(0, i + 1, i) for i in range(1, n - 1)]
    faces.extend((n, n + i, n + i + 1) for i in range(1, n - 1))
    for i in range(n):
        j = (i + 1) % n
        faces.extend([(i, j, j + n), (i, j + n, i + n)])
    data = bytearray(80) + struct.pack("<I", len(faces))
    for face in faces:
        data += struct.pack("<12fH", 0, 0, 0, *(k for i in face for k in vertices[i]), 0)
    path.write_bytes(data)
    dims = [16 + shift, 12, 4]
    return {
        "bounds_mm": [[0, 0, 0], dims],
        "dimensions_mm": dims,
        "slide": "",
        "role": "",
        "triangles": len(faces),
    }


def exercise(thickness=3, shift=0, radius=0):
    with TemporaryDirectory() as tmp:
        batch = Path(tmp) / "batch"
        batch.mkdir()
        path = batch / "part-1.stl"
        part = bracket(path, thickness, shift, radius)
        record = dict(orient(path, part, build="Z"), id="1", path=path.name)
        result = make_project(batch, "angle", [record], {"1": part})
        assert result["status"] == "sliced"
        (report,) = result["wall_bends"]
        assert report["automatic_checks"] == 20 and report["minimum_confirmed_walls"] == 2
        assert record["orientation"]["toolpaths_verified"]
        print("PASS", thickness, shift, radius, result["seam_position"], report["automatic_checks"])


if __name__ == "__main__":
    if not all(os.getenv(k) for k in ("MODEL_TO_PRINT_STUDIO", "MODEL_TO_PRINT_PROFILES")):
        raise SystemExit("Set both Studio variables for the P3C reference profiles.")
    exercise()
    exercise(shift=0.8)
    exercise(radius=1)
    try:
        exercise(thickness=0.72)
    except InterruptedWall as exc:
        print("EXPECTED REFUSAL", exc)
    else:
        raise AssertionError("Thin control did not block export")
