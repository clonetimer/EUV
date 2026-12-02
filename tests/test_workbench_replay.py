"""Tests for read-only HDF5 history and time-cursor replay."""
import h5py
import numpy as np
import pytest

from euv_sim.workbench.replay import list_history, read_replay, read_drop_chain, compare_drop_chain_archives, read_paired_signal_history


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
        slow_quality = f.create_group("devices/slow_quality")
        slow_quality.create_dataset("PRESSURE_ZONES", data=np.asarray([0, 128, 0], dtype=np.uint16))
        slow_usable = f.create_group("devices/slow_usable")
        slow_usable.create_dataset("PRESSURE_ZONES", data=np.asarray([True, True, True], dtype=np.bool_))
        pulses = f.create_group("pulses")
        pulse = pulses.create_group("7")
        state = pulse.create_group("droplet_state")
        state.create_dataset("t_spawn", data=0.5)
        state.create_dataset("d", data=25e-6)
        state.create_dataset("v", data=70.0)
        pre = pulse.create_group("pre_pulse")
        pre.create_dataset("energy", data=0.4)
        plasma = pulse.create_group("euv_source")
        plasma.create_dataset("ce", data=0.03)
        plasma.create_dataset("E_IB", data=0.5)
        collector = pulse.create_group("collector_if")
        collector.create_dataset("E_IB", data=0.5)
        collector.create_dataset("E_IF", data=0.01)
        collector.create_dataset("collect_frac", data=0.5)
        collector.create_dataset("R", data=0.8)
        collector.create_dataset("T_geom", data=0.5)
        collector.create_dataset("T_spectral", data=0.5)
        collector.create_dataset("T_gas", data=0.2)
        measurements = pulse.create_group("measurements")
        measurements.create_dataset("E", data=0.009)
        quality = pulse.create_group("quality_flags")
        quality.create_dataset("fired", data=1)
        alarms_dtype = np.dtype([("time_s", "f8"), ("le_id", "S8"),
                                 ("severity", "i2"), ("code", "S16"),
                                 ("drop_id", "i8")])
        f.create_dataset("alarms", data=np.asarray([
            (1.25, b"LE-10", 2, b"VAC-WARN", 7)
        ], dtype=alarms_dtype))
        f.create_dataset("energy_balance", data=np.asarray([1.0, 0.9, 0.01]))
        f["energy_balance"].attrs["names"] = ["input", "output", "if_dose_delivered_J"]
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
    assert frame["signals"]["PRESSURE_ZONES"]["quality"] == 128
    assert frame["signals"]["PRESSURE_ZONES"]["usable"] is True
    assert frame["signal_history"]["PRESSURE_ZONES"] == [
        {"time_s": 0.0, "value": 10.0, "unit": "Pa", "quality": 0, "usable": True},
        {"time_s": 1.0, "value": 9.0, "unit": "Pa", "quality": 128, "usable": True},
    ]
    assert len(frame["pulses"]) == 1
    assert len(frame["alarms"]) == 0
    assert frame["balances"]["energy_balance"] == {"input": 1.0, "output": 0.9, "if_dose_delivered_J": 0.01}
    assert frame["cross_stage_checks"]["le07_to_le08_optical_energy"]["status"] == "consistent_with_archived_transfer_equation"
    assert frame["cross_stage_checks"]["le07_to_le08_optical_energy"]["checked_drop_count"] == 1
    assert frame["cross_stage_checks"]["le07_to_le08_optical_energy"]["le14_dose_accumulation"]["status"] == "consistent_with_archived_drop_sum"
    assert frame["balance_checks"]["energy_partition"]["status"] == "not_assessable_missing_components"
    assert frame["balance_checks"]["tin_mass_accounting"]["status"] == "not_assessable_missing_components"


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


