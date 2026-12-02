"""Server-side workbench state tests for telemetry history fidelity."""

from euv_sim.workbench.server import WorkbenchState


def test_signal_history_keeps_one_point_per_native_sample_timestamp(tmp_path):
    state = WorkbenchState(output_root=str(tmp_path))
    run_id = "a" * 32
    state.runs[run_id] = {
        "run_id": run_id, "scenario": "SCN-002", "status": "running",
        "progress": None, "signals": {}, "signal_history": {},
        "alarms": [], "result": None, "error": None, "events": [],
    }
    messages = [
        {"type": "progress", "data": {"phase": "running", "signals": {
            "PRESSURE_ZONES": {"value": 1.0, "time_ns": 100, "unit": "Pa", "quality": 0, "usable": True}
        }}},
        {"type": "progress", "data": {"phase": "running", "signals": {
            "PRESSURE_ZONES": {"value": 1.25, "time_ns": 100, "unit": "Pa", "quality": 128, "usable": False}
        }}},
        {"type": "progress", "data": {"phase": "running", "signals": {
            "PRESSURE_ZONES": {"value": 1.5, "time_ns": 200, "unit": "Pa", "quality": 0, "usable": True}
        }}},
    ]
    state.manager.poll = lambda requested_run_id: messages
    state.manager.status = lambda requested_run_id: {"process_alive": True}

    result = state.get(run_id)
    history = result["signal_history"]["PRESSURE_ZONES"]
    assert len(history) == 2
    assert [item["time_s"] for item in history] == [1e-7, 2e-7]
    assert [item["value"] for item in history] == [1.25, 1.5]
    assert history[0]["quality"] == 128
    assert history[0]["usable"] is False
    assert history[1]["usable"] is True
