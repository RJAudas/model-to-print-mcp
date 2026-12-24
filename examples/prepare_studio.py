"""Resolve installed Bambu Studio system profiles into a new private folder."""

import argparse
import json
from pathlib import Path


def resolve(path, seen=()):
    if path in seen or path.name != path.resolve().name:
        raise ValueError("Invalid profile chain.")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    parent = data.pop("inherits", None)
    names = ([parent] if parent else []) + data.pop("include", [])
    merged = {}
    for name in names:
        merged.update(resolve(path.with_name(name + ".json"), (*seen, path)))
    return {**merged, **data}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("studio", type=Path, help="Trusted Bambu Studio executable")
    parser.add_argument("output", type=Path, help="New private folder outside the checkout")
    parser.add_argument("--machine", default="Bambu Lab P3C 0.4 nozzle")
    parser.add_argument("--process", default="0.20mm Standard @BBL P3C")
    parser.add_argument("--filament", default="Bambu PLA Basic @BBL P3C")
    parser.add_argument("--plate", default="Textured PEI Plate")
    args = parser.parse_args()
    profiles = args.studio.resolve(strict=True).parent / "resources/profiles/BBL"
    resolved = {}
    for kind in ("machine", "process", "filament"):
        name = getattr(args, kind)
        data = resolve(profiles / kind / (name + ".json"))
        if data.get("type") != kind or data.get("name") != name:
            raise ValueError("Confirm the installed profile names.")
        resolved[kind] = data
    resolved["process"]["curr_bed_type"] = args.plate
    args.output.mkdir()
    for kind, data in resolved.items():
        (args.output / (kind + ".json")).write_text(json.dumps(data), encoding="utf8")


if __name__ == "__main__":
    main()