def test_read_drop_chain_returns_archived_process_stages_and_related_events(tmp_path):
    run_id = "d" * 32
    _write_archive(tmp_path, run_id)
    result = read_drop_chain(tmp_path, run_id, 7)
    assert result["drop_id"] == 7
    assert result["t_spawn"] == pytest.approx(0.5)
    stages = {item["section"]: item for item in result["chain"]}
    assert stages["droplet_state"]["data"]["d"] == pytest.approx(25e-6)
    assert stages["pre_pulse"]["data"]["energy"] == pytest.approx(0.4)
    assert stages["euv_source"]["data"]["ce"] == pytest.approx(0.03)
    assert stages["collector_if"]["data"]["E_IF"] == pytest.approx(0.01)
    assert stages["measurements"]["data"]["E"] == pytest.approx(0.009)
    assert result["events"][0]["kind"] == "drop.spawn"
    assert result["alarms"][0]["code"] == "VAC-WARN"


def test_read_drop_chain_rejects_unknown_drop_id(tmp_path):
    run_id = "e" * 32
    _write_archive(tmp_path, run_id)
    with pytest.raises(KeyError, match="DROP_ID"):
        read_drop_chain(tmp_path, run_id, 999)


def test_compare_drop_chain_archives_reports_first_observed_stage_difference(tmp_path):
    baseline_root = tmp_path / "baseline"
    fault_root = tmp_path / "fault"
    baseline_root.mkdir()
    fault_root.mkdir()
    _write_archive(baseline_root, "f" * 32)
    _write_archive(fault_root, "g" * 32)
    baseline_path = baseline_root / ("f" * 32) / "result.h5"
    fault_path = fault_root / ("g" * 32) / "result.h5"
    import h5py
    with h5py.File(fault_path, "a") as f:
        f["pulses/7/euv_source/ce"][()] = 0.015
        f["pulses/7/pre_pulse/energy"][()] = 0.2
    result = compare_drop_chain_archives(baseline_path, fault_path, 7)
    assert result["first_observed_difference"]["stage"] == "预脉冲作用"
    stages = {item["section"]: item for item in result["stages"]}
    assert stages["pre_pulse"]["fields"][0]["delta"] == pytest.approx(-0.2)
    euv_fields = {field["field"]: field for field in stages["euv_source"]["fields"]}
    assert euv_fields["ce"]["delta"] == pytest.approx(-0.015)
    assert result["interpretation"] == "descriptive_propagation_evidence"
    assert result["topology"]["semantics"] == "process_order_only_not_causality"
    assert result["topology"]["nodes"][2]["id"] == "LE-03"
    assert result["topology"]["edges"][1]["to"] == "LE-03"
    assert result["propagation_path"][2]["evidence_type"] == "observed_archive_difference"
    assert result["propagation_path"][2]["edge_semantics"] == "process_order_only_not_causality"


def test_compare_drop_chain_archives_rejects_missing_drop_id(tmp_path):
    baseline_root = tmp_path / "baseline"
    fault_root = tmp_path / "fault"
    baseline_root.mkdir()
    fault_root.mkdir()
    _write_archive(baseline_root, "h" * 32)
    _write_archive(fault_root, "i" * 32)
    with pytest.raises(KeyError, match="DROP_ID"):
        compare_drop_chain_archives(baseline_root / ("h" * 32) / "result.h5", fault_root / ("i" * 32) / "result.h5", 999)



