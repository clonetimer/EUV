"""LE-05 激光光束传输与聚焦 (laser / thermal, L1).

Propagates the prepulse and main pulse from the laser exit to the interaction
point: a transmission product, thermal focus drift and a Gaussian spot. Target
irradiance = pulse energy x transmission / (pulse duration x spot area).
Faults BT-F01..F04.
"""
from __future__ import annotations

import math

from ..core.base import DeviceModel
from ..core.scheduler import EvKind
from ..core.units import Quality
from .signals_catalog import IN, OUT


class BeamDelivery(DeviceModel):
    le_id = "LE-05"
    name = "激光光束传输与聚焦"

    def declare_ports(self):
        self._ports += [
            OUT("PP_TARGET_IRR"), OUT("PP_SPOT_POS"),
            OUT("TARGET_IRRADIANCE"), OUT("FOCUS_POS"),
            OUT("PATH_TRANSMISSION"), OUT("WAVEFRONT_RMS"),
        ]
        self._p = {p.name: p for p in self._ports}

    def initialize(self):
        p = self.ctx.params[self.le_id]
        self.contam = 0.0
        self.focus_drift = [0.0, 0.0, 0.0]

    def _transmission(self, t):
        p = self.ctx.params[self.le_id]
        T = p["T_nominal"] * (1.0 - p["contam_loss_per_unit"] * self.contam)
        if self.ctx.faults.is_active(self.le_id, "BT-F01", t):
            T *= 0.8
        if self.ctx.faults.is_active(self.le_id, "BT-F04", t):
            T *= 0.85
        return max(min(T, 1.0), 0.0)

    def slow_step(self, t, dt):
        p = self.ctx.params[self.le_id]
        # slow contamination build-up handled by LE-09 flux; here just relax
        cool = self.env.value("coolant_drift")
        self.focus_drift[2] = p["focus_drift_m_per_K"] * cool
        self.emit(self._p["WAVEFRONT_RMS"], p["wavefront_rms_nom_m"], t=t)

    def on_event(self, kind, payload):
        p = self.ctx.params[self.le_id]
        t = payload.get("t_spawn")
        drop_id = payload.get("drop_id")
        T = self._transmission(self.ctx.t)

        if kind == EvKind.PREPULSE:
            pp = payload.get("pp", {})
            E = pp.get("energy_J", 0.0) * T
            w = p["spot_radius_pp_m"]
            tau = p["tau_pp_s"]
            irr = E / (tau * math.pi * w ** 2) if E > 0 else 0.0
            pos = list(pp.get("pointing", [0.0, 0.0])) + [0.0]
            self.emit(self._p["PP_TARGET_IRR"], irr, drop_id=drop_id, t=t)
            self.emit(self._p["PP_SPOT_POS"], pos, drop_id=drop_id, t=t)
            payload["pp_irr"] = {"irradiance": irr, "energy_on_target": E,
                                 "spot_radius": w, "pos": pos}

        elif kind == EvKind.MAINPULSE:
            mp = payload.get("mp", {})
            E = mp.get("energy_J", 0.0) * T
            w = p["spot_radius_mp_m"]
            if self.ctx.faults.is_active(self.le_id, "BT-F03", self.ctx.t):
                w *= 1.4                       # thermal lens enlarges the spot
            tau = p["tau_mp_s"]
            irr = E / (tau * math.pi * w ** 2) if E > 0 else 0.0
            focus = list(self.focus_drift)
            if self.ctx.faults.is_active(self.le_id, "BT-F02", self.ctx.t):
                focus[0] += p["mount_drift_m"]
            self.emit(self._p["TARGET_IRRADIANCE"], irr, drop_id=drop_id, t=t)
            self.emit(self._p["FOCUS_POS"], focus, drop_id=drop_id, t=t)
            self.emit(self._p["PATH_TRANSMISSION"], T, drop_id=drop_id, t=t)
            payload["mp_irr"] = {"irradiance": irr, "energy_on_target": E,
                                 "spot_radius": w, "tau": tau, "focus": focus}
