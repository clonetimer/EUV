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


def test_scn004_per_drop_prepulse_energy_pairs_by_drop_id():
    from euv_sim.workbench.fault_experiments import run_fault_comparison
    result = run_fault_comparison("SCN-004")
    row = next(x for x in result["drop_comparisons"] if x["fault_code"] == "PP-F02" and x["signal"] == "PP_ENERGY_ACT")
    assert row["status"] == "paired"
    assert row["matched_drop_ids"] > 10
    assert row["paired_delta_median"] < 0
    assert all("drop_id" in item for item in row["paired"])


def test_scn005_per_drop_conversion_efficiency_pairs_by_drop_id():
    from euv_sim.workbench.fault_experiments import run_fault_comparison
    result = run_fault_comparison("SCN-005")
    row = next(x for x in result["drop_comparisons"] if x["fault_code"] == "PL-F01" and x["signal"] == "EUV_CE")
    assert row["status"] == "paired"
    assert row["matched_drop_ids"] > 10
    assert row["paired_delta_median"] < 0


def test_scn003_per_drop_diameter_pairs_preserve_dispersion_evidence():
    from euv_sim.workbench.fault_experiments import run_fault_comparison
    result = run_fault_comparison("SCN-003")
    row = next(x for x in result["drop_comparisons"] if x["fault_code"] == "DG-F04" and x["signal"] == "DG_DROP_DIAM")
    assert row["status"] == "paired"
    assert row["matched_drop_ids"] > 10
    assert row["baseline"]["stdev"] is not None
    assert row["fault"]["stdev"] > row["baseline"]["stdev"]


def test_drop_id_pairs_include_multi_drop_effect_distribution():
    from euv_sim.workbench.fault_experiments import run_fault_comparison
    result = run_fault_comparison("SCN-005")
    row = next(x for x in result["drop_comparisons"] if x["fault_code"] == "PL-F01" and x["signal"] == "EUV_CE")
    assert row["matched_drop_ids"] > 10
    assert row["paired_delta_mean"] is not None
    assert row["paired_delta_stdev"] is not None
    assert row["paired_delta_min"] <= row["paired_delta_median"] <= row["paired_delta_max"]
    assert 0.0 <= row["changed_fraction"] <= 1.0

def test_fault_sample_collector_keeps_missing_quality_unknown():
    from euv_sim.workbench.fault_experiments import _collecting_callback
    rows = []
    observe = _collecting_callback(rows)
    observe({"sim_time_s": 0.1, "signals": {
        "EUV_CE": {"value": 0.03, "time_ns": 100000000}
    }})
    assert len(rows) == 1
    assert rows[0]["usable"] is None
    assert rows[0]["quality"] is None


def test_fault_window_stats_separate_usable_unknown_and_unusable_samples():
    from euv_sim.workbench.fault_experiments import _window_stats
    rows = [
        {"signal": "EUV_CE", "time_s": 1.0, "value": 0.03, "usable": True},
        {"signal": "EUV_CE", "time_s": 2.0, "value": 0.02, "usable": False},
        {"signal": "EUV_CE", "time_s": 3.0, "value": 0.01, "usable": None},
    ]
    result = _window_stats(rows, "EUV_CE", 0.0, 4.0)
    assert result["count"] == 1
    assert result["raw_count"] == 3
    assert result["excluded_unusable_count"] == 1
    assert result["unknown_quality_count"] == 1
    assert result["median"] == 0.03
