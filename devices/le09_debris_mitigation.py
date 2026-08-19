"""LE-09 碎屑抑制、捕集与原位清洗 (particle / gas / surface, L1).

Routes the plasma debris: a magnetic field deflects ions, vanes / H2 gas
intercept neutrals and droplets, and the remainder deposits on the collector
or escapes toward the IF. Deposition thickness feeds LE-08 reflectance
(manual LE-09). Faults DMG-F01..F04.
"""
from __future__ import annotations

from ..core.base import DeviceModel
from ..core.scheduler import EvKind
from ..core.units import Quality
from . import common as C
from .signals_catalog import IN, OUT


class DebrisMitigation(DeviceModel):
    le_id = "LE-09"
    name = "碎屑抑制捕集与原位清洗"

    def declare_ports(self):
        self._ports += [
            OUT("FLUX_TO_COLLECTOR"), OUT("FLUX_TO_IF"),
            OUT("TIN_CAPTURED"), OUT("CLEAN_EFF"), OUT("COLL_SN_THICK"),
        ]
        self._p = {p.name: p for p in self._ports}

    def initialize(self):
        p = self.ctx.params[self.le_id]
        self.thick = p["thick0_m"]
        self.m_captured = 0.0
        self.m_to_collector = 0.0
        self.m_to_if = 0.0
        self.clean_eff = p["clean_eff_nom"]

    def slow_step(self, t, dt):
        p = self.ctx.params[self.le_id]
        # in-situ cleaning etches the deposit when H2 is available
        h2_ok = not self.ctx.faults.is_active(self.le_id, "DMG-F03", t)
        etch = p["etch_rate_ms"] if h2_ok else 0.1 * p["etch_rate_ms"]
        self.thick = max(self.thick - etch * dt, 0.0)
        self.clean_eff = p["clean_eff_nom"] if h2_ok else 0.2 * p["clean_eff_nom"]
        self.emit(self._p["COLL_SN_THICK"], self.thick, t=t)
        self.emit(self._p["CLEAN_EFF"], self.clean_eff, t=t)
        self.emit(self._p["TIN_CAPTURED"], self.m_captured, t=t)

    def on_event(self, kind, payload):
        if kind != EvKind.MAINPULSE:
            return
        p = self.ctx.params[self.le_id]
        drop_id = payload.get("drop_id")
        t = payload.get("plasma", {}).get("t", payload["t_spawn"])
        plasma = payload.get("plasma", {})

        m_ion = plasma.get("m_ion", 0.0)
        m_neut = plasma.get("m_neut", 0.0)

        # DMG-F01 magnetic field failure -> ions are no longer deflected
        eta_B = p["eta_B_nom"]
        if self.ctx.faults.is_active(self.le_id, "DMG-F01", t):
            eta_B = 0.0

        # ions: fraction deflected away from collector, rest may deposit
        m_ion_col = (1.0 - eta_B) * p["geom_ion"] * m_ion
        # neutrals / droplets: vanes intercept a fraction
        eta_vane = p["eta_vane_nom"]
        if self.ctx.faults.is_active(self.le_id, "DMG-F02", t):
            eta_vane *= 0.5            # clogged vanes capture less cleanly
        m_neut_col = (1.0 - eta_vane) * p["geom_neut"] * m_neut
        m_captured_evt = eta_vane * m_neut + eta_B * m_ion

        # tiny fraction always reaches the IF
        m_to_if = p["frac_to_if"] * (m_ion + m_neut)

        m_col = m_ion_col + m_neut_col
        self.m_to_collector += m_col
        self.m_to_if += m_to_if
        self.m_captured += m_captured_evt
        mass = self.ctx.state["mass"]
        mass["to_collector"] += m_col
        mass["to_if"] += m_to_if
        mass["captured"] += m_captured_evt

        # convert collected mass to a thickness on the collector
        self.thick += m_col / (C.RHO_SN * p["collector_area_m2"])

        self.emit(self._p["FLUX_TO_COLLECTOR"], m_col, drop_id=drop_id, t=t)
        self.emit(self._p["FLUX_TO_IF"], m_to_if, drop_id=drop_id, t=t)

        payload["debris"] = {"m_col": m_col, "m_if": m_to_if,
                             "m_captured": m_captured_evt}
