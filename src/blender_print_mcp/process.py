"""Make a separate Bambu Studio process JSON. No changes to installed presets."""

import argparse
import json
from pathlib import Path

PRINT_DEFAULTS = {
    "wall_generator": "arachne",
    "wall_loops": "2",
    "enable_support": "1",
    "enable_prime_tower": "1",
}

# Only for the supplied full-size coupon, 0.4 mm nozzle and 0.20 mm layers.
# The jaws open toward -Y so a rear seam lands on the solid back.
COUPON = {
    "seam_position": "back",
    "top_one_wall_type": "not apply",
    "only_one_wall_first_layer": "0",
    "initial_layer_line_width": "0.4",
    "elefant_foot_compensation": "0.08",
}


def prepare(profile, *, coupon=False):
    if profile.get("type") != "process" or profile.get("inherits") or profile.get("include"):
        raise ValueError("Supply a resolved Bambu Studio process JSON.")
    settings = {**profile, **PRINT_DEFAULTS}
    settings["wall_loops"] = str(max(int(profile.get("wall_loops", 2)), 2))
    if coupon:
        if float(profile["layer_height"]) != 0.2:
            raise ValueError("Use the 0.20 mm process for the reference coupon.")
        settings.pop("only_one_wall_top", None)
        settings.update(COUPON)
    return settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--coupon", action="store_true", help="Apply demo-specific changes too.")
    args = parser.parse_args()
    profile = json.loads(args.source.read_text(encoding="utf-8-sig"))
    result = prepare(profile, coupon=args.coupon)
    with args.destination.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)


if __name__ == "__main__":
    main()
