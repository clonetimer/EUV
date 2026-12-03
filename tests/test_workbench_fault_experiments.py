"""Paired fault experiment regression tests."""
from euv_sim.workbench.fault_experiments import run_fault_comparison


def test_scn005_paired_run_measures_lower_euv_conversion_efficiency(tmp_path):
    result = run_fault_comparison(
        "SCN-005",
        baseline_h5=str(tmp_path / "baseline.h5"),
        fault_h5=str(tmp_path / "fault.h5"),
    )
    assert result["method"] == "paired_same_seed_baseline_vs_fault"
    assert result["baseline"]["simulation_status"] == "completed"
    assert result["fault_run"]["simulation_status"] == "completed"
    assert result["baseline"]["run_metadata"]["random_seed"] == result["seed"]
    assert result["fault_run"]["run_metadata"]["random_seed"] == result["seed"]

    ce = next(
        row for row in result["comparisons"]
        if row["fault_code"] == "PL-F01" and row["signal"] == "EUV_CE"
    )
    assert ce["status"] == "comparable"
    assert ce["baseline"]["count"] > 0
    assert ce["fault"]["count"] > 0
    assert ce["delta"] < 0
    assert ce["interpretation"] == "descriptive_only"
    assert (tmp_path / "baseline.h5").is_file()
    assert (tmp_path / "fault.h5").is_file()
