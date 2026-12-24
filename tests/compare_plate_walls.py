"""Opt-in check of the original two-plate slide against a separate single-plate slice."""

import argparse
from pathlib import Path
from unittest.mock import patch

from pydantic import TypeAdapter

from model_to_print_mcp.validation import walls
from model_to_print_mcp.validation.sections import POSITION_TOLERANCE
from model_to_print_mcp.validation.toolpaths import layers

REFERENCE = {"Rail": (200, 400, 800), "Slider": (75, 150, 300)}


def trace(project, folder, marks):
    # Record every layer in the test only. Public reports deliberately cap locations.
    by_layer = []
    check = walls.continuous

    active = None

    def recording_layers(stream, parts):
        nonlocal active
        slider = [k for k, part in parts.items() if part.name == "Slider"]
        if slider:
            assert len(parts) == 1
        for layer in layers(stream, parts):
            if slider:
                active = []
                by_layer.append(
                    (layer.index, layer.top, layer.height, layer.runs[slider[0]], active)
                )
            yield layer
            active = None

    def recording_check(bend, runs, diameter):
        result = check(bend, runs, diameter)
        if active is not None:
            active.append((bend.corner, result))
        return result

    with (
        patch.object(walls, "layers", recording_layers),
        patch.object(walls, "continuous", recording_check),
    ):
        reports = walls.verify_walls(project, folder, marks, require_archive=True)
    assert all(r["status"] == "verified" for r in reports)
    assert len(reports) == len({r["plate"] for r in reports}) == len(marks)
    counts = {
        r["part"]: (r["layers"], r["automatic_checks"], r["requested_checks"]) for r in reports
    }
    assert counts == {name: REFERENCE[name] for name in marks}, counts
    print(counts)
    return by_layer


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("project", "slice_folder", "marks", "solo_project", "solo_folder"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args()
    marks = TypeAdapter(dict[str, walls.Bends]).validate_json(args.marks.read_bytes())
    assert set(marks) == {"Rail", "Slider"}
    pair = trace(args.project, args.slice_folder, marks)
    solo = trace(args.solo_project, args.solo_folder, {"Slider": marks["Slider"]})
    assert len(pair) == len(solo) == 75
    for a, b in zip(pair, solo, strict=True):
        assert a[:4] == b[:4], f"Different height or ordered wall paths at layer {a[0]}"
        assert len(a[4]) == len(b[4]) == 6
        for (p, result), (q, reference) in zip(a[4], b[4], strict=True):
            assert abs(p - q) <= POSITION_TOLERANCE and result == reference, (
                f"Bend mismatch at layer {a[0]}"
            )
    print("All 75 slider layers match the independent slice.")


if __name__ == "__main__":
    main()
