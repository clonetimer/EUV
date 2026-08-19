"""Acceptance helpers shared by scenarios and tests."""
from __future__ import annotations

import statistics
from typing import List

from ..devices.common import SourceState


def state_path(bundle) -> List[tuple]:
    return list(bundle.sched.by_id["LE-12"].history)


def states_visited(bundle) -> List[int]:
    return [s for _, s in state_path(bundle)]


def first_time_of(bundle, state: int) -> float:
    for t, s in state_path(bundle):
        if s == state:
            return t
    return float("inf")


def fired_pulses(bundle) -> List[dict]:
    return [p for p in bundle.ctx.state["pulses"] if p["fired"]]


def assert_state_sequence(bundle, required: List[int]) -> None:
    """The ordered state path must visit *required* in order (not necessarily
    consecutively)."""
    visited = states_visited(bundle)
    it = iter(visited)
    for want in required:
        for got in it:
            if got == want:
                break
        else:
            raise AssertionError(
                f"state {SourceState.NAMES[want]} never reached; path="
                f"{[SourceState.NAMES[s] for s in visited]}")


def assert_no_fire_before_run(bundle) -> None:
    t_run = first_time_of(bundle, SourceState.RUN)
    for p in fired_pulses(bundle):
        t_fire = p.get("t_mainpulse")
        if t_fire is not None and t_fire < t_run - 1e-9:
            raise AssertionError(
                f"drop {p['drop_id']} fired at {t_fire:.6f} before RUN at {t_run:.6f}")


def dose_stability(bundle, min_pulses: int = 1000, three_sigma_max: float = 0.10,
                   tmin: float = 0.0, tmax: float = float("inf")):
    pulses = [p for p in fired_pulses(bundle)
              if tmin <= (p.get("t_mainpulse") or 0.0) < tmax]
    assert len(pulses) >= min_pulses, \
        f"only {len(pulses)} fired pulses (<{min_pulses}) in window"
    eif = [p["E_IF"] for p in pulses if p["E_IF"] > 0]
    mu = statistics.mean(eif)
    sd = statistics.pstdev(eif)
    three_sigma = 3.0 * sd / mu
    return mu, sd, three_sigma


def energy_closure(bundle, tol: float = 1e-9):
    le07 = bundle.sched.by_id["LE-07"]
    c = le07.cum
    parts = c["IB"] + c["OOB"] + c["KE"] + c["REF"] + c["TRANS"] + c["HEAT"]
    resid = abs(c["in"] - parts)
    rel = resid / c["in"] if c["in"] > 0 else 0.0
    assert rel <= tol, f"energy closure residual {rel:.3e} > {tol:.3e}"
    return c["in"], parts, rel


def mass_closure(bundle, max_inflight_droplets: int = 3):
    m = bundle.ctx.state["mass"]
    dispensed = m["dispensed"]
    accounted = m["fired"] + m["dumped"]
    diff = dispensed - accounted
    fired = [p for p in fired_pulses(bundle) if p["m"] > 0]
    m_d_typ = fired[-1]["m"] if fired else (dispensed / 1000.0 if dispensed else 1e-30)

    if diff < 0:
        # floating-point accumulation-order noise; must be negligible
        assert -diff <= 1e-9 * max(dispensed, 1e-30), \
            f"accounted exceeds dispensed by {-diff:.3e} (> FP noise)"
    else:
        # droplets dispensed near the run end may still be in flight
        assert diff <= max_inflight_droplets * m_d_typ, \
            f"in-flight tin residual {diff:.3e} exceeds {max_inflight_droplets} droplets"

    routed = m["to_collector"] + m["to_if"] + m["captured"]
    assert routed <= m["fired"] + 1e-30, \
        f"routed debris {routed:.3e} exceeds fired tin {m['fired']:.3e}"
    return m
