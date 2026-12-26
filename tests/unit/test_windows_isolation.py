"""The synthetic pilot must reject missing or contradictory evidence."""

import importlib.util
import sys
from pathlib import Path

import pytest

from model_to_print_mcp import instances


@pytest.fixture
def pilot(monkeypatch):
    source = Path(__file__).resolve().parents[1] / "windows_isolation/run.py"
    spec = importlib.util.spec_from_file_location("mxctest", source)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def result(tmp_path, pilot, monkeypatch):
    monkeypatch.setattr(instances, "alive", lambda pid: False)
    data = {"tools": sorted(pilot.worker.TOOLS), "cleanup_pid": 4}
    for pid, name in enumerate(("python", "child", "lab"), start=1):
        data[name] = {"pid": pid, "private_desktop": True, "files": "pass", "host_tcp": "denied"}
    for pid in range(1, 5):
        (tmp_path / f"{pid}.ok").write_text("inside")
    return data


def test_complete_receipts(tmp_path, pilot, result):
    assert pilot.verify_receipts(tmp_path, result)["cleanup"] == "pass"


@pytest.mark.parametrize(
    "changes",
    [
        {"pid": 2},
        {"pid": "../outside"},
        {"private_desktop": False},
        {"host_tcp": "connected"},
        {"files": "missing"},
    ],
)
def test_bad_lab_receipt(tmp_path, pilot, result, changes):
    result["lab"].update(changes)
    with pytest.raises(RuntimeError):
        pilot.verify_receipts(tmp_path, result)


def test_unexpected_tool(tmp_path, pilot, result):
    result["tools"].append("execute_blender_code")
    with pytest.raises(RuntimeError, match="inventory"):
        pilot.verify_receipts(tmp_path, result)


def test_expired_deadline_never_launches(tmp_path, pilot):
    with pytest.raises(TimeoutError):
        pilot.launch(tmp_path, tmp_path, [], [], timeout=0)
    assert not list(tmp_path.iterdir())