def test_read_paired_signal_history_preserves_native_times_without_interpolation(tmp_path):
    baseline_root = tmp_path / "baseline_pair"
    fault_root = tmp_path / "fault_pair"
    baseline_root.mkdir()
    fault_root.mkdir()
    baseline_path = _write_archive(baseline_root, "j" * 32)
    fault_path = _write_archive(fault_root, "k" * 32)
    with h5py.File(fault_path, "a") as f:
        f["devices/slow/PRESSURE_ZONES"][...] = np.asarray([11.0, 10.0, 9.0])

    result = read_paired_signal_history(
        baseline_path, fault_path, "PRESSURE_ZONES"
    )
    assert result["baseline"] == [
        {"time_s": 0.0, "value": 10.0, "quality": 0, "usable": True},
        {"time_s": 1.0, "value": 9.0, "quality": 128, "usable": True},
        {"time_s": 2.0, "value": 8.0, "quality": 0, "usable": True},
    ]
    assert result["fault"] == [
        {"time_s": 0.0, "value": 11.0, "quality": 0, "usable": True},
        {"time_s": 1.0, "value": 10.0, "quality": 128, "usable": True},
        {"time_s": 2.0, "value": 9.0, "quality": 0, "usable": True},
    ]
    assert result["alignment"] == "native_sample_times_no_interpolation"
    assert result["baseline_summary"]["count"] == 3
    assert result["fault_summary"]["mean"] == pytest.approx(10.0)
    assert result["fault_summary"]["min"] == pytest.approx(9.0)
    assert result["fault_summary"]["max"] == pytest.approx(11.0)
    windowed = read_paired_signal_history(
        baseline_path, fault_path, "PRESSURE_ZONES",
        [{"le_id": "LE-10", "fault_code": "VT-F01",
          "start_s": 1.0, "end_s": 2.0}],
    )
    window = windowed["fault_windows"][0]
    assert window["baseline"]["before"]["count"] == 1
    assert window["baseline"]["during"]["count"] == 1
    assert window["baseline"]["after"]["count"] == 1
    assert window["fault"]["during"]["mean"] == pytest.approx(10.0)
    assert window["fault"]["during"]["window_start_s"] == 1.0
    assert window["fault"]["during"]["window_end_s"] == 2.0
    assert window["recovery"]["absolute_deviation"] == pytest.approx(1.0)
    assert window["recovery"]["relative_deviation"] == pytest.approx(1.0 / 8.0)
    assert window["recovery"]["status"] == "not_classified_no_recovery_tolerance"
    assert window["recovery"]["recovery_time_s"] is None


def test_read_paired_signal_history_returns_empty_for_missing_signal(tmp_path):
    baseline_root = tmp_path / "baseline_missing"
    fault_root = tmp_path / "fault_missing"
    baseline_root.mkdir()
    fault_root.mkdir()
    baseline_path = _write_archive(baseline_root, "l" * 32)
    fault_path = _write_archive(fault_root, "m" * 32)
    with h5py.File(fault_path, "a") as f:
        del f["devices/slow/PRESSURE_ZONES"]
    result = read_paired_signal_history(
        baseline_path, fault_path, "PRESSURE_ZONES"
    )
    assert result["baseline"]
    assert result["fault"] == []



def test_read_paired_signal_history_rejects_unknown_signal(tmp_path):
    with pytest.raises(ValueError, match="unknown signal"):
        read_paired_signal_history(tmp_path / "baseline.h5", tmp_path / "fault.h5", "../outside")



def test_multiseed_recovery_summary_reports_deviation_distribution_without_verdict():
    from euv_sim.workbench.replay import summarize_multiseed_recovery

    results = [
        {"seed": 1, "fault_windows": [{
            "le_id": "LE-10", "fault_code": "VT-F01",
            "baseline": {"after": {"count": 5}},
            "fault": {"after": {"count": 5}},
            "recovery": {"absolute_deviation": 2.0,
                         "relative_deviation": 0.2,
                         "status": "not_classified_no_recovery_tolerance"},
        }]},
        {"seed": 2, "fault_windows": [{
            "le_id": "LE-10", "fault_code": "VT-F01",
            "baseline": {"after": {"count": 4}},
            "fault": {"after": {"count": 4}},
            "recovery": {"absolute_deviation": 4.0,
                         "relative_deviation": 0.4,
                         "status": "not_classified_no_recovery_tolerance"},
        }]},
        {"seed": 3, "fault_windows": []},
    ]
    summary = summarize_multiseed_recovery(results)
    item = summary["summaries"][0]
    assert item["seed_count"] == 3
    assert item["available_seed_count"] == 2
    assert len(item["seed_results"]) == 3
    assert item["seed_results"][2]["status"] == "no_window"
    assert item["absolute_deviation"]["mean"] == pytest.approx(3.0)
    assert item["absolute_deviation"]["median"] == pytest.approx(3.0)
    assert item["absolute_deviation"]["min"] == pytest.approx(2.0)
    assert item["absolute_deviation"]["max"] == pytest.approx(4.0)
    assert item["absolute_deviation"]["std"] == pytest.approx(2 ** 0.5)
    assert item["classified_recovery_count"] == 0
    assert item["status"] == "descriptive_only_no_recovery_tolerance"
    assert summary["interpretation"] == "multi_seed_descriptive_recovery_deviation"

