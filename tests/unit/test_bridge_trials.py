"""Exercise the private trials through real project, placement and wall checks."""

import json
import xml.etree.ElementTree as ET
from functools import partial
from zipfile import ZipFile

import pytest
import wall_case
from bridge_case import CRITERIA, MARK, RAIL, SLIDER, Studio, project, save

from model_to_print_mcp import bridge_trials
from model_to_print_mcp.bridge_project import MODEL, SETTINGS
from model_to_print_mcp.bridge_trials import Review, assess
from model_to_print_mcp.process import PRINT_DEFAULTS
from model_to_print_mcp.slice_queue import slot


@pytest.fixture
def sample(tmp_path, monkeypatch):
    # No Studio process runs in this fixture. Use a private queue even when CI is busy.
    monkeypatch.setattr(bridge_trials, "slot", partial(slot, root=tmp_path / "queue"))
    return project(tmp_path / "source"), tmp_path / "selected"


def run_case(sample, monkeypatch, spans, edit=None, **options):
    source, destination = sample
    before = source.read_bytes()
    studio = Studio(monkeypatch, spans, edit)
    result = assess(source, destination, Review(**(CRITERIA | options)))
    assert before == source.read_bytes()
    assert PRINT_DEFAULTS["wall_loops"] == "2"
    assert studio.calls == [(3 + i, 3, 3) for i in range(len(spans))]
    if result["status"] == "maker_review":
        assert not destination.exists()
    else:
        saved = json.loads((destination / "assessment.json").read_bytes())
        assert saved == json.loads(json.dumps(result))
        assert (destination / "slice.gcode.3mf").is_file()
    return result


def test_four_on_rail_only_first_acceptable_verified_on_both_plates(sample, monkeypatch):
    source, destination = sample
    result = run_case(sample, monkeypatch, [8, 4])
    assert result["selected_walls"] == 4
    first, last = result["trials"]
    for trial, span in ((first, 8), (last, 4)):
        (path,) = trial["bridge"]["paths"]
        assert path["length_mm"] == 10
        assert path["unsupported_mm"] == pytest.approx(span)
        assert path["start_supported"] and path["end_supported"]
        assert path["above_fraction"] == 1
        assert path["plate_xy_mm"] == pytest.approx((20, 21.5))
        assert [
            (
                r["plate"],
                r["part"],
                r["automatic_checks"],
                r["requested_checks"],
                r["minimum_confirmed_walls"],
            )
            for r in trial["bends"]
        ] == [(1, RAIL, 4, 4, 2), (2, SLIDER, 4, 4, 2)]
    assert (first["cost"]["grams"], last["cost"]["grams"]) == (6, 7)
    assert (first["cost"]["seconds"], last["cost"]["seconds"]) == (360, 420)
    with ZipFile(source) as old, ZipFile(destination / "project.3mf") as new:
        assert old.namelist() == new.namelist()
        assert [n for n in old.namelist() if old.read(n) != new.read(n)] == [MODEL]
        root = ET.fromstring(new.read(MODEL))
        rail = root.find("object[@id='1']")
        override = rail.find("metadata[@key='wall_loops']")
        assert override.get("value") == "4"
        rail.remove(override)
        assert ET.tostring(root) == ET.tostring(ET.fromstring(old.read(MODEL)))


def test_same_internal_bridge_acceptable_at_three(sample, monkeypatch):
    result = run_case(sample, monkeypatch, [8], max_span_mm=9)
    assert result["selected_walls"] == 3
    assert (sample[1] / "project.3mf").read_bytes() == sample[0].read_bytes()


def test_replace_explicit_count_without_touching_global_two(sample, monkeypatch):
    source, destination = sample
    with ZipFile(source) as z:
        files = {name: z.read(name) for name in z.namelist()}
    files[SETTINGS] = json.dumps(json.loads(files[SETTINGS]) | {"wall_loops": "2"})
    files[MODEL] = files[MODEL].replace(
        b"</object>", b'<metadata key="wall_loops" value="3"/></object>'
    )
    save(source, files)
    studio = Studio(monkeypatch, [8, 4])
    result = assess(source, destination, Review(**CRITERIA))
    assert result["selected_walls"] == 4
    assert studio.calls == [(3, 3, 2), (4, 3, 2)]


