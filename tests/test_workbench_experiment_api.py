"""Tests for asynchronous fault experiment API task lifecycle."""
import json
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



def test_completed_experiment_task_is_restored_after_state_recreation(tmp_path, monkeypatch):
    def fake_run(scenario, baseline_h5=None, fault_h5=None, execution_mode="fast", seed=None):
        return {"scenario": scenario, "seed": seed, "drop_comparisons": []}

    monkeypatch.setattr(server, "run_fault_comparison", fake_run)
    first = WorkbenchState(output_root=str(tmp_path))
    task_id = first.start_fault_experiment({"scenario_name": "SCN-005", "mode": "single", "seed": 321})
    deadline = time.monotonic() + 3
    task = first.get_fault_experiment(task_id)
    while task["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.01)
        task = first.get_fault_experiment(task_id)
    assert task["status"] == "completed"

    restarted = WorkbenchState(output_root=str(tmp_path))
    restored = restarted.get_fault_experiment(task_id)
    assert restored["status"] == "completed"
    assert restored["result"]["seed"] == 321


def test_running_experiment_is_marked_interrupted_after_restart(tmp_path):
    state = WorkbenchState(output_root=str(tmp_path))
    task_id = "a" * 32
    task = {"task_id": task_id, "scenario": "SCN-005", "mode": "multi_seed",
            "seeds": [11, 22, 33], "execution_mode": "realtime",
            "status": "running", "result": None, "error": None}
    state.experiments[task_id] = task
    state._persist_experiment(task)

    restarted = WorkbenchState(output_root=str(tmp_path))
    restored = restarted.get_fault_experiment(task_id)
    assert restored["status"] == "interrupted"
    assert restored["seeds"] == [11, 22, 33]
    assert restored["execution_mode"] == "realtime"
    assert restored["mode"] == "multi_seed"
    assert "HDF5" in restored["error"]



def test_experiment_manifest_is_written_and_restored_with_result(tmp_path, monkeypatch):
    def fake_run(scenario, baseline_h5=None, fault_h5=None, execution_mode="fast", seed=None):
        return {"scenario": scenario, "seed": seed, "drop_comparisons": []}

    monkeypatch.setattr(server, "run_fault_comparison", fake_run)
    state = WorkbenchState(output_root=str(tmp_path))
    task_id = state.start_fault_experiment({
        "scenario_name": "SCN-005", "mode": "single", "seed": 77,
        "execution_mode": "realtime",
    })
    deadline = time.monotonic() + 3
    task = state.get_fault_experiment(task_id)
    while task["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.01)
        task = state.get_fault_experiment(task_id)

    manifest = tmp_path / "fault-experiments" / task_id / "task.json"
    assert manifest.is_file()
    manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
    assert manifest_data["seeds"] == [77]
    assert manifest_data["execution_mode"] == "realtime"
    restored = WorkbenchState(output_root=str(tmp_path)).get_fault_experiment(task_id)
    assert restored["status"] == "completed"
    assert restored["result"]["seed"] == 77
    assert restored["seeds"] == [77]
    assert restored["execution_mode"] == "realtime"


def test_experiment_task_manifest_rejects_invalid_task_id(tmp_path):
    state = WorkbenchState(output_root=str(tmp_path))
    with pytest.raises(KeyError):
        state.get_fault_experiment("../escape")
