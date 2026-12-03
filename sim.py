"""Build and run the co-simulation.

:func:`build_sim` wires the 14 devices through the ICD, validates the
contracts, and returns a ready-to-run bundle. :func:`run` executes a scenario
and finalises the HDF5 archive. This is the native-Python execution path of
Route A (contract-first; FMI semantics preserved, no FMU export required).
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .core.archiver import Archiver
from .core.base import Context
from .core.contract import ICD
from .core.random_env import RandomEnv
from .core.scheduler import Scheduler
from .config.defaults import default_params, default_random_processes
from .devices import DEVICE_CLASSES


@dataclass
class SimBundle:
    ctx: Context
    icd: ICD
    sched: Scheduler
    archiver: Archiver
    links: list
    devices: list


def _hash_params(params: Dict[str, Any]) -> str:
    raw = json.dumps(params, sort_keys=True, default=str).encode()
    return hashlib.sha256(raw).hexdigest()


def build_sim(t_end: float, dt_macro: float = 0.05, seed: int = 0,
              params: Optional[Dict[str, Any]] = None,
              out_h5: Optional[str] = None,
              scenario_name: str = "scenario",
              track_slow: Optional[List[str]] = None,
              faults: Optional[list] = None,
              dose_setpoints: Optional[List[tuple]] = None,
              realtime: bool = False, realtime_speed: float = 1.0) -> SimBundle:
    params = params or default_params()
    env = RandomEnv(default_random_processes(), seed=seed, dt=dt_macro)
    from .core.signals import Bus
    bus = Bus()
    ctx = Context(bus=bus, env=env, params=params)

    icd = ICD(bus)
    devices = []
    for cls in DEVICE_CLASSES:
        dev = cls(ctx)
        icd.add_device(dev.le_id, dev.ports())
        devices.append(dev)
    links = icd.validate()

    missing = icd.bus.unconnected_inputs()
    if missing:
        raise RuntimeError(f"unconnected input signals: {missing}")

    sched = Scheduler(ctx, icd, devices, dt_macro=dt_macro, t_end=t_end,
                      realtime=realtime, realtime_speed=realtime_speed)
    ctx.sched = sched
    ctx.faults = sched.faults
    for f in (faults or []):
        sched.faults.inject(f)
    if dose_setpoints:
        ctx.state["dose_setpoints"] = sorted(dose_setpoints)
        ctx.state["_step_t"] = dose_setpoints[0][0]

    archiver = Archiver(out_h5 or os.devnull, run_metadata={
        "scenario": scenario_name, "random_seed": seed,
        "t_end_s": t_end, "dt_macro_s": dt_macro,
        "recipe_hash": _hash_params(params),
        "execution_mode": "realtime" if realtime else "fast",
        "realtime_speed": realtime_speed,
        "icd_doc": "EUV-SRC-SIM-ICD-001",
    })
    ctx.archiver = archiver
    for sig in (track_slow or []):
        archiver.track_signal(sig)

    # per-droplet bookkeeping: mass fired/dumped + pulse records for tests
    ctx.state["mass"] = {"dispensed": 0.0, "fired": 0.0, "dumped": 0.0,
                         "to_collector": 0.0, "to_if": 0.0, "captured": 0.0}
    ctx.state["pulses"] = []
    sched.on_chain_complete = lambda payload: _record_pulse(ctx, payload)

    return SimBundle(ctx, icd, sched, archiver, links, devices)


def _record_pulse(ctx: Context, payload: Dict[str, Any]) -> None:
    drop = payload.get("droplet", {})
    mp = payload.get("mp", {})
    m_d = drop.get("m", 0.0)
    fired = bool(mp.get("fired", False))
    ctx.state["mass"]["fired" if fired else "dumped"] += m_d

    rec = {
        "drop_id": payload.get("drop_id"),
        "t_spawn": payload.get("t_spawn"),
        "d": drop.get("d", 0.0), "m": m_d, "v": drop.get("v", 0.0),
        "fired": fired,
        "t_prepulse": payload.get("t_prepulse"),
        "t_mainpulse": payload.get("t_mainpulse"),
        "pp_energy": payload.get("pp", {}).get("energy_J", 0.0),
        "mp_energy": payload.get("mp", {}).get("energy_J", 0.0),
        "E_in": payload.get("plasma", {}).get("E_in", 0.0),
        "ce": payload.get("plasma", {}).get("ce", 0.0),
        "E_IB": payload.get("plasma", {}).get("E_IB", 0.0),
        "E_IF": payload.get("if", {}).get("E_IF", 0.0),
        "meas_E": payload.get("meas_euv", {}).get("E", 0.0),
        "dose_error": payload.get("dose", {}).get("error"),
        "target_sigma": payload.get("target", {}).get("sigma", 0.0),
        "target_R": payload.get("target", {}).get("R_s", 0.0),
        "hit_offset": payload.get("target", {}).get("hit_offset", 0.0),
        "I_on_target": payload.get("mp_irr", {}).get("irradiance", 0.0),
    }
    ctx.state["pulses"].append(rec)

    # archive per-droplet sections (manual appendix C /pulses/<DROP_ID>)
    if ctx.archiver is not None and payload.get("drop_id") is not None:
        a = ctx.archiver
        did = payload["drop_id"]
        a.pulse_section(did, "droplet_state").update(
            {"d": drop.get("d", 0.0), "m": m_d, "v": drop.get("v", 0.0),
             "t_spawn": payload.get("t_spawn", 0.0)})
        a.pulse_section(did, "pre_pulse").update(
            {"t": payload.get("t_prepulse", -1.0),
             "energy": payload.get("pp", {}).get("energy_J", 0.0)})
        a.pulse_section(did, "target_state").update(payload.get("target", {}))
        a.pulse_section(did, "main_pulse").update(
            {"t": payload.get("t_mainpulse", -1.0),
             "energy": payload.get("mp", {}).get("energy_J", 0.0)})
        a.pulse_section(did, "euv_source").update(
            {k: payload.get("plasma", {}).get(k, 0.0)
             for k in ("ce", "E_in", "E_IB", "E_OOB", "E_KE", "E_REF",
                       "E_TRANS", "E_HEAT", "src_fwhm")})
        a.pulse_section(did, "collector_if").update(payload.get("if", {}))
        a.pulse_section(did, "measurements").update(payload.get("meas_euv", {}))
        a.pulse_section(did, "quality_flags").update(
            {"drop_quality": int(drop.get("quality", 0)),
             "fired": fired})


def run(bundle: SimBundle) -> SimBundle:
    bundle.sched.run()
    # assemble run-level mass balance from the shared state
    m = bundle.ctx.state["mass"]
    m["pumped_or_other"] = max(
        m["fired"] - (m["to_collector"] + m["to_if"] + m["captured"]), 0.0)
    bundle.archiver.finalize(bundle.devices, bundle.ctx)
    return bundle


def run_scenario(scenario, out_h5: Optional[str] = None,
                 check: bool = True, track_slow: Optional[List[str]] = None):
    """Build + run a Scenario; optionally enforce its acceptance predicate."""
    bundle = build_sim(
        t_end=scenario.t_end, dt_macro=scenario.dt_macro, seed=scenario.seed,
        params=scenario.build_params(), out_h5=out_h5,
        scenario_name=scenario.name, track_slow=track_slow,
        faults=scenario.faults, dose_setpoints=scenario.dose_setpoints)
    run(bundle)
    if check and scenario.accept is not None:
        scenario.accept(bundle)
    return bundle
