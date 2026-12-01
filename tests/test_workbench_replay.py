"""Tests for read-only HDF5 history and time-cursor replay."""
import h5py
import numpy as np
import pytest

from euv_sim.workbench.replay import list_history, read_replay


def _write_archive(root, run_id):
    folder = root / run_id
    folder.mkdir()
    path = folder / "result.h5"
    with h5py.File(path, "w") as f:
        meta = f.create_group("run_metadata")
        meta.attrs["scenario"] = "SCN-002"
        meta.attrs["execution_mode"] = "realtime"
        meta.attrs["t_end_s"] = 2.0
        time = f.create_group("time")
        time.create_dataset("slow", data=np.asarray([0.0, 1.0, 2.0]))
        dtype = np.dtype([("t_ns", "u8"), ("seq", "u8"),
                          ("drop_id", "i8"), ("kind", "S24")])
        time.create_dataset("events", data=np.asarray([
            (500_000_000, 1, 7, b"drop.spawn"),
            (1_500_000_000, 2, 7, b"laser.mainpulse"),
        ], dtype=dtype))
        slow = f.create_group("devices/slow")
        slow.create_dataset("PRESSURE_ZONES", data=np.asarray([10.0, 9.0, 8.0]))
        pulses = f.create_group("pulses")
        pulse = pulses.create_group("7")
        state = pulse.create_group("droplet_state")
        state.create_dataset("t_spawn", data=0.5)
        alarms_dtype = np.dtype([("time_s", "f8"), ("le_id", "S8"),
                                 ("severity", "i2"), ("code", "S16"),
                                 ("drop_id", "i8")])
        f.create_dataset("alarms", data=np.asarray([
            (1.25, b"LE-10", 2, b"VAC-WARN", 7)
        ], dtype=alarms_dtype))
        f.create_dataset("energy_balance", data=np.asarray([1.0, 0.9]))
        f["energy_balance"].attrs["names"] = ["input", "output"]
    return path


def test_history_lists_archives_and_replay_seeks_by_simulation_time(tmp_path):
    run_id = "a" * 32
    _write_archive(tmp_path, run_id)

    history = list_history(tmp_path)
    assert len(history) == 1
    assert history[0]["run_id"] == run_id
    assert history[0]["scenario"] == "SCN-002"
    assert history[0]["execution_mode"] == "realtime"
    assert history[0]["event_count"] == 2

    frame = read_replay(tmp_path, run_id, time_s=1.0)
    assert frame["cursor_time_s"] == 1.0
    assert frame["progress"] == 0.5
    assert len(frame["events"]) == 1
    assert frame["events"][0]["kind"] == "drop.spawn"
    assert frame["signals"]["PRESSURE_ZONES"]["value"] == 9.0
    assert frame["signals"]["PRESSURE_ZONES"]["unit"] == "Pa"
    assert frame["signal_history"]["PRESSURE_ZONES"] == [
        {"time_s": 0.0, "value": 10.0, "unit": "Pa"},
        {"time_s": 1.0, "value": 9.0, "unit": "Pa"},
    ]
    assert len(frame["pulses"]) == 1
    assert len(frame["alarms"]) == 0
    assert frame["balances"]["energy_balance"] == {"input": 1.0, "output": 0.9}


def test_replay_clamps_cursor_and_rejects_path_traversal(tmp_path):
    run_id = "b" * 32
    _write_archive(tmp_path, run_id)
    end = read_replay(tmp_path, run_id, time_s=99)
    assert end["cursor_time_s"] == 2.0
    assert len(end["events"]) == 2

    with pytest.raises(ValueError, match="run_id"):
        read_replay(tmp_path, "../outside")
    with pytest.raises(FileNotFoundError):
        read_replay(tmp_path, "c" * 32)
