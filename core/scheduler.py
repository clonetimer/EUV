"""Co-simulation master scheduler.

Implements manual 3.1 (主控调度规则) in a native Python loop:

1. initialise & validate all device contracts;
2. advance slow / continuous models on a fixed macro step;
3. drain the droplet event queue inside each macro window in time order;
4. archive every input/state/output/event with quality flags.

The event chain per droplet is DROP_EVENT -> measurement -> trigger ->
prepulse -> target -> main pulse -> plasma -> collector -> metrology ->
dose update, exactly the dependency chain of manual figure 3.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from .base import Context, DeviceModel
from .contract import ICD


# ---------------------------------------------------------------------------
# Event types travelling on the droplet chain.
# ---------------------------------------------------------------------------
class EvKind:
    DROP_SPAWN = "drop.spawn"
    MEASURE = "drop.measure"
    PREPULSE = "laser.prepulse"
    MAINPULSE = "laser.mainpulse"


@dataclass(order=True)
class Event:
    t: float
    seq: int
    kind: str = field(compare=False)
    payload: Dict[str, Any] = field(compare=False, default_factory=dict)


# ---------------------------------------------------------------------------
# Fault injection handle: a fault code made active on a device over a window.
# Manual 10: injection only touches variables declared in the fault model.
# ---------------------------------------------------------------------------
@dataclass
class FaultSpec:
    le_id: str
    code: str
    t_start: float
    t_end: float = float("inf")
    params: Dict[str, Any] = field(default_factory=dict)


class FaultBus:
    def __init__(self) -> None:
        self._active: List[FaultSpec] = []

    def inject(self, spec: FaultSpec) -> None:
        self._active.append(spec)

    def is_active(self, le_id: str, code: str, t: float) -> Optional[FaultSpec]:
        for f in self._active:
            if f.le_id == le_id and f.code == code and f.t_start <= t < f.t_end:
                return f
        return None

    def active_for(self, le_id: str, t: float) -> List[FaultSpec]:
        return [f for f in self._active
                if f.le_id == le_id and f.t_start <= t < f.t_end]


# ---------------------------------------------------------------------------
class Scheduler:
    def __init__(self, ctx: Context, icd: ICD, devices: Sequence[DeviceModel],
                 dt_macro: float = 0.05, t_end: float = 1.0):
        if not math.isfinite(dt_macro) or dt_macro <= 0.0:
            raise ValueError("dt_macro must be finite and positive")
        if not math.isfinite(t_end) or t_end < 0.0:
            raise ValueError("t_end must be finite and nonnegative")
        self.ctx = ctx
        self.icd = icd
        self.devices = list(devices)
        self.by_id: Dict[str, DeviceModel] = {d.le_id: d for d in devices}
        self.dt_macro = dt_macro
        self.t_end = t_end
        self.t = 0.0
        self._heap: List[Event] = []
        self._seq = 0
        self.faults = FaultBus()
        self.n_events = 0
        # optional callback invoked for every processed droplet chain (tests)
        self.on_chain_complete = None

    # -- event queue --------------------------------------------------------
    def schedule(self, t: float, kind: str, payload: Optional[Dict] = None) -> None:
        self._seq += 1
        heapq.heappush(self._heap, Event(t, self._seq, kind, payload or {}))

    # -- lifecycle ----------------------------------------------------------
    def initialize(self) -> None:
        for d in self.devices:
            d.initialize()

    def run(self) -> None:
        self.initialize()
        # seed the droplet train (LE-01 schedules the first droplet)
        le01 = self.by_id.get("LE-01")
        if le01 is not None and hasattr(le01, "schedule_first_droplet"):
            le01.schedule_first_droplet()

        if self.t >= self.t_end:
            return
        interval_count = self.t_end / self.dt_macro
        if not math.isfinite(interval_count):
            raise ValueError("macro step count exceeds floating-point range")
        nearest = round(interval_count)
        # A duration already on the macro grid needs one terminal frame.
        if nearest > 0 and abs(interval_count - nearest) <= math.ulp(interval_count):
            interval_count = nearest
        steps = max(1, math.ceil(interval_count))
        for index in range(round(self.t / self.dt_macro) + 1, steps + 1):
            t_next = self.t_end if index == steps else index * self.dt_macro
            dt = t_next - self.t
            # 0) advance correlated random processes (manual 7.3) before the
            #    slow dynamics read them this macro step
            self.ctx.env.step(dt)
            # 1) slow / continuous dynamics at the macro rate
            for d in self.devices:
                d.slow_step(self.t, dt)
            # 2) drain every event inside the macro window in time order
            while self._heap and self._heap[0].t <= t_next:
                ev = heapq.heappop(self._heap)
                self.ctx.t = ev.t
                self._dispatch(ev)
            self.t = t_next
            self.ctx.t = self.t
            if self.ctx.archiver is not None:
                self.ctx.archiver.record_slow(self.t, self.ctx.bus)

        self.ctx.t = self.t_end

    # -- dispatch -----------------------------------------------------------
    def _dispatch(self, ev: Event) -> None:
        self.n_events += 1
        if self.ctx.archiver is not None:
            self.ctx.archiver.record_event(ev.t, ev.seq, ev.kind,
                                           ev.payload.get("drop_id"))
        # droplet-chain events are handled by the owning device, which may in
        # turn schedule downstream events. Order is guaranteed by event time.
        if ev.kind == EvKind.DROP_SPAWN:
            self.by_id["LE-01"].on_event(ev.kind, ev.payload)
            self.by_id["LE-02"].on_event(EvKind.MEASURE, ev.payload)
            self._plan_and_fire(ev.payload)
        elif ev.kind == EvKind.PREPULSE:
            for le in ("LE-03", "LE-05", "LE-06"):
                self.by_id[le].on_event(ev.kind, ev.payload)
        elif ev.kind == EvKind.MAINPULSE:
            self._fire_main(ev.payload)
        if self.on_chain_complete is not None and ev.kind == EvKind.MAINPULSE:
            self.on_chain_complete(ev.payload)

    def _plan_and_fire(self, payload: Dict[str, Any]) -> None:
        """LE-12 turns a droplet measurement into prepulse/mainpulse triggers."""
        le12 = self.by_id["LE-12"]
        plan = le12.plan_triggers(payload)
        payload.update(plan)
        if plan.get("allow_fire"):
            self.schedule(plan["t_prepulse"], EvKind.PREPULSE, payload)
            self.schedule(plan["t_mainpulse"], EvKind.MAINPULSE, payload)
        else:
            # droplet is dumped without firing — still record it for mass balance
            self.by_id["LE-06"].on_event("drop.dump", payload)
            if self.on_chain_complete is not None:
                self.on_chain_complete(payload)

    def _fire_main(self, payload: Dict[str, Any]) -> None:
        """Run the main-pulse half of the chain across devices."""
        order = ["LE-04", "LE-05", "LE-06", "LE-07", "LE-09", "LE-08",
                 "LE-11", "LE-12", "LE-14"]
        for le in order:
            dev = self.by_id.get(le)
            if dev is not None:
                dev.on_event(EvKind.MAINPULSE, payload)
