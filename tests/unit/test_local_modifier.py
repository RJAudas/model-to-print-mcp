"""A changed setting alone is insufficient evidence for a local wall change."""

import json
from contextlib import contextmanager
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

from model_to_print_mcp import local_modifier
from model_to_print_mcp.modifier_paths import compare, measure, rectangle
from model_to_print_mcp.modifier_project import (
    CONFIG,
    MODEL,
    SETTINGS,
    Band,
    Printable,
    add_modifier,
    edit_again,
    rewrite,
    settings,
)
from model_to_print_mcp.slice_queue import slot
from model_to_print_mcp.validation.sections import instances

BAND = Band("post", 0.4, 0.8)
CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PRODUCTION = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"


@pytest.fixture
def sample(tmp_path):
    """Two equal solids with translated origins. Config order differs from build order."""
    path = tmp_path / "control.3mf"
    objects, configs, items, labels, report = [], [], [], [], []
    with ZipFile(path, "x") as z:
        for i, name, x in ((1, "post", 10), (3, "neighbor", 40)):
            key = i + 1
            verts = "".join(
                f'<vertex x="{u}" y="{v}" z="{w}"/>'
                for w in (-0.6, 0.6)
                for u, v in ((-8, -6), (8, -6), (8, 6), (-8, 6))
            )
            faces = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7)]
            for k in range(4):
                j = (k + 1) % 4
                faces.extend([(k, j, j + 4), (k, j + 4, k + 4)])
            tris = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in faces)
            z.writestr(
                f"3D/{i}.model",
                f'<model xmlns="{CORE}" xmlns:p="{PRODUCTION}">'
                f'<resources><object id="{i}"><mesh><vertices>{verts}</vertices>'
                f"<triangles>{tris}</triangles></mesh></object></resources></model>",
            )
            objects.append(
                f'<object id="{key}"><components><component p:path="/3D/{i}.model" '
                f'objectid="{i}" transform="1 0 0 0 1 0 0 0 1 8 6 0.6"/></components></object>'
            )
            items.append(f'<item objectid="{key}" transform="1 0 0 0 1 0 0 0 1 {x} 20 0"/>')
            configs.append(
                f'<object id="{key}"><metadata key="name" value="{name}"/>'
                f'<part id="{i}" subtype="normal_part"/></object>'
            )
            labels.append(
                f'<model_instance><metadata key="object_id" value="{key}"/>'
                f'<metadata key="instance_id" value="0"/>'
                f'<metadata key="identify_id" value="{i}"/></model_instance>'
            )
            box = {"x": x, "y": 20, "z": 0, "width": 16, "depth": 12, "height": 1.2}
            report.append({"name": name, "bbox": box})
        z.writestr(
            MODEL,
            f'<model xmlns="{CORE}" xmlns:p="{PRODUCTION}"><resources>{"".join(objects)}'
            f"</resources><build>{''.join(items)}</build></model>",
        )
        z.writestr(
            CONFIG,
            f"<config>{''.join(reversed(configs))}<plate>"
            f'<metadata key="plater_id" value="1"/>{"".join(labels)}</plate></config>',
        )
        z.writestr(
            SETTINGS,
            json.dumps(
                {
                    "from": "project",
                    "wall_generator": "arachne",
                    "wall_loops": "3",
                    "nozzle_diameter": ["0.4"],
                    "filament_settings_id": ["PLA"],
                    "different_settings_to_system": ["wall_generator;wall_loops", "", ""],
                }
            ),
        )
    return path, {"id": 1, "objects": report}


def test_one_editable_component_with_no_new_solid(sample, tmp_path):
    source, plate = sample
    before = source.read_bytes()
    candidate, proof = tmp_path / "local.3mf", tmp_path / "edit.3mf"
    add_modifier(source, candidate, plate, BAND)
    edit_again(candidate, proof)
    assert before == source.read_bytes()
    with ZipFile(source) as base:
        for path, count in [(candidate, 6), (proof, 4)]:
            with ZipFile(path) as project:
                assert project.read(SETTINGS) == base.read(SETTINGS)
                assert project.read("3D/3.model") == base.read("3D/3.model")
                assert b"1 0 0 0 1 0 0 0 1 8.0 6.0 0.6" in project.read(MODEL)
                view = Printable(project, BAND, count)
                local_modifier.check_solids(instances(base, plate), view.inspect(plate, BAND))