def test_existing_selection_survives_retry(sample, monkeypatch):
    source, destination = sample
    destination.mkdir()
    previous = destination / "project.3mf"
    previous.write_bytes(b"previous selection")
    studio = Studio(monkeypatch, [])
    result = assess(source, destination, Review(**CRITERIA))
    assert result["status"] == "maker_review" and not studio.calls
    assert previous.read_bytes() == b"previous selection"


def test_intermediate_support_divides_the_gap(sample, monkeypatch):
    def infill(count, folder, result, files):
        change(folder, "G1 X25.5 E.3", "G1 X25.5 E.3\nG1 X20 Y21\nG1 Y22 E.1")

    result = run_case(sample, monkeypatch, [8], infill)
    assert result["selected_walls"] == 3
    assert result["trials"][0]["bridge"]["paths"][0]["unsupported_mm"] == pytest.approx(3.8)


def test_document_each_smaller_count_before_six(sample, monkeypatch):
    result = run_case(sample, monkeypatch, [8, 7, 6, 4])
    assert result["selected_walls"] == 6
    assert "six whole-part" in result["trials"][-1]["decision"]


@pytest.mark.parametrize("moved", [True, False])
def test_smaller_gap_must_still_be_the_same_defect(sample, monkeypatch, moved):
    def pads(count, folder, result, files):
        # The 4 mm gap initially runs from X16 to X20. At four loops it
        # shrinks to X16–19 or is replaced by a separate gap at X21–24.
        start = 21 if moved and count > 3 else 16
        length = 7 - count
        change(folder, "G1 X17.8 E.3", f"G1 X{start - 0.2} E.3")
        change(folder, "G1 X22.2\n", f"G1 X{start + length + 0.2}\n")

    result = run_case(sample, monkeypatch, [4] * (2 if moved else 3), pads, max_span_mm=2.5)
    if moved:
        assert "new unsupported region" in result["reason"]
    else:
        assert result["selected_walls"] == 5


@pytest.mark.parametrize(
    ("spans", "options", "reason"),
    [
        ([8, 8], {}, "improvement"),
        ([7, 8], {}, "improvement"),
        ([9, 8, 7, 6], {}, "Six"),
        ([8, 4], {"max_grams": 6}, "budget"),
        ([8, 4], {"max_seconds": 400}, "budget"),
        ([], {"process": "Other"}, "material"),
        ([], {"material": "Other"}, "material"),
        ([], {"load": "unknown"}, "service load"),
        ([], {"surface": "at_risk"}, "surface"),
        ([], {"fit": "unknown"}, "fit"),
        ([4], {"bends": {SLIDER: [MARK | {"z_range_mm": [0.01, 0.05]}]}}, "No layer"),
    ],
)
def test_pause_without_a_selection(sample, monkeypatch, spans, options, reason):
    result = run_case(sample, monkeypatch, spans, **options)
    assert reason in result["reason"]


def change(folder, before, after, plate=1):
    path = folder / f"plate_{plate}.gcode"
    text = path.read_text()
    assert before in text
    path.write_text(text.replace(before, after, 1))


@pytest.mark.parametrize(("y", "accepted"), [(21.5, False), (21.8, False), (30, True)])
def test_nearby_support_interface_is_not_empty_space(sample, monkeypatch, y, accepted):
    def add_support(count, folder, result, files):
        change(
            folder,
            "G1 X25.5 E.3",
            f"""G1 X25.5 E.3
; stop printing object
; FEATURE: Support interface
G1 X19 Y{y}
G1 X21 E.3""",
        )

    result = run_case(sample, monkeypatch, [8, 4] if accepted else [8], add_support)
    if accepted:
        assert result["selected_walls"] == 4
    else:
        assert "support" in result["reason"]


