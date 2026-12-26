"""Straight-line fit probes in the checked assembly's world coordinates."""

import math
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Distance = Annotated[float, Field(ge=0.001, le=10000, allow_inf_nan=False)]
THRESHOLD = 1e-4


class FitReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exit_side: Literal["reverse", "forward"] = "reverse"
    exit_step_mm: Distance | None = None
    lift_axis: Literal["X", "Y", "Z"] | None = None
    probe_limit_mm: Distance = 1
    probe_step_mm: Distance = 0.05
    nominal_gap_mm: float | None = Field(
        default=None, ge=0, le=10000, allow_inf_nan=False, description="Design gap per side."
    )
    section_mm: float | None = Field(
        default=None, allow_inf_nan=False, description="World coordinate on the travel axis."
    )


def plan(options, request, parts, count):
    """Budget before allocating. The primary sweep already measures zero for all probes."""
    axis, moving, fixed = request["axis"], request["moving"], request["fixed"]
    lift = options.lift_axis or ("Y" if axis[-1] == "Z" else "Z")
    if lift == axis[-1]:
        raise ValueError("Choose a lift axis perpendicular to travel.")
    side = next(a for a in "XYZ" if a not in (axis[-1], lift))

    # Clear the entire set of obstacles by one millimeter along the withdrawal axis.
    i = "XYZ".index(axis[-1])
    sign = 1 if options.exit_side == "forward" else -1
    positive = (sign > 0) != axis.startswith("-")
    lo, hi = parts[moving]["bounds_mm"]
    bounds = [parts[k]["bounds_mm"] for k in fixed]
    span = (
        max(b[1][i] for b in bounds) - lo[i] if positive else hi[i] - min(b[0][i] for b in bounds)
    )
    extent = max(0, span) + 1
    if not extent <= 10000:
        raise ValueError("Removal would exceed 10000 mm. Check the obstacles and exit side.")
    exit_step = options.exit_step_mm or request["step_mm"]
    probes = {}
    for name, direction, distance, step in (
        ("removal", axis, sign * extent, exit_step),
        ("side_positive", side, options.probe_limit_mm, options.probe_step_mm),
        ("side_negative", "-" + side, options.probe_limit_mm, options.probe_step_mm),
        ("lift", lift, options.probe_limit_mm, options.probe_step_mm),
    ):
        delta = Decimal(str(step))
        n = math.ceil(abs(Decimal(str(distance))) / delta)
        count += n
        if count * len(fixed) > 512:
            raise ValueError(
                "At most 512 part comparisons including removal and play probes. "
                "Check the exit step, probe step and probe limit."
            )
        if distance < 0:
            delta = -delta
        offsets = [float(j * delta) for j in range(1, n)] + [distance]
        probes[name] = {"axis": direction, "offsets": offsets}
    return probes


def status(sample, fixed):
    volumes = sample["overlap_mm3"]
    if set(volumes) != set(fixed) or any(
        v is not None and (type(v) not in (int, float) or not math.isfinite(v) or v < 0)
        for v in volumes.values()
    ):
        raise ValueError("Invalid fit probe volumes.")
    if None in volumes.values():
        return "inconclusive"
    return "overlap" if max(volumes.values()) > THRESHOLD else "clear"


def path(samples, fixed):
    first = None
    uncertain = []
    for s in samples:
        state = status(s, fixed)
        if state == "inconclusive":
            uncertain.append(s["mm"])
        if first is None and any(
            v is not None and v > THRESHOLD for v in s["overlap_mm3"].values()
        ):
            first = s["mm"]
    return {
        "from_mm": samples[0]["mm"],
        "to_mm": samples[-1]["mm"],
        "first_blocked_mm": first,
        "inconclusive_mm": uncertain,
        "passed": first is None and not uncertain,
    }


def measure(options, probes, samples, zero, fixed):
    """Only the consecutive clear samples from the assembled pose count toward play."""
    if not isinstance(samples, dict) or set(samples) != set(probes):
        raise ValueError("Missing fit probe.")
    for name, probe in probes.items():
        series = samples[name]
        if len(series) != len(probe["offsets"]) or any(
            type(s["mm"]) not in (float, int) or s["mm"] != mm
            for s, mm in zip(series, probe["offsets"], strict=True)
        ):
            raise ValueError("Incomplete fit probe.")
    removal = [zero, *samples["removal"]]
    play = {}
    for name in ("side_positive", "side_negative", "lift"):
        series = samples[name]
        summary = path([zero, *series], fixed)
        clear = None
        for s in [zero, *series]:
            if status(s, fixed) != "clear":
                break
            clear = s["mm"]
        play[name] = {
            "axis": probes[name]["axis"],
            "last_clear_mm": clear,
            "first_overlap_mm": summary["first_blocked_mm"],
            "inconclusive_mm": summary["inconclusive_mm"],
            "limit_reached": summary["passed"],
            "samples": series,
        }
    out = path(removal, fixed)
    return {
        "passed": out["passed"] and not any(p["inconclusive_mm"] for p in play.values()),
        "axis": probes["removal"]["axis"],
        "removal": out,
        "insertion": path(removal[::-1], fixed),
        "removal_samples": removal,
        "nominal_gap_per_side_mm": options.nominal_gap_mm,
        "probe_step_mm": options.probe_step_mm,
        "probe_limit_mm": options.probe_limit_mm,
        "play": play,
        "threshold_mm3": THRESHOLD,
        "scope": (
            "Nominal gap is supplied design intent. Play is sampled displacement from rest "
            "up to the first overlap or uncertainty. Insertion reverses the removal samples. "
            "Clear samples can include contact. Continuous clearance, printed fit, friction "
            "and retention remain untested."
        ),
    }