def test_read_replay_marks_quality_metadata_unknown_for_legacy_archives(tmp_path):
    run_id = "d" * 32
    path = _write_archive(tmp_path, run_id)
    with h5py.File(path, "a") as f:
        del f["devices/slow_quality/PRESSURE_ZONES"]
        del f["devices/slow_usable/PRESSURE_ZONES"]
    frame = read_replay(tmp_path, run_id, time_s=1.0)
    sample = frame["signals"]["PRESSURE_ZONES"]
    assert sample["quality"] is None
    assert sample["usable"] is None
    history_sample = frame["signal_history"]["PRESSURE_ZONES"][1]
    assert history_sample["quality"] is None
    assert history_sample["usable"] is None

def test_paired_signal_statistics_exclude_archived_unusable_samples(tmp_path):
    baseline_root = tmp_path / "baseline_quality"
    fault_root = tmp_path / "fault_quality"
    baseline_root.mkdir()
    fault_root.mkdir()
    baseline_path = _write_archive(baseline_root, "p" * 32)
    fault_path = _write_archive(fault_root, "q" * 32)
    for path in (baseline_path, fault_path):
        with h5py.File(path, "a") as f:
            f["devices/slow_usable/PRESSURE_ZONES"][2] = False
    result = read_paired_signal_history(baseline_path, fault_path, "PRESSURE_ZONES")
    assert len(result["baseline"]) == 3
    assert result["baseline"][2]["usable"] is False
    assert result["baseline_summary"]["raw_count"] == 3
    assert result["baseline_summary"]["count"] == 2
    assert result["baseline_summary"]["excluded_unusable_count"] == 1
    assert result["baseline_summary"]["verified_usable_count"] == 2
    assert result["baseline_summary"]["unknown_quality_count"] == 0
    assert result["baseline_summary"]["quality_completeness"] == "complete"
    assert result["baseline_summary"]["mean"] == pytest.approx(9.5)
    assert result["fault_summary"]["count"] == 2

def test_paired_signal_summary_labels_legacy_quality_as_unknown(tmp_path):
    baseline_root = tmp_path / "baseline_legacy_quality"
    fault_root = tmp_path / "fault_legacy_quality"
    baseline_root.mkdir()
    fault_root.mkdir()
    baseline_path = _write_archive(baseline_root, "e" * 32)
    fault_path = _write_archive(fault_root, "f" * 32)
    for path in (baseline_path, fault_path):
        with h5py.File(path, "a") as f:
            del f["devices/slow_quality/PRESSURE_ZONES"]
            del f["devices/slow_usable/PRESSURE_ZONES"]
    result = read_paired_signal_history(baseline_path, fault_path, "PRESSURE_ZONES")
    summary = result["baseline_summary"]
    assert summary["count"] == 3
    assert summary["verified_usable_count"] == 0
    assert summary["unknown_quality_count"] == 3
    assert summary["excluded_unusable_count"] == 0
    assert summary["quality_completeness"] == "unknown"

