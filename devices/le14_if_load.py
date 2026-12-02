"""LE-14 中间焦点负载与曝光机接口 (system interface, L1).

Maps the source output onto the exposure-side contract and accumulates the
delivered dose and the contamination budget; it closes the source/load
handshake (SOURCE_READY) used by the controller to enter RUN (manual LE-14).
"""
from __future__ import annotations

from ..core.base import DeviceModel
from ..core.scheduler import EvKind
from ..core.units import Quality
from .common import SourceState
from .signals_catalog import IN, OUT


class IFLoad(DeviceModel):
    le_id = "LE-14"
    name = "中间焦点负载与曝光机接口"

    def declare_ports(self):
        self._ports += [
            IN("SOURCE_STATE"), IN("IF_E_INBAND"), IN("FLUX_TO_IF"),
            OUT("SOURCE_READY"), OUT("DOSE_DELIVERED"),
        ]
        self._p = {p.name: p for p in self._ports}

    def initialize(self):
        p = self.ctx.params[self.le_id]
        self.dose = 0.0
        self.contam = 0.0

    def slow_step(self, t, dt):
        p = self.ctx.params[self.le_id]
        state = self.read("SOURCE_STATE", SourceState.OFF)
        # downstream ABORT (SCN-010): when active the load withdraws its ready
        # handshake, forcing the controller to trip and stop firing.
        abort = self.ctx.faults.is_active("LE-14", "ABORT", t) is not None
        self.ctx.state["aborted"] = bool(abort)
        load_ready = bool(self.ctx.state.get("load_ready", p["load_ready_default"])) and not abort
        source_ready = load_ready and state >= SourceState.READY
        self.emit(self._p["SOURCE_READY"], source_ready, t=t)
        self.emit(self._p["DOSE_DELIVERED"], self.dose, t=t)

    def on_event(self, kind, payload):
        if kind != EvKind.MAINPULSE:
            return
        drop_id = payload.get("drop_id")
        E_IF = payload.get("if", {}).get("E_IF", 0.0)
        m_if = payload.get("debris", {}).get("m_if", 0.0)
        self.dose += E_IF
        self.contam += m_if
        # IF-F02 contamination budget exceeded -> flag (scenario may trip)
        p = self.ctx.params[self.le_id]
        if self.contam > p["contam_budget_kg"]:
            self.alarm(3, "IF-F02", "downstream contamination budget exceeded",
                       drop_id=drop_id)
    def balance_report(self):
        """Expose cumulative IF dose and contamination as run-level ledgers."""
        return ({"if_dose_delivered_J": self.dose},
                {"if_contamination_received_kg": self.contam})
