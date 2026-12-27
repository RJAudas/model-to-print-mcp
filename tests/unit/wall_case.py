"""Small Studio fixtures with independent project and plate coordinate systems."""

import json
import math
from zipfile import ZipFile

PROFILE = [(0, 0), (16, 0), (16, 3), (3, 3), (3, 12), (0, 12)]


def project(folder, plates=1, *, origins=None, count=4, studio=False, sections=None):
    origins = origins or [(0, 0), (218.75, -76.125)][:plates]
    path = folder / "part.3mf"
    height = count * 0.2
    sections = sections or [(0, PROFILE), (height, PROFILE)]
    vertices = "".join(
        f'<vertex x="{x}" y="{y}" z="{z}"/>' for z, profile in sections for x, y in profile
    )
    sides = []
    n = len(sections[0][1])
    for level in range(len(sections) - 1):
        for k in range(n):
            i, j = level * n + k, level * n + (k + 1) % n
            sides.extend([(i, j, j + n), (i, j + n, i + n)])
    triangles = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in sides)
    items = objects = ""
    config = "<config>"
    sliced = []
    for i, (x, y) in enumerate(origins, 1):
        name = f"part-{i}.stl" if studio else "angle"
        items += f'<item objectid="{i}" transform="1 0 0 0 1 0 0 0 1 {x + 10} {y + 20} 0"/>'
        objects += f"""<object id="{i}"><mesh>
            <vertices>{vertices}</vertices><triangles>{triangles}</triangles>
            </mesh></object>"""
        config += f'<object id="{i}"><metadata key="name" value="{name}"/></object>'
        config += f"""<plate><metadata key="plater_id" value="{i}"/><model_instance>
            <metadata key="object_id" value="{i}"/><metadata key="instance_id" value="0"/>
            <metadata key="identify_id" value="17"/></model_instance></plate>"""
        box = {"x": 10 + x, "y": 20 + y, "z": 0, "width": 16, "depth": 12, "height": height}
        sliced.append(
            {
                "id": i,
                "warning_message": "",
                "objects": [{"name": name, "id": 93, "bbox": box, "triangle_count": len(sides)}],
            }
        )
    with ZipFile(path, "x") as z:
        z.writestr(
            "3D/3dmodel.model",
            f"<model><resources>{objects}</resources><build>{items}</build></model>",
        )
        z.writestr("Metadata/model_settings.config", config + "</config>")
        z.writestr(
            "Metadata/project_settings.config",
            json.dumps(
                {
                    "nozzle_diameter": ["0.4"],
                    "from": "project",
                    "filament_settings_id": ["PLA"],
                    "printer_settings_id": "Test",
                    "print_settings_id": "Test process",
                    "layer_height": "0.2",
                    "seam_position": "aligned",
                }
            ),
        )
    for plate in sliced:
        i = plate["id"]
        (folder / f"plate_{i}.gcode").write_text(gcode(count=count) + f"\n; plate {i}")
    report = {"return_code": 0, "layer_height": 0.2, "sliced_plates": sliced}
    (folder / "result.json").write_text(json.dumps(report))
    companion(path, studio=studio)
    return path


def tapered_entry(folder, shoulder, *, cut=False):
    """The taper comes closest to the 1 mm fillet at layer 4 (Z midpoint 0.7)."""
    arc = [(4 - math.sin(i * math.pi / 16), 4 - math.cos(i * math.pi / 16)) for i in range(9)]
    sections = [
        (z, [(0, 0), (16, 0), (16, 2), (x, 3), *arc, (3, 12), (0, 12)])
        for z, x in [(0, 10), (0.7, shoulder), (1.4, 10)]
    ]
    path = project(folder, count=7, sections=sections)
    # Concentric quarter-circle extrusions. A small change to the adjacent
    # surface can leave all three wall crossings intact at a stale mark.
    text = gcode("G1 E-1" if cut else "", 1, count=7).replace("G1 Y22.8 E", "G1 Y21.8 E")
    for x, y, radius in [(12.8, 22.8, 1.2), (12.4, 22.4, 1.6)]:
        text = text.replace(f"G1 X{x} Y{y} E.2", f"G1 X14 Y{y} E.2\nG2 X{x} Y24 I0 J{radius} E.2")
    (folder / "plate_1.gcode").write_text(text)
    companion(path)
    return path


def companion(path, *, boxes=None, alter=None, studio=False):
    with ZipFile(path) as z:
        files = {name: z.read(name) for name in z.namelist()}
    for f in path.parent.glob("plate_*.gcode"):
        files["Metadata/" + f.name] = f.read_bytes()
        box = (boxes or {}).get(f.stem, [10, 20, 26, 32])
        part = "part-" + f.stem.split("_")[1] + ".stl" if studio else "angle"
        files[f"Metadata/{f.stem}.json"] = json.dumps(
            {"bbox_objects": [{"id": 34, "name": part, "bbox": box}]}
        ).encode()
    if alter:
        alter(files)
    with ZipFile(path.parent / "slice.3mf", "w") as z:
        for name, payload in files.items():
            z.writestr(name, payload)


def gcode(interrupt="", affected=2, *, count=4):
    lines = [
        f"; total layer number: {count}",
        "; wall_generator = arachne",
        "; enable_support = 0",
        "G90",
        "M83",
    ]
    for i in range(1, count + 1):
        lines.extend(
            [
                "; CHANGE_LAYER",
                f"; Z_HEIGHT: {i * 0.2}",
                "; LAYER_HEIGHT: 0.2",
                "; OBJECT_ID: 17",
                "; FEATURE: Outer wall",
                "; LINE_WIDTH: 0.4",
                "G1 X10.2 Y31.8",
                "G1 X10.2 Y20.2 E.2",
                "G1 X25.8 E.2",
                "G1 Y22.8 E.2",
                "G1 X12.8 Y31.8",
                "G1 X10.2 E.2",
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