def test_single_unsupported_end_even_with_short_gap(sample, monkeypatch):
    def omit_start(count, folder, result, files):
        if count == 3:
            change(folder, "G1 X14.5 Y21.5", "G1 X15.5 Y21.5")

    result = run_case(sample, monkeypatch, [3, 3], omit_start)
    assert result["selected_walls"] == 4
    (path,) = result["trials"][0]["bridge"]["paths"]
    assert not path["start_supported"] and path["end_supported"]


def test_coverage_loss_cannot_hide_behind_another_run(sample, monkeypatch):
    def partial(count, folder, result, files):
        change(folder, "G1 X25 E.3", "G1 X25 E.3\nG1 X15 Y22\nG1 X25 E.3")
        change(folder, "G1 X25.5 E.3", "G1 X25.5 E.3\nG1 X14 Y22\nG1 X26 E.3")
        end = 25.5 if count == 3 else 19.2
        change(
            folder,
            "G1 X14.5 Y21.5\nG1 X25.5 E.3",
            f"G1 X14.5 Y21.5\nG1 X{end} E.3\nG1 X15 Y22\nG1 X17.2 E.3",
        )

    result = run_case(sample, monkeypatch, [8, 4], partial)
    assert "coverage" in result["reason"]


def test_short_perpendicular_crossing_does_not_replace_a_span(sample, monkeypatch):
    def crossing(count, folder, result, files):
        if count == 4:
            change(folder, "G1 X15 Y21.5\nG1 X20 E.3\nG1 X25 E.3", "G1 X20 Y21\nG1 Y22 E.3")
            change(
                folder,
                "G1 X25.5 E.3",
                "G1 X25.5 E.3\nG1 X19 Y21\nG1 X21 E.1\nG1 X19 Y22\nG1 X21 E.1",
            )
            change(folder, "G1 X14.5 Y21.5\nG1 X25.5 E.3", "G1 X20 Y20.8\nG1 Y22.2 E.3")

    result = run_case(sample, monkeypatch, [8, 4], crossing)
    assert "original site" in result["reason"]


@pytest.mark.parametrize("lose_coverage", [False, True])
def test_two_runs_may_merge_across_the_same_region(sample, monkeypatch, lose_coverage):
    def join(count, folder, result, files):
        change(
            folder,
            "G1 X25.5 E.3",
            "G1 X25.5 E.3\nG1 X14.5 Y22\nG1 X16 E.3\nG1 X24 Y22\nG1 X25.5 E.3"
            if count == 3
            else "G1 X25.5 E.3\nG1 X14.5 Y22\nG1 X18 E.3\nG1 X22 Y22\nG1 X25.5 E.3",
        )
        change(
            folder,
            "G1 X25 E.3",
            "G1 X25 E.3\nG1 X25 Y22" + (" E.1" if count == 4 else "") + "\nG1 X15 E.3",
        )
        if lose_coverage:
            # The second run is fully supported below on both trials.
            change(folder, "G1 X24 Y22" if count == 3 else "G1 X22 Y22", "G1 X23 Y22 E.3")
        if not lose_coverage or count == 3:
            change(
                folder,
                "G1 X14.5 Y21.5\nG1 X25.5 E.3",
                "G1 X14.5 Y21.5\nG1 X25.5 E.3\nG1 X25 Y21.5\nG1 Y22 E.1\nG1 X14.5 E.3",
            )

    result = run_case(sample, monkeypatch, [8, 4], join)
    if lose_coverage:
        assert "coverage" in result["reason"]
        return
    assert result["selected_walls"] == 4
    assert [len(t["bridge"]["paths"]) for t in result["trials"]] == [2, 1]


@pytest.mark.parametrize("tool", ["T0", "T1"])
def test_actual_tool_must_match_reviewed_material(sample, monkeypatch, tool):
    def switch(count, folder, result, files):
        change(folder, "G1 X15 Y21.5", f"{tool}\nG1 X15 Y21.5")

    result = run_case(sample, monkeypatch, [8, 4] if tool == "T0" else [8], switch)
    if tool == "T0":
        assert result["selected_walls"] == 4
    else:
        assert "material" in result["reason"]


