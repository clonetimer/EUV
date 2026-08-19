"""SCN-002 稳态剂量控制 (manual scenario library).

Warm start at RUN; the IF-energy setpoint is stepped mid-run and the dose loop
must hold / track it. Acceptance: >=1000 pulses, steady 3-sigma stability
<=10%, setpoint tracking after the step, and energy / mass closure.
"""
from __future__ import annotations

import statistics

from ..config.defaults import default_params
from .base import Scenario
from . import accept as A


def _accept(bundle) -> None:
    # reach RUN (warm start) and fire enough pulses
    A.assert_state_sequence(bundle, [4])  # RUN
    pulses = A.fired_pulses(bundle)
    assert len(pulses) >= 1000, f"only {len(pulses)} fired pulses (<1000)"

    # steady-state stability on the pre-step window (the step itself is a
    # deliberate excursion and must not inflate the stability statistic)
    step_t, sp1 = bundle.ctx.state["dose_setpoints"][0]
    mu, sd, three_sigma = A.dose_stability(bundle, min_pulses=1000,
                                           three_sigma_max=0.10,
                                           tmin=1.0, tmax=step_t)
    assert three_sigma <= 0.10, f"3-sigma {three_sigma:.2%} > 10%"

    # setpoint tracking after the step: mean of the final window within 5%
    late = [p["E_IF"] for p in pulses
            if (p.get("t_mainpulse") or 0) > step_t + 4.0 and p["E_IF"] > 0]
    assert late, "no pulses after the setpoint step"
    mean_late = statistics.mean(late)
    assert abs(mean_late - sp1) / sp1 <= 0.05, \
        f"post-step mean {mean_late:.3e} deviates from {sp1:.3e} by >5%"

    # conservation closures
    A.energy_closure(bundle)
    A.mass_closure(bundle)


def _setpoints():
    sp0 = default_params()["LE-12"]["E_if_sp_J"]
    step_t = 12.0
    # modest step: near the CE optimum, IF energy is only adjustable by roughly
    # +/-13% via main-pulse energy alone, so keep the step reachable
    return [(step_t, 1.08 * sp0)]


SCN002 = Scenario(
    name="SCN-002",
    description="稳态剂量控制：设定IF能量阶跃，验证剂量闭环与脉冲统计",
    t_end=25.0,
    dt_macro=0.02,
    warm_start=True,
    dose_setpoints=_setpoints(),
    seed=22,
    accept=_accept,
)
