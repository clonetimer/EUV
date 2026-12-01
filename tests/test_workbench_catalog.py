"""Regression tests for the framework-independent workbench catalog."""
import math
import pytest

from euv_sim.workbench.catalog import (
    list_devices, list_parameters, list_scenarios, list_signals,
    validate_parameter_overrides,
)


def test_workbench_catalog_reflects_native_simulation():
    devices = list_devices()
    scenarios = list_scenarios()
    signals = list_signals()
    parameters = list_parameters()

    assert len(devices) == 14
    assert {d["le_id"] for d in devices} == {f"LE-{i:02d}" for i in range(1, 15)}
    assert {s["name"] for s in scenarios} == {f"SCN-{i:03d}" for i in range(1, 13)}
    assert len(signals) >= 50
    assert parameters
    assert all("unit" in p and "default" in p for p in parameters)


def test_scenario_catalog_does_not_claim_fault_acceptance_that_does_not_exist():
    scenarios = {s["name"]: s for s in list_scenarios()}
    assert scenarios["SCN-001"]["has_acceptance"] is True
    assert scenarios["SCN-002"]["has_acceptance"] is True
    for index in range(3, 13):
        scenario = scenarios[f"SCN-{index:03d}"]
        assert scenario["category"] == "fault"
        assert scenario["has_acceptance"] is False
        assert scenario["faults"]
        for fault in scenario["faults"]:
            assert fault["le_id"].startswith("LE-")
            assert fault["code"]
            assert fault["t_start_s"] < fault["t_end_s"]


def test_parameter_override_validator_accepts_known_finite_values():
    result = validate_parameter_overrides({"LE-01": {"f_drop_sp_Hz": 120.0}})
    assert result == {"LE-01": {"f_drop_sp_Hz": 120.0}}


@pytest.mark.parametrize("overrides", [
    {"LE-99": {"anything": 1}},
    {"LE-01": {"not_a_real_parameter": 1}},
    {"LE-01": {"f_drop_sp_Hz": float("nan")}},
    {"LE-01": {"f_drop_sp_Hz": float("inf")}},
    {"LE-01": {"f_drop_sp_Hz": "fast"}},
])
def test_parameter_override_validator_rejects_unsafe_or_unknown_values(overrides):
    with pytest.raises(ValueError):
        validate_parameter_overrides(overrides)



def test_scheduler_progress_hook_is_opt_in_and_cooperative_stop_is_macro_bounded():
    from types import SimpleNamespace
    from euv_sim.core.scheduler import Scheduler

    class Env:
        def step(self, dt):
            pass

    class Device:
        le_id = "LE-TEST"
        def initialize(self):
            pass
        def slow_step(self, t, dt):
            ctx.log.append({"time_s": t + dt, "le_id": "LE-TEST",
                            "severity": 2, "code": "TEST-ALARM",
                            "message": "observer test", "drop_id": None})

    class Bus:
        def snapshot(self):
            return {"TEST_SIGNAL": {"value": 3.0, "unit": "Pa",
                                    "time_ns": 100, "quality": 0,
                                    "usable": True}}
    ctx = SimpleNamespace(
        env=Env(), archiver=None, t=0.0, bus=Bus(), log=[], state={}
    )
    scheduler = Scheduler(ctx, object(), [Device()], dt_macro=0.1, t_end=1.0)
    updates = []

    def observe(update):
        updates.append(update)
        if update["phase"] == "running":
            scheduler.request_stop()

    scheduler.set_progress_callback(observe)
    scheduler.schedule(0.05, "test.event", {"drop_id": 7})
    scheduler.run()

    assert updates[0]["phase"] == "started"
    assert updates[-1]["phase"] == "stopped"
    assert scheduler.stopped is True
    assert scheduler.t == pytest.approx(0.1)
    assert updates[-1]["progress"] == pytest.approx(0.1)
    assert updates[-1]["signals"]["TEST_SIGNAL"]["value"] == 3.0
    assert updates[-1]["alarms_count"] == 1
    observed_alarms = [
        alarm for update in updates for alarm in update["new_alarms"]
    ]
    assert [alarm["code"] for alarm in observed_alarms] == ["TEST-ALARM"]
    observed_events = [
        event for update in updates for event in update["events"]
    ]
    assert observed_events == [{
        "time_s": 0.05, "sequence": 1, "kind": "test.event", "drop_id": 7
    }]


def test_bus_snapshot_preserves_sample_metadata_without_exposing_mutable_store():
    from euv_sim.core.signals import Bus, Direction, Port
    from euv_sim.core.units import Quality, Sample

    bus = Bus()
    bus.register_producer("LE-TEST", Port("PRESSURE", Direction.OUT, unit="Pa"))
    bus.write("PRESSURE", Sample(value=12.5, unit="Pa", time_ns=123,
                                 quality=Quality.DEGRADED))
    snapshot = bus.snapshot()

    assert snapshot["PRESSURE"]["value"] == 12.5
    assert snapshot["PRESSURE"]["unit"] == "Pa"
    assert snapshot["PRESSURE"]["time_ns"] == 123
    assert snapshot["PRESSURE"]["quality"] == int(Quality.DEGRADED)
    assert snapshot["PRESSURE"]["usable"] is True
    snapshot["PRESSURE"]["value"] = -1
    assert bus.value("PRESSURE") == 12.5



