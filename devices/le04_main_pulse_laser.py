"""LE-04 主脉冲激光器 (laser / thermal / control, L1).

2 um (or CO2) main-pulse amplifier chain. A simplified saturated-gain
(Frantz–Nodvik-like) map turns stored energy into the pulse; a thermal node
derates the gain as optics heat; back-reflection from the plasma is read on a
delayed-feedback basis and can latch a protection state (manual LE-04, 7.2).
"""
from __future__ import annotations

from ..core.base import DeviceModel
from ..core.scheduler import EvKind
from ..core.units import Quality
from .signals_catalog import IN, OUT


class MainPulseLaser(DeviceModel):
    le_id = "LE-04"
    name = "主脉冲激光器"

    def declare_ports(self):
        self._ports += [
            IN("MP_ENERGY_SP"),
            OUT("MP_ENERGY_ACT"), OUT("MP_BACKREFLECT"), OUT("MP_HEALTH"),
        ]
        self._p = {p.name: p for p in self._ports}

    def initialize(self):
        p = self.ctx.params[self.le_id]
        self.E_store = 0.0
        self.t_last = None
        self.T_mirror = p["T_cool_K"]
        self.protected_until = -1.0
        self.health = 1.0
        self.P_loss_avg = 0.0

    def _charge_to(self, t):
        p = self.ctx.params[self.le_id]
        if self.t_last is None:
            self.t_last = t
            return
        dt = max(t - self.t_last, 0.0)
        self.E_store += p["P_pump_W"] * dt
        self.E_store -= self.E_store * dt / p["tau_loss_s"]
        self.E_store = min(self.E_store, p["E_store_max_J"])
        self.t_last = t

    def slow_step(self, t, dt):
        p = self.ctx.params[self.le_id]
        # thermal node: stored heat leaks to coolant
        self.T_mirror += (-(self.T_mirror - p["T_cool_K"]) / p["R_th_KW"]
                          + self.P_loss_avg) * dt / p["C_th_JK"]
        # delayed-feedback back-reflection read (previous pulse)
        fb = self.read("LASER_REFLECT", 0.0) or 0.0
        if fb > p["backref_threshold_J"]:
            self.protected_until = t + p["backref_lockout_s"]
            self.alarm(3, "MP-F03", "back-reflection above threshold; protection latched")
            self.health = max(self.health - 0.2, 0.0)
        self.emit(self._p["MP_BACKREFLECT"], fb, t=t)
        self.emit(self._p["MP_HEALTH"], self.health, t=t)
        self.P_loss_avg = getattr(self, "P_loss_avg", 0.0) * 0.98

    def on_event(self, kind, payload):
        if kind != EvKind.MAINPULSE:
            return
        p = self.ctx.params[self.le_id]
        t = payload.get("t_mainpulse", payload["t_spawn"])
        drop_id = payload.get("drop_id")
        self._charge_to(t)

        E_sp = self.read("MP_ENERGY_SP", p["E_mp_sp_J"])
        quality = Quality.OK
        E_mp = 0.0

        protected = t < self.protected_until
        # MP-F01 amplifier stage offline -> abrupt energy drop
        stage_online = not self.ctx.faults.is_active(self.le_id, "MP-F01", t)

        if not protected and stage_online:
            # thermal derating: hot optics extract less
            derate = 1.0 - p["thermal_derate_K"] * max(self.T_mirror - p["T_cool_K"], 0.0)
            derate = max(derate, p["derate_floor"])
            # MP-F02 thermal saturation drifts energy down over time
            if self.ctx.faults.is_active(self.le_id, "MP-F02", t):
                derate *= 0.8
                quality |= Quality.DEGRADED
            eta = p["eta_chain"] * derate
            E_avail = eta * self.E_store
            E_mp = min(E_sp, E_avail) * (1.0 + self.env.normal(0, p["energy_noise_rel"]))
            E_mp = max(E_mp, 0.0)
            # extract & heat
            used = E_mp / max(eta, 1e-9)
            self.E_store -= used
            self.E_store = max(self.E_store, 0.0)
            waste = max(used - E_mp, 0.0)
            self.T_mirror += waste / p["C_th_JK"]
            self.P_loss_avg = waste / max(payload.get("period_s", 0.01), 1e-6)
        else:
            if protected:
                quality |= Quality.TRIPPED
            if not stage_online:
                quality |= Quality.DEGRADED

        self.emit(self._p["MP_ENERGY_ACT"], E_mp, quality, drop_id, t=t)
        payload["mp"] = {"t": t, "energy_J": E_mp, "fired": E_mp > 0,
                         "quality": quality}
