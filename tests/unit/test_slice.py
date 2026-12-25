"""A failed Studio report must stop both offline consumers before any path checks."""

import json
import os
import sys

import pytest
from wall_case import project

from model_to_print_mcp.process import Coupon
from model_to_print_mcp.validation import coupon, walls


@pytest.mark.parametrize("code", [-100, -18])
@pytest.mark.parametrize("module", [coupon, walls])
def test_rejection_cli(tmp_path, monkeypatch, capsys, module, code):
    path = project(tmp_path)
    report = {"return_code": code, "layer_height": 0, "error_string": "private-sentinel"}
    (tmp_path / "result.json").write_text(json.dumps(report))
    args = [str(path)] if module is walls else []
    monkeypatch.setattr(sys, "argv", ["check", *args, str(tmp_path)])
    with pytest.raises(SystemExit) as exc:
        module.main()
    captured = capsys.readouterr()
    assert exc.value.code == 1 and not captured.out
    assert str(code) in captured.err
    assert not any(
        s in captured.err for s in ("Traceback", "sentinel", str(tmp_path), "sliced_plates")
    )


@pytest.mark.parametrize(
    "field,value",
    [("layer_height", v) for v in (0, -1, True, None, "0.2", float("nan"), float("inf"))]
    + [("return_code", v) for v in (False, None, 0.0, "0")],
)
def test_invalid_success_fields(tmp_path, field, value):
    path = project(tmp_path)
    result = tmp_path / "result.json"
    data = json.loads(result.read_bytes())
    if value is None:
        del data[field]
    else:
        data[field] = value
    result.write_text(json.dumps(data))
    for check in (coupon.check, lambda f: walls.verify_walls(path, f)):
        with pytest.raises(ValueError, match="height" if field == "layer_height" else "status"):
            check(tmp_path)


@pytest.mark.parametrize("filename", ["result.json", "slice.3mf", "plate_2.gcode"])
def test_outputs_predating_project_cannot_verify(tmp_path, filename):
    path = project(tmp_path, 2)
    os.utime(tmp_path / filename, (100000, 100000))
    with pytest.raises(ValueError, match="stale|fresh"):
        walls.verify_walls(path, tmp_path)


@pytest.mark.parametrize("plates", [None, {}, [], [None], [{"id": 1, "objects": 3}]])
def test_malformed_plate_data_refused_before_analysis(tmp_path, plates, monkeypatch):
    path = project(tmp_path)
    data = {"return_code": 0, "layer_height": 0.2, "sliced_plates": plates}
    (tmp_path / "result.json").write_text(json.dumps(data))

    def unexpected(*args):
        pytest.fail("Malformed report reached path checks")

    monkeypatch.setattr("model_to_print_mcp.validation.placement.slice_candidates", unexpected)
    monkeypatch.setattr(coupon, "wall_runs", unexpected)
    with pytest.raises(ValueError):
        walls.verify_walls(path, tmp_path)
    with pytest.raises(ValueError):
        coupon.check(tmp_path)


def test_full_coupon_and_plate_coverage(tmp_path):
    # Independent paths across the two cuts at each root, mirrored about X = 0.
    boxes = [
        {"x": -7, "y": 0, "z": 0, "width": 14, "depth": 6.5, "height": 10},
        {"x": -8, "y": 0, "z": 0, "width": 16, "depth": 6, "height": 36},
    ]
    plate = {
        "id": 1,
        "objects": [{"bbox": b} for b in boxes],
        "warning_message": "",
        "feature_type_times": {},
    }
    lines = ["M83"]
    for layer in range(180):
        lines.extend(["; CHANGE_LAYER", "; start printing object"])
        for side in (-1, 1):
            for wall in ("Inner wall", "Outer wall"):
                lines.extend(
                    [
                        f"; FEATURE: {wall}",
                        f"G1 X{side * 3} Y3.5",
                        "G1 Y1.5 E1",
                        f"G1 X{side * 4.6} E1",
                    ]
                )
                if layer < 50:
                    lines.extend(
                        [
                            f"G1 X{side * 5.2} Y2.8",
                            "G1 Y4.4 E1",
                            f"G1 X{side * 4.2} E1",
                        ]
                    )
    (tmp_path / "plate_1.gcode").write_text("\n".join(lines))
    for plates in ([plate], [], [dict(plate, id=2)], [plate, plate], [dict(plate, objects=[{}])]):
        data = {"return_code": 0, "layer_height": 0.2, "sliced_plates": plates}
        (tmp_path / "result.json").write_text(json.dumps(data))
        if plates == [plate]:
            assert coupon.check(tmp_path) == {}
            assert coupon.check(tmp_path, coupon=Coupon.GAP_030) == {}
            # On the sloped flank the 0.30 mm probe starts at X = 4.925.
            # A path at 4.9 reaches the old cut but misses the new one.
            gcode = tmp_path / "plate_1.gcode"
            path = gcode.read_text()
            gcode.write_text(path.replace("X5.2 Y2.8", "X4.9 Y2.8", 1))
            assert coupon.check_paths(tmp_path, plate, Coupon.GAP_025) == {}
            assert coupon.check_paths(tmp_path, plate, Coupon.GAP_030) == {
                "carriage right Inner wall": [1]
            }
            os.utime(tmp_path / "result.json", (100000, 100000))
            with pytest.raises(ValueError, match="stale"):
                coupon.check(tmp_path)
        else:
            with pytest.raises(ValueError, match="plate"):
                coupon.check(tmp_path)
