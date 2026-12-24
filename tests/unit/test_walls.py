"""Small synthetic sections and Bambu-style paths. No installed profiles required."""

import json
import math
from zipfile import ZipFile

import pytest

from model_to_print_mcp.validation.bends import automatic, continuous, specified
from model_to_print_mcp.validation.toolpaths import arc, layers
from model_to_print_mcp.validation.walls import InterruptedWall, WallBend, verify_walls

# A 3 mm L, translated by (10,20) on the plate. The inside turn is at (13,23).
PROFILE = [(0, 0), (16, 0), (16, 3), (3, 3), (3, 12), (0, 12)]
MARK = WallBend(before=[4.2, 3], corner=[3, 3], after=[3, 4.2], material_side="left")


def project(folder, plates=1):
    path = folder / "part.3mf"
    vertices = "".join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for z in (0, 0.4) for x, y in PROFILE)
    sides = []
    for i in range(6):
        j = (i + 1) % 6
        sides.extend([(i, j, j + 6), (i, j + 6, i + 6)])
    triangles = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in sides)
    model = f"""<model><resources><object id="1"><mesh>
        <vertices>{vertices}</vertices><triangles>{triangles}</triangles>
        </mesh></object></resources><build><item objectid="1"/></build></model>"""
    config = '<config><object id="1"><metadata key="name" value="angle"/></object>'
    sliced = []
    for i in range(1, plates + 1):
        config += f"""<plate><metadata key="plater_id" value="{i}"/><model_instance>
            <metadata key="object_id" value="1"/><metadata key="instance_id" value="0"/>
            <metadata key="identify_id" value="17"/></model_instance></plate>"""
        box = {"x": 10, "y": 20, "z": 0, "width": 16, "depth": 12, "height": 0.4}
        sliced.append({"id": i, "objects": [{"name": "angle", "bbox": box}]})
        (folder / f"plate_{i}.gcode").write_text(gcode())
    with ZipFile(path, "x") as z:
        z.writestr("3D/3dmodel.model", model)
        z.writestr("Metadata/model_settings.config", config + "</config>")
        z.writestr("Metadata/project_settings.config", json.dumps({"nozzle_diameter": ["0.4"]}))
    (folder / "result.json").write_text(json.dumps({"return_code": 0, "sliced_plates": sliced}))
    return path


def gcode(interrupt="", affected=2):
    lines = ["; total layer number: 2", "G90", "M83"]
    for i in (1, 2):
        lines.extend(
            [
                "; CHANGE_LAYER",
                f"; Z_HEIGHT: {i * 0.2}",
                "; LAYER_HEIGHT: 0.2",
                "; OBJECT_ID: 17",
                "; FEATURE: Outer wall",
                "G1 X16 Y22.8",
                "G1 X12.8 Y22.8 E.2",
                "G1 Y26 E.2",
                "; FEATURE: Inner wall",
                "G1 X16 Y22.4",
                "G1 X12.4 Y22.4 E.2",
                interrupt if i == affected else "",
                "G1 Y26 E.2",
                "; FEATURE: Bridge",
                "; LAYER_HEIGHT: 0.4",
            ]
        )
    return "\n".join(lines)


def test_both_layers_and_local_height_request(tmp_path):
    p = project(tmp_path)
    mark = MARK.model_copy(update={"z_range_mm": (0.2, 0.4)})
    (report,) = verify_walls(p, tmp_path, {"angle": [mark]})
    assert report["minimum_confirmed_walls"] == 2 and report["layers"] == 2
    assert report["locations"] == [{"plate_xy_mm": [13, 23], "first_layer": 1, "last_layer": 2}]
    assert report["automatic_checks"] == 2 and report["requested_checks"] == 1
    with pytest.raises(ValueError, match="No layer"):
        verify_walls(p, tmp_path, {"angle": [MARK.model_copy(update={"z_range_mm": (0, 0.01)})]})
    with pytest.raises(ValueError, match="missing part"):
        verify_walls(p, tmp_path, {"absent": [MARK]})


