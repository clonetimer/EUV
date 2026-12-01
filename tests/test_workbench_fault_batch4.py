"""Dual-fault paired experiment regression for SCN-012."""
from euv_sim.workbench.fault_experiments import run_fault_comparison


def test_scn012_vacuum_fault_pressure_response_and_conditional_metrology_limit(tmp_path):
    result = run_fault_comparison(
        "SCN-012",
        baseline_h5=str(tmp_path / "baseline.h5"),
        fault_h5=str(tmp_path / "dual_fault.h5"),
    )
    pressure = next(
        row for row in result["comparisons"]
        if row["fault_code"] == "VT-F02" and row["signal"] == "PRESSURE_ZONES"
    )
    assert pressure["status"] == "comparable"
    assert pressure["delta"] > 0

    metrology = next(
        row for row in result["comparisons"]
        if row["fault_code"] == "MET-F01" and row["signal"] == "MEAS_E_INBAND"
    )
    # The model's detector saturation is conditional on the unsaturated
    # measurement exceeding sat_J. Do not assert an effect if this run does
    # not reach that threshold.
    assert metrology["interpretation"] == "descriptive_only"
    assert metrology["status"] in ("comparable", "insufficient_samples")
    assert result["fault_run"]["simulation_status"] == "completed"
    assert (tmp_path / "baseline.h5").is_file()
    assert (tmp_path / "dual_fault.h5").is_file()
