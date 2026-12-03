"""Multi-seed paired fault experiment tests."""
from euv_sim.workbench.fault_experiments import run_fault_multiseed


def test_scn005_multiseed_summary_uses_distinct_seeds_and_paired_drop_deltas():
    result = run_fault_multiseed("SCN-005", seeds=[101, 202])
    assert result["method"] == "multi_seed_paired_drop_id"
    assert result["seeds"] == [101, 202]
    assert len(result["runs"]) == 2
    assert all(run["baseline"]["run_metadata"]["random_seed"] == run["seed"]
               for run in result["runs"])
    assert all(run["fault_run"]["run_metadata"]["random_seed"] == run["seed"]
               for run in result["runs"])
    row = next(item for item in result["summaries"]
               if item["fault_code"] == "PL-F01" and item["signal"] == "EUV_CE")
    assert row["seed_count"] == 2
    assert row["stdev_seed_delta"] is not None
    assert row["ci95_normal_approx"] is not None
    assert row["interpretation"] == "multi_seed_descriptive"


def test_multiseed_runner_rejects_empty_or_duplicate_seed_list():
    import pytest
    from euv_sim.workbench.fault_experiments import run_fault_multiseed

    with pytest.raises(ValueError, match="seeds"):
        run_fault_multiseed("SCN-005", seeds=[])
    with pytest.raises(ValueError, match="seeds"):
        run_fault_multiseed("SCN-005", seeds=[7, 7])



def test_multiseed_runner_assigns_separate_hdf5_paths_per_seed(tmp_path, monkeypatch):
    from euv_sim.workbench import fault_experiments

    calls = []
    def fake_comparison(scenario, execution_mode="fast", seed=None,
                        baseline_h5=None, fault_h5=None):
        calls.append((seed, baseline_h5, fault_h5))
        return {"seed": seed, "drop_comparisons": [], "baseline": {},
                "fault_run": {}}

    monkeypatch.setattr(fault_experiments, "run_fault_comparison", fake_comparison)
    result = run_fault_multiseed("SCN-005", [11, 22], output_root=str(tmp_path))
    assert len(result["runs"]) == 2
    assert len(calls) == 2
    assert calls[0][1] != calls[1][1]
    assert calls[0][2] != calls[1][2]
    assert all((tmp_path / ("seed_" + str(seed))).is_dir() for seed in (11, 22))