@pytest.mark.parametrize(
    "cut",
    [
        "G0 X12.4 Y22.4",
        "G1 E-.05",
        "G1 X12.4 Y22.4 E0",
        "; WIPE_START\n; WIPE_END",
        "; FEATURE: Gap infill",
        "; FEATURE: Inner wall",
        "; stop printing object, unique label id: 17",
        "T1",
        "G1 X1 E1\nG1 X12.4 E1",
    ],
)
def test_interruptions_block_second_plate(tmp_path, cut):
    p = project(tmp_path, 2)
    (tmp_path / "plate_2.gcode").write_text(gcode(cut))
    with pytest.raises(InterruptedWall, match=r"Plate 2, angle, layer 2.*inner wall"):
        verify_walls(p, tmp_path)


def test_missing_plate_is_not_a_pass(tmp_path):
    p = project(tmp_path, 2)
    file = tmp_path / "result.json"
    data = json.loads(file.read_text())
    data["sliced_plates"].pop()
    file.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="all project plates"):
        verify_walls(p, tmp_path)


def test_first_layer_seam_and_missing_last_layer(tmp_path):
    p = project(tmp_path)
    f = tmp_path / "plate_1.gcode"
    f.write_text(gcode("G1 E-1", 1))
    with pytest.raises(InterruptedWall, match="layer 1"):
        verify_walls(p, tmp_path)
    f.write_text(gcode().rsplit("; CHANGE_LAYER", 1)[0])
    with pytest.raises(ValueError, match="incomplete Studio layers"):
        verify_walls(p, tmp_path)


def test_missing_or_incorrect_label_and_absolute_extrusion(tmp_path):
    p = project(tmp_path)
    for text in [
        gcode().replace("17", "18"),
        gcode().replace("M83", "M82"),
        gcode().replace("; OBJECT_ID: 17", ""),
    ]:
        (tmp_path / "plate_1.gcode").write_text(text)
        with pytest.raises(ValueError, match="label"):
            verify_walls(p, tmp_path)


def test_runs_do_not_link_labels():
    data = gcode("; start printing object, unique label id: 18\n; FEATURE: Inner wall")
    layer = list(layers(data.splitlines(), {"17", "18"}))[-1]
    assert len(layer.runs["17"][-1][1]) == 2 and len(layer.runs["18"][0][1]) == 2


def test_rounded_rotated_and_separate_roots():
    # Two unequal arms. The first inside corner has a 1 mm fillet.
    loop = [0j, 12 + 0j, 12 + 10j, 9 + 10j]
    loop.extend(
        8 + 4j + complex(math.cos(t), -math.sin(t)) for t in (i * math.pi / 16 for i in range(9))
    )
    loop.extend([2 + 3j, 2 + 10j, 0 + 10j])
    for k in (0, 7):
        rotated = [p * 1j + 10 for p in (loop[k:] + loop[:k])]
        probes = list(automatic(rotated, 0.4))
        assert len(probes) == 2
        assert sorted(round(b.corner.imag, 2) for b in probes) == [2, 8.71]


def test_reverse_extrusion_and_duplicate_paths():
    bend = specified(2 + 0j, 0j, 2j, "left", 0.4)

    def path(d):
        return [3 - d * 1j, complex(-d, -d), -d + 3j]

    outer = ("Outer wall", path(0.2))
    assert continuous(bend, [outer, ("Inner wall", path(0.6)[::-1])], 0.4) is None
    assert "overlap" in continuous(bend, [outer, ("Inner wall", path(0.2))], 0.4)
    assert "inner" in continuous(bend, [outer, outer, ("Gap infill", path(0.6))], 0.4)
    assert "outer" in continuous(bend, [("Inner wall", path(0.6))], 0.4)


def test_wall_arcs_and_invalid_radius():
    points = list(arc((1, 0), (0, 1), {"I": -1}, False))
    assert points[-1] == (0, 1) and all(math.isclose(math.hypot(*p), 1) for p in points)
    with pytest.raises(ValueError):
        list(arc((1, 0), (0, 4), {"I": -1}, False))
