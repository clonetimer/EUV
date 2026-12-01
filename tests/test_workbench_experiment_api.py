"""Tests for asynchronous fault experiment API task lifecycle."""
import time

import pytest

from euv_sim.workbench import server
from euv_sim.workbench.server import WorkbenchState


def test_fault_experiment_task_runs_async_and_returns_result(tmp_path, monkeypatch):
    def fake_run(scenario, baseline_h5=None, fault_h5=None, execution_mode="fast", seed=None):
        return {"scenario": scenario, "seed": seed, "baseline": {"path": baseline_h5},
                "fault_run": {"path": fault_h5}, "drop_comparisons": []}

    monkeypatch.setattr(server, "run_fault_comparison", fake_run)
    state = WorkbenchState(output_root=str(tmp_path))
    task_id = state.start_fault_experiment({"scenario_name": "SCN-005", "mode": "single", "seed": 123})
    deadline = time.monotonic() + 3
    task = state.get_fault_experiment(task_id)
    while task["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.01)
        task = state.get_fault_experiment(task_id)
    assert task["status"] == "completed"
    assert task["result"]["seed"] == 123
    assert (tmp_path / "fault-experiments" / task_id).is_dir()


def test_fault_experiment_api_rejects_duplicate_seeds_and_baseline_scenario(tmp_path):
    state = WorkbenchState(output_root=str(tmp_path))
    with pytest.raises(ValueError, match="不得重复"):
        state.start_fault_experiment({"scenario_name": "SCN-005", "mode": "multi_seed", "seeds": [1, 1]})
    with pytest.raises(ValueError, match="故障的场景"):
        state.start_fault_experiment({"scenario_name": "SCN-001", "mode": "single"})
