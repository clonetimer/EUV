"""Native scenario regressions through the same service used by the workbench.

These tests prove the application adapter does not replace or bypass the
existing SCN-001/002 acceptance predicates.
"""
from euv_sim.workbench.service import execute_run, prepare_run


def test_workbench_executes_scn001_with_native_acceptance(tmp_path):
    bundle, scenario = prepare_run(
        "SCN-001", out_h5=str(tmp_path / "scn001.h5")
    )
    result = execute_run(bundle, scenario)

    assert result["simulation_status"] == "completed"
    assert result["acceptance_status"] == "passed"
    assert result["sim_time_s"] == scenario.t_end
    assert result["events_processed"] > 0
    assert result["droplets_recorded"] > 0
    assert (tmp_path / "scn001.h5").is_file()


def test_workbench_executes_scn002_with_native_dose_and_balance_acceptance(tmp_path):
    bundle, scenario = prepare_run(
        "SCN-002", out_h5=str(tmp_path / "scn002.h5")
    )
    result = execute_run(bundle, scenario)

    assert result["simulation_status"] == "completed"
    assert result["acceptance_status"] == "passed"
    assert result["fired_droplets"] >= 1000
    assert result["events_processed"] > 0
    assert (tmp_path / "scn002.h5").is_file()