def test_archived_balance_audit_reports_energy_and_tin_mass_closure():
    from euv_sim.workbench.replay import audit_archived_balances
    balances = {
        "energy_balance": {
            "laser_on_target_J": 10.0, "euv_inband_J": 1.0,
            "euv_outband_J": 1.0, "kinetic_J": 1.0,
            "backreflected_J": 1.0, "transmitted_J": 2.0,
            "residual_heat_J": 4.0,
        },
        "mass_balance": {
            "tin_dispensed_kg": 10e-9, "tin_fired_kg": 6e-9,
            "tin_dumped_kg": 4e-9, "tin_to_collector_kg": 2e-9,
            "tin_to_if_kg": 1e-9, "tin_captured_kg": 1e-9,
            "tin_pumped_or_other_kg": 2e-9,
        },
    }
    result = audit_archived_balances(balances)
    assert result["energy_partition"]["status"] == "within_roundoff_tolerance"
    assert result["energy_partition"]["closure_residual_J"] == pytest.approx(0.0)
    assert result["tin_mass_accounting"]["status"] == "within_roundoff_tolerance"
    assert result["tin_fate_accounting"]["status"] == "within_roundoff_tolerance"


def test_archived_balance_audit_flags_nonclosure_and_missing_components():
    from euv_sim.workbench.replay import audit_archived_balances
    result = audit_archived_balances({
        "energy_balance": {"laser_on_target_J": 10.0, "euv_inband_J": 2.0},
        "mass_balance": {
            "tin_dispensed_kg": 1.0, "tin_fired_kg": 0.2, "tin_dumped_kg": 0.2,
            "tin_to_collector_kg": 0.05, "tin_to_if_kg": 0.05,
            "tin_captured_kg": 0.05, "tin_pumped_or_other_kg": 0.05,
        },
    })
    assert result["energy_partition"]["status"] == "not_assessable_missing_components"
    assert "euv_outband_J" in result["energy_partition"]["missing_components"]
    assert result["tin_mass_accounting"]["status"] == "outside_roundoff_tolerance"
    assert result["tin_fate_accounting"]["status"] == "within_roundoff_tolerance"

def test_if_energy_transfer_audit_reconstructs_per_drop_optical_energy():
    from euv_sim.workbench.replay import audit_if_energy_transfer
    pulse = {
        "drop_id": 42,
        "euv_source": {"E_IB": 2.0},
        "collector_if": {
            "E_IB": 2.0, "E_IF": 0.1, "collect_frac": 0.5,
            "R": 0.8, "T_geom": 0.5, "T_spectral": 0.5, "T_gas": 0.5,
        },
    }
    result = audit_if_energy_transfer([pulse])
    assert result["status"] == "consistent_with_archived_transfer_equation"
    assert result["checked_drop_count"] == 1
    assert result["drop_results"][0]["drop_id"] == 42
    assert result["drop_results"][0]["E_IF_reconstructed_J"] == pytest.approx(0.1)


def test_if_energy_transfer_audit_reports_missing_factors_and_mismatch():
    from euv_sim.workbench.replay import audit_if_energy_transfer
    complete = {
        "drop_id": 7,
        "euv_source": {"E_IB": 1.0},
        "collector_if": {
            "E_IF": 0.2, "collect_frac": 0.5, "R": 0.8,
            "T_geom": 0.5, "T_spectral": 0.5, "T_gas": 0.5,
        },
    }
    missing = {"drop_id": 8, "euv_source": {"E_IB": 1.0}, "collector_if": {"E_IF": 0.1}}
    result = audit_if_energy_transfer([complete, missing])
    assert result["status"] == "inconsistent"
    assert result["checked_drop_count"] == 1
    assert result["missing_transfer_data_count"] == 1
    assert result["inconsistent_drop_count"] == 1

def test_if_energy_transfer_audit_reconciles_le14_cumulative_dose():
    from euv_sim.workbench.replay import audit_if_energy_transfer
    pulse = {
        "drop_id": 42,
        "quality_flags": {"fired": True},
        "euv_source": {"E_IB": 2.0},
        "collector_if": {
            "E_IF": 0.1, "collect_frac": 0.5, "R": 0.8,
            "T_geom": 0.5, "T_spectral": 0.5, "T_gas": 0.5,
        },
    }
    result = audit_if_energy_transfer(
        [pulse], {"energy_balance": {"if_dose_delivered_J": 0.1}}
    )
    assert result["le14_dose_accumulation"]["status"] == "consistent_with_archived_drop_sum"
    assert result["le14_dose_accumulation"]["residual_J"] == pytest.approx(0.0)
