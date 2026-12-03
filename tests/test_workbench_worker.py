"""End-to-end smoke test for the isolated worker process."""
import time

from euv_sim.workbench.worker import LocalRunManager


def test_spawn_worker_runs_scn002_and_writes_run_scoped_hdf5(tmp_path):
    manager = LocalRunManager(output_root=str(tmp_path), max_workers=1)
    run_id = manager.start("SCN-002")
    messages = []
    deadline = time.monotonic() + 60.0

    while time.monotonic() < deadline:
        messages.extend(manager.poll(run_id))
        status = manager.status(run_id)
        if not status["process_alive"]:
            # Allow multiprocessing.Queue's feeder thread to flush final result.
            time.sleep(0.2)
            messages.extend(manager.poll(run_id))
            break
        time.sleep(0.1)

    manager.join(run_id, timeout=1.0)
    result_messages = [m for m in messages if m.get("type") == "result"]
    error_messages = [m for m in messages if m.get("type") == "error"]

    assert not error_messages, error_messages
    assert len(result_messages) == 1
    result = result_messages[0]["data"]
    assert result["simulation_status"] == "completed"
    assert result["acceptance_status"] == "passed"
    assert (tmp_path / run_id / "result.h5").is_file()
