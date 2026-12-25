import xml.etree.ElementTree as ET
from zipfile import ZipFile

import pytest

from model_to_print_mcp.process import Coupon, prepare
from model_to_print_mcp.studio import editable, reference_coupon, validate_slice


@pytest.fixture
def slide():
    inputs = {
        "machine": {"name": "Bambu Lab P3C 0.4 nozzle", "nozzle_diameter": ["0.4"]},
        "filament": {"name": "Bambu PLA Basic @BBL P3C"},
        "process": {
            "type": "process",
            "name": "0.20mm Standard @BBL P3C",
            "curr_bed_type": "Textured PEI Plate",
            "layer_height": "0.2",
            "initial_layer_line_width": "0.5",
            "elefant_foot_compensation": "0.18",
        },
    }

    def record(key, dims, area, at, widths):
        return {
            "id": key,
            "triangles": 28,
            "dimensions_mm": dims,
            "orientation": {
                "build_axis": "X",
                "section_rise_axis": "Y",
                "end_face_mm2": area,
                "shoulders": [{"at_mm": at, "root_widths_mm": widths}],
            },
        }

    records = [
        record("1", [16, 6, 36], 64, 2, [6]),
        record("2", [14, 6.50000024, 10], 55.400002, 4.00000024, [1.55000019] * 2),
    ]
    parts = {"1": {"slide": "pair", "role": "rail"}, "2": {"slide": "pair", "role": "carriage"}}
    return records, parts, inputs


def test_first_layer_follows_measured_carriage_section(slide):
    records, parts, inputs = slide
    process = inputs["process"]
    wide = reference_coupon(records[::-1], parts, inputs)
    assert wide is Coupon.GAP_030
    settings = prepare(process, coupon=wide)
    assert settings["seam_position"] == "back"
    assert settings["initial_layer_line_width"] == "0.4"
    assert settings["elefant_foot_compensation"] == "0.04"
    assert process["elefant_foot_compensation"] == "0.18"
    cap = records[1]["orientation"]
    cap["end_face_mm2"] = 56
    cap["shoulders"][0]["root_widths_mm"] = [1.625, 1.625]
    standard = reference_coupon(records, parts, inputs)
    assert standard is Coupon.GAP_025
    assert prepare(process, coupon=standard) == prepare(process, coupon=True)
    assert prepare(process, coupon=standard)["elefant_foot_compensation"] == "0.08"


@pytest.mark.parametrize(
    "variation", ["arm", "shape", "length", "pair", "nozzle", "bed", "material"]
)
def test_no_first_layer_calibration_for_other_parts_and_profiles(slide, variation):
    records, parts, inputs = slide
    cap = records[1]["orientation"]
    if variation == "arm":
        cap["shoulders"][0]["root_widths_mm"][0] = 1.56
    elif variation == "shape":
        cap["end_face_mm2"] = 55.5
    elif variation == "length":
        records[0]["dimensions_mm"][2] = 40
    elif variation == "pair":
        parts["1"]["slide"] = "other"
    elif variation == "nozzle":
        inputs["machine"]["nozzle_diameter"] = ["0.6"]
    elif variation == "bed":
        inputs["process"]["curr_bed_type"] = "Other"
    else:
        inputs["filament"]["name"] = "Other"
    assert reference_coupon(records, parts, inputs) is None


def test_editable_keeps_model_but_not_slice(tmp_path):
    source, target = tmp_path / "sliced.3mf", tmp_path / "project.3mf"
    with ZipFile(source, "x") as z:
        z.writestr("3D/3dmodel.model", b"model")
        z.writestr(
            "Metadata/model_settings.config",
            '<config><plate><metadata key="gcode_file" value="Metadata/plate_1.gcode"/></plate></config>',
        )
        z.writestr("Metadata/plate_1.gcode", b"not for release")
        z.writestr("Metadata/plate_1.gcode.md5", b"checksum")
        z.writestr("Metadata/_rels/model_settings.config.rels", b"reference")
        z.writestr("Metadata/slice_info.config", "<config><header/><plate/></config>")
    editable(source, target)
    with ZipFile(target) as z:
        assert z.read("3D/3dmodel.model") == b"model"
        assert not any(n.endswith((".gcode", ".md5", ".rels")) for n in z.namelist())
        assert b"plate_1.gcode" not in z.read("Metadata/model_settings.config")
        assert ET.fromstring(z.read("Metadata/slice_info.config")).find("plate") is None


@pytest.mark.parametrize("fault", ["skipped", "pose", "duplicate", "warning", "wall", "none"])
def test_reopen_checks_all_plates(tmp_path, fault):
    records = []
    plates = []
    for i in (1, 2):
        name = f"part-{i}.stl"
        records.append({"path": f"pair/{name}", "triangles": 12, "dimensions_mm": [4, 5, 7]})
        box = {"width": 5, "depth": 4, "height": 7, "z": 0}
        obj = {"name": name, "triangle_count": 12, "bbox": box}
        plates.append({"id": i, "warning_message": "", "objects": [obj]})
        wall = "classic" if i == 2 and fault == "wall" else "arachne"
        (tmp_path / f"plate_{i}.gcode").write_text(f"; wall_generator = {wall}\n")
    if fault == "warning":
        plates[-1]["warning_message"] = "unexpected issue"
    if fault == "duplicate":
        plates[-1]["objects"] = plates[0]["objects"]
    if fault == "skipped":
        plates[-1]["objects"] = []
    if fault == "pose":
        box.update(depth=7, height=4)
    if fault == "none":
        assert list(validate_slice(tmp_path, records, plates)) == plates
    else:
        with pytest.raises(ValueError):
            list(validate_slice(tmp_path, records, plates))
