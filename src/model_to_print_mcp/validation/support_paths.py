"""Match removable Blender solids to positive model extrusion on the final plate."""

import math

from ..bridge_evidence import MODEL_PATHS, deposits
from .sections import instances
from .slice import SliceError


def crosses(bead, center, radius):
    """The inscribed circle stays inside the post under any plate rotation."""
    delta = bead.end - bead.start
    t = min(1, max(0, ((center - bead.start) / delta).real))
    return abs(bead.start + t * delta - center) < radius


def verify_posts(parts, plans, lines, layer_mm):
    probes = []
    evidence = {}
    for label, obj in parts.items():
        if obj.name not in plans:
            continue
        plan = plans[obj.name]
        if not math.isclose(layer_mm, plan["layer_mm"], abs_tol=0.0001):
            raise SliceError(f"{obj.name}: recheck supports at {layer_mm:g} mm layer height.")
        results = evidence[obj.name] = []
        for post in plan["posts"]:
            center = obj.xy(post["center_mm"])
            sample = {
                "name": post["name"],
                "plate_xy_mm": [round(center.real, 3), round(center.imag, 3)],
                "target_z_mm": post["target_z_mm"],
                "remove_toward": post["remove_toward"],
                "layer_mm": layer_mm,
                "build_axis": plan["build_axis"],
                "layers": 0,
            }
            results.append(sample)
            probes.append((label, center, post, sample))
    if not probes:
        return evidence
    last = 0
    for layer, z, paths in deposits(lines, inherit_outer=True):
        if z is None or not math.isfinite(z) or z <= last:
            raise SliceError("Missing or invalid support layer height.")
        middle = (z + last) / 2
        last = z
        material = {}
        for label, feature, beads in paths:
            if feature and feature.startswith("support") and beads:
                raise SliceError("Unexpected slicer-generated supports.")
            if feature in MODEL_PATHS:
                material.setdefault(label, []).extend(beads)
        for label, center, post, sample in probes:
            if middle >= post["target_z_mm"]:
                if "overhang_layer" not in sample and any(
                    crosses(b, center, post["half_width_mm"]) for b in material.get(label, ())
                ):
                    sample["overhang_layer"] = layer
                continue
            if not post["base_mm"] <= middle < post["top_mm"]:
                continue
            if not any(crosses(b, center, post["half_width_mm"]) for b in material.get(label, ())):
                raise SliceError(
                    f"{post['name']}: missing model extrusion beneath target at "
                    f"plate XY {sample['plate_xy_mm']}, layer {layer}, Z {z:g} mm."
                )
            sample.setdefault("first_layer", layer)
            sample.update(last_layer=layer, last_z_mm=z, layers=sample["layers"] + 1)
    for _, _, post, sample in probes:
        if (
            not sample["layers"]
            or sample["last_z_mm"] < post["top_mm"] - layer_mm
            or sample.get("overhang_layer", 0) <= sample["last_layer"]
        ):
            raise SliceError(f"Incomplete extrusion beneath {post['name']}.")
    return evidence


def plate_supports(archive, plate, origin, plans, path, layer_mm):
    with path.open(encoding="utf8") as stream:
        return verify_posts(instances(archive, plate, origin), plans, stream, layer_mm)
