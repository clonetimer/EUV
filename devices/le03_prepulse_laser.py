"""LE-03 预脉冲激光器 (laser / thermal / control, L1).

Energy-storage laser: charged by a pump between pulses, discharged on trigger.
E_store' = P_pump - E_store/tau_loss; E_pp = eta_ext * E_store + noise.
Outputs the actual prepulse energy and pointing state. Faults PP-F01..F04.
"""
from __future__ import annotations

from ..core.base import DeviceModel
from ..core.scheduler import EvKind
from ..core.units import Quality
from .signals_catalog import IN, OUT


class PrepulseLaser(DeviceModel):
    le_id = "LE-03"
    name = "预脉冲激光器"

    def declare_ports(self):
        self._ports += [
            IN("PP_ENERGY_SP"),
            OUT("PP_ENERGY_ACT"), OUT("PP_FAULT"),
        ]
        self._p = {p.name: p for p in self._ports}

    def initialize(self):
        p = self.ctx.params[self.le_id]
        self.E_store = 0.0
        self.t_last = None
        self.pointing = [0.0, 0.0]      # transverse pointing offset at target [m]

    def _charge_to(self, t):
        p = self.ctx.params[self.le_id]
        if self.t_last is None:
            self.t_last = t
            return
        dt = max(t - self.t_last, 0.0)
        self.E_store += p["P_pump_W"] * dt
        self.E_store -= self.E_store * dt / p["tau_loss_s"]
        E_sp = self.read("PP_ENERGY_SP", p["E_pp_sp_J"])
        cap = min(p["E_store_max_J"], E_sp / max(p["eta_ext"], 1e-9) * 1.1)
        self.E_store = min(self.E_store, cap)
        self.t_last = t

    def slow_step(self, t, dt):
        # slow thermal pointing drift (random walk scaled by coolant drift)
        p = self.ctx.params[self.le_id]
        cool = self.env.value("coolant_drift")
        drift = p["pointing_drift_m_per_K"] * cool
        self.pointing[0] += self.env.normal(0, p["pointing_jitter_m"])
        self.pointing[1] += self.env.normal(0, p["pointing_jitter_m"])
        self.pointing[0] += drift * dt
        self.pointing[1] += drift * dt

    def on_event(self, kind, payload):
        if kind != EvKind.PREPULSE:
            return
        p = self.ctx.params[self.le_id]
        t = payload.get("t_prepulse", payload["t_spawn"])
        drop_id = payload.get("drop_id")
        self._charge_to(t)

        E_sp = self.read("PP_ENERGY_SP", p["E_pp_sp_J"])
        quality = Quality.OK
        fault_word = 0

        fired = True
        if self.ctx.faults.is_active(self.le_id, "PP-F01", t):
            fired = False                       # trigger but no light
            fault_word |= 1
        E_pp = 0.0
        if fired:
            eta = p["eta_ext"]
            if self.ctx.faults.is_active(self.le_id, "PP-F02", t):
                eta *= 0.5                      # degraded extraction
                fault_word |= 2
                quality |= Quality.DEGRADED
            E_pp = eta * self.E_store * (1.0 + self.env.normal(0, p["energy_noise_rel"]))
            E_pp = max(min(E_pp, E_sp * 1.5), 0.0)
            # extract the stored energy that became light
            self.E_store -= E_pp / max(p["eta_ext"], 1e-9)
            self.E_store = max(self.E_store, 0.0)
        if self.ctx.faults.is_active(self.le_id, "PP-F03", t):
            fault_word |= 4                     # pointing drift flag

        self.emit(self._p["PP_ENERGY_ACT"], E_pp, quality, drop_id, t=t)
        self.emit(self._p["PP_FAULT"], fault_word, quality, drop_id, t=t)

        payload["pp"] = {"t": t, "energy_J": E_pp, "fired": fired and E_pp > 0,
                         "pointing": list(self.pointing)}
