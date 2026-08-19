"""Device model base class and per-device execution context.

Every logical device (LE-xx) subclasses :class:`DeviceModel`, declares its
ICD ports, and implements up to three hooks:

* ``initialize``   — set initial states at simulation start.
* ``slow_step``    — integrate slow / continuous dynamics at the macro rate.
* ``on_event``     — react to a droplet-chain event (per-droplet physics).

Devices never touch each other directly; they read inputs from the shared bus
and write outputs back to it. This keeps the external contract stable even if
the internal model is later swapped for an L2/L3 solver (manual 1.2, 替换原则).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from .random_env import RandomEnv
from .signals import Bus, Port
from .units import Quality, Sample, s_to_ns


@dataclass
class Context:
    """Shared execution context handed to every device."""
    bus: Bus
    env: RandomEnv
    params: Dict[str, Any]
    t: float = 0.0                     # current simulation time [s]
    log: List[Dict[str, Any]] = field(default_factory=list)  # alarm/event log
    state: Dict[str, Any] = field(default_factory=dict)      # run-level scratch
    archiver: Any = None               # HDF5 archiver (set by the runner)
    faults: Any = None                 # FaultBus (set by the runner)
    sched: Any = None                  # Scheduler (set by the runner)


class DeviceModel:
    le_id: str = "LE-00"
    name: str = "unnamed"
    default_fidelity: str = "L1"

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self._ports: List[Port] = []
        self.declare_ports()

    # -- to be overridden ---------------------------------------------------
    def ports(self) -> Sequence[Port]:
        return self._ports

    def declare_ports(self) -> None:  # pragma: no cover - overridden
        pass

    def initialize(self) -> None:     # pragma: no cover - overridden
        pass

    def slow_step(self, t: float, dt: float) -> None:  # pragma: no cover
        pass

    def on_event(self, kind: str, payload: Dict[str, Any]) -> None:  # pragma: no cover
        pass

    # -- helpers ------------------------------------------------------------
    @property
    def bus(self) -> Bus:
        return self.ctx.bus

    @property
    def env(self) -> RandomEnv:
        return self.ctx.env

    def p(self, *path: str, default=None):
        """Read a nested parameter from the device's config block."""
        node: Any = self.ctx.params.get(self.le_id, {})
        for key in path:
            if not isinstance(node, dict) or key not in node:
                return default
            node = node[key]
        return node

    def emit(self, port: Port, value, quality: Quality = Quality.OK,
             drop_id: Optional[int] = None, std: Optional[float] = None,
             t: Optional[float] = None) -> None:
        """Write an output sample to the bus with full metadata."""
        t_eff = self.ctx.t if t is None else t
        val, extrapolated = port.validity.check(value) if isinstance(value, (int, float)) else (value, False)
        q = quality
        if extrapolated:
            q |= Quality.MODEL_EXTRAPOLATION
        sample = Sample(value=val, unit=port.unit, frame=port.frame,
                        time_ns=s_to_ns(t_eff), quality=q, drop_id=drop_id,
                        uncertainty_std=std)
        self.bus.write(port.name, sample, le_id=self.le_id)

    def read(self, name: str, default=None):
        s = self.bus.read(name)
        return s.value if s is not None else default

    def read_sample(self, name: str) -> Optional[Sample]:
        return self.bus.read(name)

    def alarm(self, severity: int, code: str, message: str, drop_id=None) -> None:
        self.ctx.log.append({
            "time_s": self.ctx.t, "le_id": self.le_id, "severity": int(severity),
            "code": code, "message": message, "drop_id": drop_id,
        })
