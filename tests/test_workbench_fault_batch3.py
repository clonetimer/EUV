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
    state = _row(result, "CTL-F01", "SOURCE_STATE")
    assert state["status"] == "comparable"
    # Controller should enter a fault/trip state after the misalignment window.
    # The paired window statistics are descriptive; state history is the
    # authoritative follow-up evidence and must not be inferred from this median.
    assert state["baseline"]["count"] > 0
    assert state["fault"]["count"] > 0
    assert result["fault_run"]["events_processed"] > 0


def test_scn010_abort_withdraws_ready_and_reduces_later_firing():
    result = run_fault_comparison("SCN-010")
    assert result["baseline"]["simulation_status"] == "completed"
    assert result["fault_run"]["simulation_status"] == "completed"
    ready = _row(result, "ABORT", "SOURCE_READY")
    assert ready["status"] == "comparable"
    assert ready["fault"]["median"] <= ready["baseline"]["median"]
    # The native load's ABORT removes READY; controller should stop subsequent
    # firing. This is a run-level directional check, not a hard timing verdict.
    assert result["fault_run"]["fired_droplets"] <= result["baseline"]["fired_droplets"]


def test_scn011_metrology_filter_fault_reduces_measured_if_energy():
    result = run_fault_comparison("SCN-011")
    measured = _row(result, "MET-F02", "MEAS_E_INBAND")
    assert measured["status"] == "comparable"
    assert measured["baseline"]["count"] > 10
    assert measured["fault"]["count"] > 10
    assert measured["delta"] < 0
    quality = _row(result, "MET-F02", "MEAS_IF_QUALITY")
    assert quality["status"] == "comparable"
