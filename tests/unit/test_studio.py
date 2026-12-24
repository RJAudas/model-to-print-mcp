import json
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import pytest

from model_to_print_mcp.studio import editable, validate_slice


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
    (tmp_path / "result.json").write_text(json.dumps({"return_code": 0, "sliced_plates": plates}))
    if fault == "none":
        assert validate_slice(tmp_path, records) == 2
    else:
        with pytest.raises(ValueError):
            validate_slice(tmp_path, records)
