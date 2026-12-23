"""Validate binary STL content independently, before releasing the complete batch."""

import math
import re
import struct
from pathlib import PureWindowsPath


def output_path(root, name):
    if (
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", name)
        or PureWindowsPath(name).is_reserved()
    ):
        raise ValueError("Choose one simple folder name, not a path or Windows device.")
    path = root / name
    if path.exists() or path.is_symlink() or path.is_junction() or path.resolve().parent != root:
        raise ValueError("Refusing overwrite or path outside output root.")
    return path


def verify(path, expected):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing regular STL file.")
    lo = [math.inf] * 3
    hi = [-math.inf] * 3
    with path.open("rb") as fp:
        head = fp.read(84)
        if len(head) != 84:
            raise ValueError("Truncated STL.")
        n = struct.unpack_from("<I", head, 80)[0]
        if not n or n != expected["triangles"] or path.stat().st_size != 84 + 50 * n:
            raise ValueError("Unexpected triangle count or length.")
        for _ in range(n):
            tri = struct.unpack("<12fH", fp.read(50))
            if not all(math.isfinite(v) for v in tri[:12]):
                raise ValueError("Non-finite geometry.")
            for idx, x in enumerate(tri[3:12]):
                j = idx % 3
                lo[j] = min(lo[j], x)
                hi[j] = max(hi[j], x)
    dims = [b - a for a, b in zip(lo, hi)]
    for actual, wanted in zip((lo, hi, dims), [*expected["bounds_mm"], expected["dimensions_mm"]]):
        if len(wanted) != 3 or not all(abs(a - b) <= 0.001 for a, b in zip(actual, wanted)):
            raise ValueError("STL scale or bounds mismatch.")
    return {"dimensions_mm": dims, "triangles": n}
