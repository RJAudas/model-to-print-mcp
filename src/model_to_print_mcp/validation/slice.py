"""Check Studio's success envelope before interpreting any part of a slice."""

import json
import sys


class SliceError(ValueError):
    """A diagnostic safe to return without Studio's raw text or local paths."""


def require_output(path, label, since):
    try:
        info = path.stat()
        if path.is_file() and not path.is_symlink() and info.st_size and info.st_mtime_ns >= since:
            return info.st_mtime_ns
    except OSError:
        pass
    raise SliceError(f"Missing, empty or stale {label}. Use fresh Studio output.")


def positive_height(value):
    # The CLI writes a JSON number. Resolved presets store the same setting as text.
    return type(value) in (float, int) and 0 < value <= sys.float_info.max


def read_report(folder, since=0):
    path = folder / "result.json"
    require_output(path, "Studio report", since)
    try:
        data = json.loads(path.read_bytes())
    except (OSError, ValueError, RecursionError):
        raise SliceError("Cannot read the Studio report.") from None
    if not isinstance(data, dict) or type(data.get("return_code")) is not int:
        raise SliceError("Missing or invalid Studio return status.")
    if code := data["return_code"]:
        raise SliceError(f"Studio rejected the slice (code {code}).")
    if not positive_height(data.get("layer_height")):
        raise SliceError("Invalid Studio layer height.")
    if not isinstance(data.get("sliced_plates"), list) or not data["sliced_plates"]:
        raise SliceError("Missing Studio plate results.")
    return data