@pytest.mark.parametrize(
    "member,old,new",
    [
        (MODEL, b"8.0 6.0 0.6", b"8.0 6.0 0.7"),
        (MODEL, b"</build>", b'<item objectid="5"/></build>'),
        (CONFIG, b"modifier_part", b"normal_part"),
        (CONFIG, b"<plate>", b'<plate><metadata key="print_sequence" value="by object"/>'),
        (CONFIG, b'wall_loops" value="6"', b'wall_loops" value="3"'),
        (CONFIG, b'part id="5"', b'part id="7"'),
        (CONFIG, b'matrix" value="1 ', b'matrix" value="2 '),
        (CONFIG, b'name" value="post"', b'name" value="neighbor"'),
        ("3D/1.model", b'x="9.0"', b'x="10.0"'),
        ("3D/1.model", b'v1="0" v2="2"', b'v1="2" v2="2"'),
        (SETTINGS, b'"wall_loops": "3"', b'"wall_loops": "6"'),
    ],
)
def test_refuse_changed_box_role_or_global(sample, tmp_path, member, old, new):
    source, plate = sample
    candidate, bad = tmp_path / "local.3mf", tmp_path / "bad.3mf"
    add_modifier(source, candidate, plate, BAND)
    with ZipFile(candidate) as archive:
        data = archive.read(member)
        assert old in data
        rewrite(archive, bad, {member: data.replace(old, new)})
    with ZipFile(bad) as project, pytest.raises(ValueError):
        settings(project, editable=True)
        Printable(project, BAND, 6).inspect(plate, BAND)


def test_missing_or_wrong_target_modifier(sample, tmp_path):
    source, plate = sample
    with ZipFile(source) as project, pytest.raises(ValueError):
        Printable(project, BAND, 6)
    wrong = tmp_path / "wrong.3mf"
    add_modifier(source, wrong, plate, Band("neighbor", 0.4, 0.8))
    with ZipFile(wrong) as project, pytest.raises(ValueError):
        Printable(project, BAND, 6)


def test_no_release_on_failure_or_overwrite(sample, tmp_path, monkeypatch):
    source, _ = sample
    before = source.read_bytes()
    target = tmp_path / "new.3mf"
    monkeypatch.setattr(local_modifier, "setting", lambda _: str(source))
    monkeypatch.setattr(local_modifier, "slot", lambda: slot(root=tmp_path / "queue"))

    def fail(*args):
        raise ValueError("rejected slice")

    monkeypatch.setattr(local_modifier, "run", fail)
    with pytest.raises(ValueError, match="rejected slice"):
        local_modifier.reinforce(source, target, BAND)
    assert not target.exists()
    with pytest.raises(ValueError, match="new destination"):
        local_modifier.reinforce(source, source, BAND)
    assert source.read_bytes() == before


def test_studio_cleanup_failure_blocks_publication(tmp_path, monkeypatch):
    @contextmanager
    def locked(**kwargs):
        with TemporaryDirectory(**kwargs) as path:
            yield path
            raise OSError("locked Studio file")

    monkeypatch.setattr(local_modifier, "TemporaryDirectory", locked)
    with (
        pytest.raises(OSError, match="locked Studio"),
        local_modifier.workspace(tmp_path / "local.3mf", {}) as (_, candidate),
    ):
        candidate.write_bytes(b"verified")
    assert not list(tmp_path.iterdir())


def test_concurrent_destination_kept(tmp_path):
    target = tmp_path / "local.3mf"
    with pytest.raises(FileExistsError), local_modifier.workspace(target, {}) as (_, candidate):
        candidate.write_bytes(b"verified")
        target.write_bytes(b"someone else's project")
    assert target.read_bytes() == b"someone else's project"
    assert list(tmp_path.iterdir()) == [target]


def test_locked_extra_link_warns_after_publication(tmp_path, monkeypatch):
    target = tmp_path / "local.3mf"
    result = {}

    def locked(path):
        raise OSError("locked temporary link")

    with monkeypatch.context() as patch:
        patch.setattr(type(target), "unlink", locked)
        with local_modifier.workspace(target, result) as (_, candidate):
            candidate.write_bytes(b"verified")
    assert target.read_bytes() == b"verified"
    (link,) = tmp_path.glob("*.tmp")
    assert link.name in result["cleanup_warning"]


def test_collision_and_locked_extra_link_report_both(tmp_path, monkeypatch):
    target = tmp_path / "local.3mf"

    def locked(path):
        raise OSError("locked temporary link")

    with monkeypatch.context() as patch:
        patch.setattr(type(target), "unlink", locked)
        with (
            pytest.raises(OSError, match="extra private link") as caught,
            local_modifier.workspace(target, {}) as (_, candidate),
        ):
            candidate.write_bytes(b"verified")
            target.write_bytes(b"someone else's project")
    assert isinstance(caught.value.__cause__, FileExistsError)
    (link,) = tmp_path.glob("*.tmp")
    assert link.name in str(caught.value)
    assert target.read_bytes() == b"someone else's project"


def test_short_sixth_run_is_not_a_wall():
    with pytest.raises(ValueError, match="circuit"):
        rectangle([(2.2, 2.2), (2.2, 2.25)])