def test_prepare_run_uses_registered_scenario_and_validated_overrides():
    from euv_sim.workbench.service import prepare_run

    bundle, scenario = prepare_run(
        "SCN-002",
        {"LE-01": {"f_drop_sp_Hz": 125.0}},
        out_h5=None,
    )
    assert scenario.name == "SCN-002"
    assert bundle.ctx.params["LE-01"]["f_drop_sp_Hz"] == 125.0
    assert bundle.ctx.params["LE-12"]["E_if_sp_J"] > 0
    assert bundle.archiver.run_metadata["scenario"] == "SCN-002"


def test_prepare_run_rejects_unknown_scenario_before_building():
    from euv_sim.workbench.service import prepare_run

    with pytest.raises(ValueError, match="未知仿真场景"):
        prepare_run("SCN-999")



def test_local_run_manager_rejects_invalid_worker_configuration_and_unknown_run():
    from euv_sim.workbench.worker import LocalRunManager

    with pytest.raises(ValueError):
        LocalRunManager(max_workers=0)
    manager = LocalRunManager(output_root="unused-test-runs")
    with pytest.raises(KeyError, match="unknown run_id"):
        manager.status("missing-run")



def test_workbench_http_state_rejects_unknown_scenario_and_invalid_overrides(tmp_path):
    from euv_sim.workbench.server import WorkbenchState

    state = WorkbenchState(output_root=str(tmp_path))
    with pytest.raises(ValueError, match="未知仿真场景"):
        state.start({"scenario_name": "SCN-999"})
    with pytest.raises(ValueError, match="未知参数"):
        state.start({
            "scenario_name": "SCN-001",
            "parameter_overrides": {"LE-01": {"bad_key": 1}},
        })
    assert state.runs == {}



def test_scheduler_realtime_mode_paces_simulation_to_wall_clock():
    import time
    from types import SimpleNamespace
    from euv_sim.core.scheduler import Scheduler

    class Env:
        def step(self, dt):
            pass

    class Device:
        le_id = "LE-TEST"
        def initialize(self):
            pass
        def slow_step(self, t, dt):
            pass

    class Bus:
        def snapshot(self):
            return {}

    ctx = SimpleNamespace(env=Env(), archiver=None, t=0.0, bus=Bus(), log=[], state={})
    scheduler = Scheduler(
        ctx, object(), [Device()], dt_macro=0.02, t_end=0.06,
        realtime=True, realtime_speed=1.0,
    )
    started = time.monotonic()
    scheduler.run()
    elapsed = time.monotonic() - started

    assert scheduler.t == pytest.approx(0.06)
    assert elapsed >= 0.055
    assert elapsed < 0.5


def test_scheduler_rejects_nonpositive_realtime_speed():
    from types import SimpleNamespace
    from euv_sim.core.scheduler import Scheduler

    class Env:
        def step(self, dt):
            pass

    class Device:
        le_id = "LE-TEST"

    ctx = SimpleNamespace(env=Env(), archiver=None, t=0.0, bus=object(), log=[], state={})
    with pytest.raises(ValueError, match="realtime_speed"):
        Scheduler(ctx, object(), [Device()], realtime=True, realtime_speed=0)



def test_prepare_run_exposes_selected_realtime_mode_to_scheduler_and_archive():
    from euv_sim.workbench.service import prepare_run

    bundle, scenario = prepare_run("SCN-002", execution_mode="realtime")
    assert bundle.sched.realtime is True
    assert bundle.sched.realtime_speed == pytest.approx(1.0)
    assert bundle.archiver.run_metadata["execution_mode"] == "realtime"


def test_prepare_run_rejects_unknown_execution_mode():
    from euv_sim.workbench.service import prepare_run

    with pytest.raises(ValueError, match="execution_mode"):
        prepare_run("SCN-002", execution_mode="turbo")



def test_scheduler_external_stop_check_is_applied_before_next_macro_step():
    from types import SimpleNamespace
    from euv_sim.core.scheduler import Scheduler

    class Env:
        def step(self, dt):
            raise AssertionError("must not advance after stop request")

    class Device:
        le_id = "LE-TEST"
        def initialize(self):
            pass
        def slow_step(self, t, dt):
            pass

    ctx = SimpleNamespace(env=Env(), archiver=None, t=0.0, bus=object(), log=[], state={})
    scheduler = Scheduler(ctx, object(), [Device()], dt_macro=0.1, t_end=1.0)
    scheduler.set_stop_check(lambda: True)
    scheduler.run()
    assert scheduler.stopped is True
    assert scheduler.t == pytest.approx(0.0)
