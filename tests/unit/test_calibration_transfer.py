"""Fast checks for false comparisons in the opt-in calibration study."""

from pathlib import Path

import pytest

from model_to_print_mcp.validation.toolpaths import Layer


@pytest.fixture
def transfer(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    import calibration_transfer

    return calibration_transfer


def test_evidence_stays_outside_checkout(transfer):
    with pytest.raises(ValueError, match="outside the checkout"):
        transfer.run(Path(__file__).parent / "private")


def test_layer_heights_match_the_specific_studio_planes(transfer):
    transfer.check_layer(Layer(1, top=0.2, height=0.2))
    transfer.check_layer(Layer(203, top=40.6, height=0.199997))
    transfer.check_layer(Layer(210, top=42, height=0.200001))
    for invalid in (
        Layer(1, top=0.2, height=0.200001),
        Layer(203, top=40.6, height=0.200001),
        Layer(210, top=42.001, height=0.200001),
        Layer(210, top=42, height=0.19),
    ):
        with pytest.raises(ValueError, match="layer height"):
            transfer.check_layer(invalid)


def test_reject_trace_from_another_revision(transfer, tmp_path):
    job = {"job_id": "pair", "review": {"target_id": "bench", "revision": "new"}}
    evidence = {"check": "export", "job_id": "pair", "target_id": "bench", "revision": "old"}
    transfer.store(tmp_path / "slide-stock.json", {"result": {"evidence": evidence}})
    with pytest.raises(ValueError, match="revision"):
        transfer.audit_export(tmp_path, "slide-stock", "slide", job, transfer.STOCK, {}, set())


def test_match_effective_settings_even_if_aligned_passes(transfer):
    stock = transfer.STOCK
    aligned = {"settings": stock, "passed": True}
    back = {"settings": {**stock, "seam_position": "back"}, "passed": True}
    transfer.check_pair("bracket", stock, [aligned, back])
    calibrated = {"settings": {**transfer.TRIALS["both"], "seam_position": "back"}}
    for rows in ([aligned], [back, back], [aligned, calibrated]):
        with pytest.raises(ValueError, match="matched seam"):
            transfer.check_pair("bracket", stock, rows)


def test_control_needs_both_refusals_and_every_interruption(transfer):
    rows = []
    for seam in ("aligned", "back"):
        breaks = [[i, 0, "missing continuous inner wall"] for i in range(1, 21)]
        if seam == "aligned":
            breaks[0][2] = "missing continuous outer wall"
        rows.append(
            {
                "settings": {**transfer.STOCK, "seam_position": seam},
                "passed": False,
                "walls": {"thin": {"first": [breaks[0][2]], "breaks": breaks}},
            }
        )
    transfer.check_pair("thin", transfer.STOCK, rows)
    rows[1]["passed"] = True
    with pytest.raises(ValueError, match="thin control"):
        transfer.check_pair("thin", transfer.STOCK, rows)
    rows[1]["passed"] = False
    rows[0]["walls"]["thin"]["breaks"].pop()
    with pytest.raises(ValueError, match="thin control"):
        transfer.check_pair("thin", transfer.STOCK, rows)