def gcode(count=6, *, change=None):
    lines = ["; total layer number: 6", "M83", "G90"]
    for i in range(1, 7):
        lines += ["; CHANGE_LAYER", f"; Z_HEIGHT: {i / 5}", "; LAYER_HEIGHT: 0.2", f"G1 Z{i / 5}"]
        for label, x in ((1, 10), (3, 40)):
            lines.append(f"; start printing object, unique label id: {label}")
            n = count if label == 1 and i in (3, 4) else 3
            for j in range(n):
                d = round(0.2 + 0.4 * j, 2)
                if i == 3 and label == 1 and change == "duplicate" and j == 5:
                    d = 1.8
                if i == 4 and label == 1 and change == "shift":
                    d += 0.05
                lines += [
                    "; FEATURE: Inner wall" if j else "; FEATURE: Outer wall",
                    f"G1 X{x + d} Y{20 + d}",
                    f"G1 X{x + 16 - d} E1",
                    f"G1 Y{32 - d} E1",
                ]
                if i == 3 and label == 1 and j == 1 and change == "split":
                    lines.extend(["G1 E-.4", "G1 E.4"])
                if i == 4 and label == 1 and j == 5 and change == "gap":
                    lines.append("; FEATURE: Gap infill")
                lines.extend([f"G1 X{x + d} E1", f"G1 Y{20 + d} E1"])
                if i == 3 and label == 1 and j == 5 and change == "wipe":
                    lines.extend(["; WIPE_START", *lines[-4:], "; WIPE_END"])
            lines.extend(["; FEATURE: Internal solid infill", f"G1 X{x + 4} Y25"])
            drift = (i == 2 and label == 1 and change == "outside") or (
                i == 3 and label == 3 and change == "neighbor"
            )
            lines.append(f"G1 X{x + (9 if drift else 10)} E1")
            if i == 2 and label == 1 and change == "vertical":
                lines.extend(["G1 Z1.4 E0.04", "G1 Z0.4"])
            if i == 3 and label == 1 and change == "overhang":
                lines.append("G1 X9.9 E1")
            lines.append(f"; stop printing object, unique label id: {label}")
    return "\n".join(lines)


def test_complete_circuits_across_both_transitions(sample, tmp_path):
    source, plate = sample
    with ZipFile(source) as archive:
        parts = instances(archive, plate)
    path = tmp_path / "plate_1.gcode"
    path.write_text(gcode(3))
    control = measure(path, parts, BAND, 3)
    path.write_text(gcode())
    evidence = measure(path, parts, BAND, 6)
    compare(control, evidence, "1")
    assert evidence.inside == [3, 4]
    assert [len(evidence.walls[i, "1"]) for i in range(1, 7)] == [3, 3, 6, 6, 3, 3]
    for change, reason in [
        ("split", "uninterrupted"),
        ("gap", "circuit"),
        ("duplicate", "distinct"),
        ("shift", "registration"),
        ("outside", "outside"),
        ("neighbor", "outside"),
        ("overhang", "outside the printable"),
        ("wipe", "positive extrusion during a wipe"),
        ("vertical", "vertical extrusion"),
    ]:
        path.write_text(gcode(change=change))
        with pytest.raises(ValueError, match=reason):
            compare(control, measure(path, parts, BAND, 6), "1")
    path.write_text(gcode())
    with pytest.raises(ValueError, match="boundaries"):
        measure(path, parts, Band("post", 0.41, 0.8), 6)
    with pytest.raises(ValueError, match="Expected 4"):
        measure(path, parts, BAND, 4)
    path.write_text(gcode().rsplit("; CHANGE_LAYER", 1)[0])
    with pytest.raises(ValueError, match="incomplete Studio layers"):
        measure(path, parts, BAND, 6)
    path.write_text(gcode().replace("G1 X25.8 E1", "G1 X25.8 Y21 E1", 1))
    with pytest.raises(ValueError, match="circuit|detour"):
        measure(path, parts, BAND, 6)
    path.write_text(gcode().replace("G1 X55.8 E1", "M221 S50\nG1 X55.8 E1", 1))
    with pytest.raises(ValueError, match="flow override"):
        measure(path, parts, BAND, 6)
    path.write_text(gcode().replace("G1 Z0.4", "G1 Z0.4\nG1 E0.04", 1))
    compare(control, measure(path, parts, BAND, 6), "1")
    path.write_text(gcode(3).replace("G1 Z0.4", "G1 Z0.396", 1))
    lower = measure(path, parts, BAND, 3)
    path.write_text(gcode().replace("G1 Z0.4", "G1 Z0.396", 1))
    compare(lower, measure(path, parts, BAND, 6), "1")
    path.write_text(gcode().replace("G1 Z0.4", "G1 Z0.404", 1))
    with pytest.raises(ValueError, match="outside the selected region on layer 2"):
        compare(lower, measure(path, parts, BAND, 6), "1")
