"""Paired fault experiments for the first three fault scenarios."""
from euv_sim.workbench.fault_experiments import run_fault_comparison


def test_scn003_pressure_ripple_increases_droplet_diameter_dispersion():
    result = run_fault_comparison("SCN-003")
    row = next(
        item for item in result["comparisons"]
        if item["fault_code"] == "DG-F04" and item["signal"] == "DG_DROP_DIAM"
    )
    assert row["status"] == "comparable"
    assert row["baseline"]["count"] > 10
    assert row["fault"]["count"] > 10
    assert row["stdev_delta"] is not None
    assert row["stdev_delta"] > 0
    assert row["interpretation"] == "descriptive_only"


def test_scn004_prepulse_extraction_fault_reduces_actual_prepulse_energy():
    result = run_fault_comparison("SCN-004")
    row = next(
        item for item in result["comparisons"]
        if item["fault_code"] == "PP-F02" and item["signal"] == "PP_ENERGY_ACT"
    )
    assert row["status"] == "comparable"
    assert row["baseline"]["count"] > 10
    assert row["fault"]["count"] > 10
    assert row["delta"] < 0
    assert row["interpretation"] == "descriptive_only"


def test_fault_sample_collector_deduplicates_unchanged_bus_snapshot():
    from euv_sim.workbench.fault_experiments import _collecting_callback

    rows = []
    observe = _collecting_callback(rows)
    update = {"sim_time_s": 0.1, "signals": {"DG_DROP_DIAM": {
        "value": 2.5e-6, "time_ns": 100000000, "quality": 0, "usable": True
    }}}
    observe(update)
    observe(update)
    assert len(rows) == 1
