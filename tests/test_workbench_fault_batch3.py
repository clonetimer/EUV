"""Third-batch paired fault response regressions (SCN-009..011)."""
from euv_sim.workbench.fault_experiments import run_fault_comparison


def _row(result, fault_code, signal):
    return next(
        item for item in result["comparisons"]
        if item["fault_code"] == fault_code and item["signal"] == signal
    )


def test_scn009_timing_fault_has_observable_controller_state_or_output_response():
    result = run_fault_comparison("SCN-009")
    assert result["baseline"]["simulation_status"] == "completed"
    assert result["fault_run"]["simulation_status"] == "completed"
    # SOURCE_STATE is enum-like and excluded from scalar statistics; use native controller transition history.
    assert any(
        item["state_name"] == "FAULT"
        for item in result["fault_run"]["controller_state_history"]
    )


def test_scn010_abort_withdraws_ready_and_reduces_later_firing():
    result = run_fault_comparison("SCN-010")
    assert result["baseline"]["simulation_status"] == "completed"
    assert result["fault_run"]["simulation_status"] == "completed"
    # SOURCE_READY is boolean and excluded from scalar statistics; use state transitions and firing counts.
    # The native load's ABORT removes READY; controller should stop subsequent
    # firing. This is a run-level directional check, not a hard timing verdict.
    assert result["fault_run"]["fired_droplets"] <= result["baseline"]["fired_droplets"]
    assert any(
        item["state_name"] == "FAULT"
        for item in result["fault_run"]["controller_state_history"]
    )


def test_scn011_metrology_filter_fault_reduces_measured_if_energy():
    result = run_fault_comparison("SCN-011")
    measured = _row(result, "MET-F02", "MEAS_E_INBAND")
    assert measured["status"] == "comparable"
    assert measured["baseline"]["count"] > 10
    assert measured["fault"]["count"] > 10
    assert measured["delta"] < 0
    quality = _row(result, "MET-F02", "MEAS_IF_QUALITY")
    assert quality["status"] == "comparable"