def test_solid_infill_cannot_use_another_filament(sample, monkeypatch):
    source, _ = sample
    with ZipFile(source) as z:
        files = {name: z.read(name) for name in z.namelist()}
    files[SETTINGS] = json.dumps(
        json.loads(files[SETTINGS])
        | {"filament_settings_id": ["PLA", "PETG"], "solid_infill_filament": "2"}
    )
    files[MODEL] = files[MODEL].replace(
        b"</object>", b'<metadata key="extruder" value="1"/></object>'
    )
    save(source, files)
    assert "filament" in run_case(sample, monkeypatch, [])["reason"]


def test_unsupported_motion_cannot_erase_support(sample, monkeypatch):
    def unsupported(count, folder, result, files):
        change(
            folder,
            "G1 X25.5 E.3",
            "G1 X25.5 E.3\n; FEATURE: Support interface\n"
            "G1 X19 Y21.5\nG5 X21 Y21.5 I.5 J0 P-.5 Q0 E.4",
        )

    assert "Unsupported extrusion" in run_case(sample, monkeypatch, [8], unsupported)["reason"]


@pytest.mark.parametrize("overlap", [True, False])
def test_tangent_beads_do_not_recheck_the_span(sample, monkeypatch, overlap):
    def shift(count, folder, result, files):
        if count == 4:
            file = folder / "plate_1.gcode"
            file.write_text(file.read_text().replace("Y21.5", "Y21.8" if overlap else "Y21.9"))
            y = 21.8 if overlap else 21.9
            upper = f"G1 X14.5 Y{y}\nG1 X25.5 E.3"
            change(folder, upper, upper + "\nG1 X14.5 Y21.5\nG1 X25.5 E.3")

    result = run_case(sample, monkeypatch, [8, 4], shift)
    if overlap:
        assert result["selected_walls"] == 4
    else:
        assert "original site" in result["reason"]


@pytest.mark.parametrize("returns", [True, False])
def test_unresolved_z_hop_does_not_supply_support(sample, monkeypatch, returns):
    def hop(count, folder, result, files):
        change(
            folder,
            "G1 X14.5 Y21.5",
            "G1 Z1.6\n" + ("G1 Z0.2\n" if returns else "") + "G1 X14.5 Y21.5",
        )
        change(folder, "G1 X25.5 E.3", "G1 X25.5 E.3\nG1 Z0.2")

    result = run_case(sample, monkeypatch, [4], hop)
    if returns:
        assert result["selected_walls"] == 3
    else:
        assert "extrusion" in result["reason"]


@pytest.mark.parametrize("reset", ["G92 E0", "G92 X16", "G92 Y20"])
def test_position_resets_cannot_shorten_the_measured_span(sample, monkeypatch, reset):
    def offset(count, folder, result, files):
        change(folder, "G1 X17.8 E.3", f"{reset}\nG1 X14.5\nG1 X17.8 E.3")

    result = run_case(sample, monkeypatch, [4], offset)
    if reset == "G92 E0":
        assert result["selected_walls"] == 3
    else:
        assert "position reset" in result["reason"]


@pytest.mark.parametrize("option", ["bed_type", "print_sequence"])
def test_peer_plate_settings_must_match_the_project(sample, monkeypatch, option):
    def peer_change(count, folder, result, files):
        root = ET.fromstring(files[MODEL])
        ET.SubElement(root.findall("plate")[1], "metadata", key=option, value="changed")
        files[MODEL] = ET.tostring(root)

    assert "settings" in run_case(sample, monkeypatch, [4], peer_change)["reason"]


def test_disconnected_new_bridge_on_selected_layer(sample, monkeypatch):
    def extra(count, folder, result, files):
        if count == 4:
            change(folder, "G1 X25 E.3", "G1 X25 E.3\nG1 X11 Y25\nG1 X12 E.2")
            for snippet in ("G1 X14.5 Y21.5\nG1 X25.5 E.3", "G1 X25.5 E.3"):
                change(folder, snippet, snippet + "\nG1 X11 Y25\nG1 X12 E.2")

    assert "disconnected" in run_case(sample, monkeypatch, [8, 4], extra)["reason"]


