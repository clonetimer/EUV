"""Second-batch paired fault response regressions (SCN-006..008)."""
from euv_sim.workbench.fault_experiments import run_fault_comparison


def _comparison(result, fault_code, signal):
    return next(
        row for row in result["comparisons"]
        if row["fault_code"] == fault_code and row["signal"] == signal
    )


def test_scn006_cleaning_degradation_reduces_cleaning_efficiency():
    result = run_fault_comparison("SCN-006")
    row = _comparison(result, "DMG-F03", "CLEAN_EFF")
    assert row["status"] == "comparable"
    assert row["baseline"]["count"] > 10
    assert row["fault"]["count"] > 10
    assert row["delta"] < 0
    assert row["interpretation"] == "descriptive_only"


def test_scn007_reused_cleaning_fault_has_same_implemented_effect_signature():
    result = run_fault_comparison("SCN-007")
    row = _comparison(result, "DMG-F03", "CLEAN_EFF")
    assert row["status"] == "comparable"
    assert row["delta"] < 0
    # The scenario description says hydrogen-flow decline, but the implemented
    # fault is the LE-09 cleaning degradation. This test documents implementation,
    # not physical equivalence to a hydrogen-flow fault.
    assert "DMG-F03" in result["comparisons"][0]["fault_code"]


def test_scn008_pump_degradation_increases_chamber_pressure():
    result = run_fault_comparison("SCN-008")
    row = _comparison(result, "VT-F01", "PRESSURE_ZONES")
    assert row["status"] == "comparable"
    assert row["baseline"]["count"] > 10
    assert row["fault"]["count"] > 10
    assert row["delta"] > 0
    assert row["interpretation"] == "descriptive_only"
