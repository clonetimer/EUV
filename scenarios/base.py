"""Scenario definition base.

A scenario bundles: a description, the run horizon and macro step, parameter
overrides, an optional warm start, a dose setpoint schedule, fault injections,
and an acceptance predicate that asserts the expected behaviour (manual 10).
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from ..config.defaults import default_params
from ..core.scheduler import FaultSpec


@dataclass
class Scenario:
    name: str
    description: str
    t_end: float
    dt_macro: float = 0.02
    warm_start: bool = False
    param_overrides: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    dose_setpoints: List[tuple] = field(default_factory=list)
    faults: List[FaultSpec] = field(default_factory=list)
    seed: int = 0
    accept: Optional[Callable[[Any], None]] = None   # raises AssertionError

    def build_params(self) -> Dict[str, Any]:
        params = copy.deepcopy(default_params())
        if self.warm_start:
            params = apply_warm_start(params)
        for le_id, block in self.param_overrides.items():
            params.setdefault(le_id, {}).update(block)
        return params


def apply_warm_start(params: Dict[str, Any]) -> Dict[str, Any]:
    """Initial conditions for a source already at steady RUN (manual 10:
    every scenario file states its initial state)."""
    params["LE-10"]["p_start_Pa"] = 1e-4          # already at base pressure
    params["LE-01"]["T_res0_K"] = params["LE-01"]["T_res_sp_K"]  # hot reservoir
    for k in ("t_power_on_s", "dwell_safe_s", "dwell_pump_min_s", "dwell_ready_s"):
        params["LE-12"][k] = 0.0
    return params
