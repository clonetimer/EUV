"""LE-08 EUV 收集镜与中间焦点光学 (EUV optics / contamination, L1).

Collects the in-band EUV into the intermediate focus:
P_IF = E_IB x (Omega/4pi) x R_col x T_geom x T_spectral x T_gas.
The multilayer reflectance decays with tin contamination thickness from
LE-09. Faults CO-F01..F04 (manual LE-08, whitepaper 2.2).
"""
from __future__ import annotations

import math

from ..core.base import DeviceModel
from ..core.scheduler import EvKind
from ..core.units import Quality
from .signals_catalog import IN, OUT


class CollectorIF(DeviceModel):
    le_id = "LE-08"
    name = "EUV收集镜与中间焦点光学"

    def declare_ports(self):
        self._ports += [
            IN("COLL_SN_THICK"), IN("EUV_GAS_TRANS"),
            OUT("IF_E_INBAND"), OUT("IF_POS"), OUT("IF_ETENDUE"),
            OUT("COLL_R_REL"), OUT("COLL_LIFE_RUL"),
        ]
        self._p = {p.name: p for p in self._ports}

    def initialize(self):
        p = self.ctx.params[self.le_id]
        self.R_rel = 1.0
        self.rul_s = p["rul0_s"]
        self.etendue = p["etendue_m2sr"]
        self.dep_rate = 0.0

    def _reflectance(self, thick):
        p = self.ctx.params[self.le_id]
        R0 = p["R_weighted_clean"]
        R = R0 * math.exp(-p["mu_Sn_per_m"] * thick)
        # CO-F02 ion erosion additionally damages the cap layer
        if self.ctx.faults.is_active(self.le_id, "CO-F02", self.ctx.t):
            R *= 0.9
        return max(R, 0.0)

    def slow_step(self, t, dt):
        p = self.ctx.params[self.le_id]
        thick = self.read("COLL_SN_THICK", p["thick0_m"])
        R = self._reflectance(thick)
        self.R_rel = R / p["R_weighted_clean"]
        # RUL: remaining life from deposition rate toward a max thickness
        self.dep_rate = max(thick - getattr(self, "_last_thick", thick), 0.0) / max(dt, 1e-9)
        self._last_thick = thick
        remaining = max(p["thick_max_m"] - thick, 0.0)
        self.rul_s = remaining / self.dep_rate if self.dep_rate > 0 else p["rul0_s"]
        self.emit(self._p["COLL_R_REL"], self.R_rel, t=t)
        self.emit(self._p["COLL_LIFE_RUL"], self.rul_s, t=t)
        self.emit(self._p["IF_ETENDUE"], self.etendue, t=t)

    def on_event(self, kind, payload):
        if kind != EvKind.MAINPULSE:
            return
        p = self.ctx.params[self.le_id]
        drop_id = payload.get("drop_id")
        t = payload.get("plasma", {}).get("t", payload["t_spawn"])

        plasma = payload.get("plasma", {})
        E_IB = plasma.get("E_IB", 0.0)
        thick = self.read("COLL_SN_THICK", p["thick0_m"])
        R = self._reflectance(thick)
        T_gas = self.read("EUV_GAS_TRANS", 1.0)

        collect_frac = p["Omega_col_sr"] / (4.0 * math.pi)
        E_IF = E_IB * collect_frac * R * p["T_geom"] * p["T_spectral"] * T_gas

        # IF position with slow thermal drift (CO-F03 enlarges the drift)
        drift = self.env.value("coolant_drift") * p["if_drift_m_per_K"]
        if self.ctx.faults.is_active(self.le_id, "CO-F03", t):
            drift *= 4.0
        if_pos = [0.0, 0.0, drift]

        quality = Quality.OK if E_IB > 0 else Quality.SENSOR_INVALID
        self.emit(self._p["IF_E_INBAND"], E_IF, quality, drop_id, t=t)
        self.emit(self._p["IF_POS"], if_pos, quality, drop_id, t=t)

        payload["if"] = {
            "E_IF": E_IF,
            "E_IB": E_IB,
            "R": R,
            "collect_frac": collect_frac,
            "T_geom": p["T_geom"],
            "T_spectral": p["T_spectral"],
            "T_gas": T_gas,
            "pos": if_pos,
        }