@pytest.mark.parametrize("drift", [True, False])
def test_nested_process_settings_survive_reopen(sample, monkeypatch, drift):
    source, _ = sample
    with ZipFile(source) as z:
        files = {name: z.read(name) for name in z.namelist()}
    files[MODEL] = files[MODEL].replace(
        b"</object>",
        b'<part subtype="normal_part"><metadata key="top_shell_layers" value="4"/></part></object>',
    )
    save(source, files)

    def reopen(count, folder, result, sliced):
        if drift:
            sliced[MODEL] = sliced[MODEL].replace(b'value="4"', b'value="1"')

    result = run_case(sample, monkeypatch, [4], reopen)
    if drift:
        assert "overrides" in result["reason"]
    else:
        assert result["selected_walls"] == 3


@pytest.mark.parametrize(
    "problem",
    [
        "slider_cut",
        "missing_plate",
        "warning",
        "mark",
        "missing_cost",
        "time",
        "override",
        "globals",
        "report",
        "shifted",
        "vanished",
        "new_bridge",
        "above",
        "unsupported_end",
    ],
)
def test_defect_at_four_withholds_everything(sample, monkeypatch, problem):
    def damage(count, folder, result, files):
        if count != 4:
            return
        slider = result["sliced_plates"][0]
        assert slider["id"] == 2
        if problem == "slider_cut":
            (folder / "plate_2.gcode").write_text(wall_case.gcode("G1 E-1", affected=4))
        elif problem == "missing_plate":
            result["sliced_plates"].remove(slider)
        elif problem == "warning":
            slider["warning_message"] = "Check this plate."
        elif problem == "mark":
            change(folder, "G1 X12.4 Y22.4 E.2", "G1 X12.4 Y22.4 E.2\nG1 E-1", 2)
        elif problem == "missing_cost":
            del slider["filaments"]
        elif problem == "time":
            slider["total_predication"] = 0
        elif problem == "override":
            files[MODEL] = files[MODEL].replace(b'value="4"', b'value="3"')
        elif problem == "globals":
            files[SETTINGS] = json.dumps(json.loads(files[SETTINGS]) | {"wall_loops": "4"})
        elif problem == "report":
            result["wall_loops"] = 4
        elif problem == "shifted":
            change(folder, "G1 X15 Y21.5", "G1 X15 Y21")
        elif problem == "vanished":
            change(folder, "; FEATURE: Internal Bridge", "; FEATURE: Internal solid infill")
        elif problem == "new_bridge":
            change(folder, "; FEATURE: Bridge", "; FEATURE: Bridge\nG1 X15 Y21\nG1 X20 E.1", 2)
        elif problem == "above":
            change(folder, "G1 X14.5 Y21.5\nG1 X25.5 E.3", "G1 X14.5 Y21\nG1 X25.5 E.3")
        else:
            change(folder, "G1 X14.5 Y21.5", "G1 X15.5 Y21.5")

    result = run_case(sample, monkeypatch, [8, 4], damage)
    assert result["status"] == "maker_review"
    if problem in {"slider_cut", "mark"}:
        assert "Plate 2" in result["reason"] and "mark 1" in result["reason"]


@pytest.mark.parametrize("conflict", ["instance", "duplicate", "volume", "range"])
def test_reject_ambiguous_whole_part_changes(sample, monkeypatch, conflict):
    source, _ = sample
    with ZipFile(source) as archive:
        files = {n: archive.read(n) for n in archive.namelist()}
    if conflict == "instance":
        files["3D/3dmodel.model"] = files["3D/3dmodel.model"].replace(
            b"</build>", b'<item objectid="1"/></build>'
        )
    elif conflict == "duplicate":
        files[MODEL] = files[MODEL].replace(SLIDER.encode(), RAIL.encode())
    elif conflict == "volume":
        files[MODEL] = files[MODEL].replace(
            b"</object>",
            b'<part subtype="normal_part"><metadata key="wall_loops" value="6"/></part></object>',
        )
    else:
        files["Metadata/layer_config_ranges.xml"] = (
            '<config><option opt_key="wall_loops"/></config>'
        )
    save(source, files)
    assert run_case(sample, monkeypatch, [])["status"] == "maker_review"
