"""Application service for preparing and executing a single EUV workbench run.

The service is deliberately independent of FastAPI/Streamlit and performs no
filesystem path selection. A future worker owns the output directory and
passes its run-scoped HDF5 path here.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from ..scenarios import REGISTRY
from ..sim import SimBundle, build_sim, run
from .catalog import validate_parameter_overrides


DEFAULT_TRACK_SIGNALS = [
    "PRESSURE_ZONES", "COLL_R_REL", "COLL_LIFE_RUL",
    "THERMAL_NODES", "SOURCE_HEALTH",
]


def prepare_run(
    scenario_name: str,
    parameter_overrides: Optional[Dict[str, Dict[str, Any]]] = None,
    out_h5: Optional[str] = None,
    progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    track_signals: Optional[list[str]] = None,
    execution_mode: str = "fast",
    realtime_speed: float = 1.0,
    seed: Optional[int] = None,
) -> tuple[SimBundle, Any]:
    """Build a validated simulation bundle from a registered scenario."""
    if scenario_name not in REGISTRY:
        raise ValueError(f"未知仿真场景: {scenario_name}")
    if execution_mode not in ("fast", "realtime"):
        raise ValueError("execution_mode 必须为 fast 或 realtime")
    if realtime_speed <= 0:
        raise ValueError("realtime_speed 必须大于 0")
    scenario = REGISTRY[scenario_name]
    overrides = validate_parameter_overrides(parameter_overrides or {})
    params = scenario.build_params()
    for le_id, values in overrides.items():
        params.setdefault(le_id, {}).update(values)

    bundle = build_sim(
        t_end=scenario.t_end,
        dt_macro=scenario.dt_macro,
        seed=scenario.seed if seed is None else int(seed),
        params=params,
        out_h5=out_h5,
        scenario_name=scenario.name,
        track_slow=list(track_signals or DEFAULT_TRACK_SIGNALS),
        faults=scenario.faults,
        dose_setpoints=scenario.dose_setpoints,
        realtime=(execution_mode == "realtime"),
        realtime_speed=realtime_speed,
    )
    if progress_callback is not None:
        bundle.sched.set_progress_callback(progress_callback)
    return bundle, scenario


def execute_run(bundle: SimBundle, scenario: Any) -> dict:
    """Execute, archive, and report simulation vs. acceptance separately."""
    run(bundle)
    acceptance = "not_defined"
    acceptance_message = None
    if bundle.sched.stopped:
        acceptance = "not_run_stopped"
    elif scenario.accept is not None:
        try:
            scenario.accept(bundle)
            acceptance = "passed"
        except AssertionError as exc:
            acceptance = "failed"
            acceptance_message = str(exc)

    controller = next((device for device in bundle.devices if device.le_id == "LE-12"), None)
    controller_history = []
    if controller is not None:
        from ..devices.common import SourceState
        controller_history = [
            {"time_s": float(t), "state": int(state),
             "state_name": SourceState.NAMES.get(int(state), str(state))}
            for t, state in getattr(controller, "history", [])
        ]

    return {
        "scenario": scenario.name,
        "simulation_status": "stopped" if bundle.sched.stopped else "completed",
        "controller_state_history": controller_history,
        "acceptance_status": acceptance,
        "acceptance_message": acceptance_message,
        "sim_time_s": float(bundle.sched.t),
        "t_end_s": float(bundle.sched.t_end),
        "events_processed": int(bundle.sched.n_events),
        "alarms_count": len(bundle.ctx.log),
        "droplets_recorded": len(bundle.ctx.state.get("pulses", [])),
        "fired_droplets": sum(
            1 for pulse in bundle.ctx.state.get("pulses", [])
            if pulse.get("fired")
        ),
        "mass_balance_kg": dict(bundle.ctx.state.get("mass", {})),
        "run_metadata": dict(bundle.archiver.run_metadata),
    }
