"""Regression for CLI settings that were lost when opening a 3MF in Studio."""

import json
from zipfile import ZipFile

import pytest

from model_to_print_mcp.process import COUPON, PRINT_DEFAULTS, SETTINGS, prepare_project


def make_project(path, *, overrides="", metadata="", gcode=False):
    config = {
        "from": "project",
        "print_settings_id": "Standard",
        "filament_settings_id": ["PLA", "PETG"],
        "different_settings_to_system": [overrides, "filament_colour", "", "nozzle_diameter"],
        "wall_generator": "arachne",
        "layer_height": "0.2",
        "wall_loops": "3",
        "sparse_infill_density": "20%",
    }
    with ZipFile(path, "x") as project:
        project.writestr(SETTINGS, json.dumps(config))
        project.writestr("3D/3dmodel.model", "<model><build><item/></build></model>")
        project.writestr("Metadata/model_settings.config", f"<config>{metadata}</config>")
        if gcode:
            project.writestr("Metadata/plate_1.gcode", "stale")


@pytest.mark.parametrize("prior", ["", "sparse_infill_density;wall_generator"])
def test_preserve_desktop_overrides(tmp_path, prior):
    source, target = tmp_path / "in.3mf", tmp_path / "new.3mf"
    make_project(source, overrides=prior)
    before = source.read_bytes()
    prepare_project(source, target, coupon=True)
    assert source.read_bytes() == before
    with ZipFile(source) as old, ZipFile(target) as new:
        assert old.namelist() == new.namelist()
        for name in old.namelist():
            if name != SETTINGS:
                assert old.read(name) == new.read(name)
        config = json.loads(new.read(SETTINGS))
    process, *other = config["different_settings_to_system"]
    assert other == ["filament_colour", "", "nozzle_diameter"]
    if prior:
        assert "sparse_infill_density" in process.split(";")
    # Reproduce a desktop preset merge with defaults different from the CLI.
    installed = {"wall_generator": "classic", "seam_position": "aligned"}
    installed.update({key: config[key] for key in process.split(";")})
    assert installed["wall_generator"] == "arachne"
    assert installed["seam_position"] == "back"
    assert installed["wall_loops"] == "3"
    assert (PRINT_DEFAULTS | COUPON).keys() <= installed.keys()
    with pytest.raises(FileExistsError):
        prepare_project(source, target)


@pytest.mark.parametrize(
    "options",
    [
        {"gcode": True},
        {"metadata": '<object><metadata key="wall_generator" value="classic"/></object>'},
        {"overrides": "invalid keys"},
    ],
)
def test_refuse_conflicting_or_unusable_projects(tmp_path, options):
    source, target = tmp_path / "in.3mf", tmp_path / "new.3mf"
    make_project(source, **options)
    with pytest.raises(ValueError):
        prepare_project(source, target)
    assert not target.exists()
