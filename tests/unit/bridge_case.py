"""Two independent plate origins, both printing Studio object label 17."""

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

import wall_case

from model_to_print_mcp import bridge_trials
from model_to_print_mcp.bridge_project import MODEL, SETTINGS

RAIL = "part-1.stl"
SLIDER = "part-2.stl"
MARK = {"before": [4.2, 3], "corner": [3, 3], "after": [3, 4.2], "material_side": "left"}
CRITERIA = {
    "part": RAIL,
    "layer": 2,
    "material": "PLA",
    "process": "Test process",
    "max_span_mm": 5,
    "fit": "clear",
    "load": "clear",
    "surface": "clear",
    "bends": {RAIL: [MARK], SLIDER: [MARK]},
}


def project(folder):
    folder.mkdir()
    sample = wall_case.project(folder, 2, studio=True)
    with ZipFile(sample) as z:
        files = {name: z.read(name) for name in z.namelist()}
    files[SETTINGS] = json.dumps(json.loads(files[SETTINGS]) | {"wall_loops": "3"})
    target = folder / "editable.3mf"
    save(target, files)
    return target


def save(path, files):
    with ZipFile(path, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)


def rail_paths(span):
    # The lower pads extend another 0.20 mm at their round ends. Two G1
    # commands cross one gap. Neither command alone measures the bridge.
    layers = wall_case.gcode().split("; CHANGE_LAYER")
    for index in range(1, len(layers)):
        layers[index] = layers[index].replace("; OBJECT_ID:", f"G1 Z{index * 0.2}\n; OBJECT_ID:")
    layers[1] += f"""
; FEATURE: Sparse infill
G1 X14.5 Y21.5
G1 X{19.8 - span / 2} E.3
G1 X{20.2 + span / 2}
G1 X25.5 E.3
"""
    layers[2] += """
; FEATURE: Internal Bridge
G1 X15 Y21.5
G1 X20 E.3
G1 X25 E.3
"""
    layers[3] += """
; FEATURE: Internal solid infill
G1 X14.5 Y21.5
G1 X25.5 E.3
"""
    return "; CHANGE_LAYER".join(layers)


class Studio:
    """Stand in for the executable only. Read each actual candidate and supply fresh outputs."""

    def __init__(self, monkeypatch, spans, edit=None):
        self.calls = []
        self.spans = iter(spans)
        self.edit = edit
        monkeypatch.setenv("MODEL_TO_PRINT_STUDIO", str(Path(__file__).resolve()))
        monkeypatch.delenv("BLENDER_PRINT_STUDIO", raising=False)
        monkeypatch.setattr(bridge_trials, "run", self.run)

    def run(self, studio, work, folder, args, deadline):
        assert args[:-1] == ["--arrange", "0", "--slice", "0", "--export-3mf", "slice.3mf"]
        with ZipFile(args[-1]) as z:
            files = {name: z.read(name) for name in z.namelist()}
        settings = json.loads(files[SETTINGS])
        root = ET.fromstring(files[MODEL])

        def count(number):
            node = root.find(f"object[@id='{number}']/metadata[@key='wall_loops']")
            return int(node.get("value") if node is not None else settings["wall_loops"])

        self.calls.append((count(1), count(2), int(settings["wall_loops"])))
        path = wall_case.project(folder, 2, studio=True)
        save(path, files)
        report = folder / "result.json"
        result = json.loads(report.read_bytes())
        result["wall_loops"] = int(settings["wall_loops"])
        result["sliced_plates"].reverse()
        for plate in result["sliced_plates"]:
            plate.update(
                total_predication=60 * count(plate["id"]),
                filaments=[{"total_used_g": count(plate["id"])}],
            )
        (folder / "plate_1.gcode").write_text(rail_paths(next(self.spans)))
        if self.edit:
            self.edit(count(1), folder, result, files)
        report.write_text(json.dumps(result))
        wall_case.companion(path, studio=True, alter=lambda contents: contents.update(files))
