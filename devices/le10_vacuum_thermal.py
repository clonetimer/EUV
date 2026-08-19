"""LE-10 源室真空、气体与热网络 (vacuum / gas / thermal, L1).

Gas mass balance V dp/dt = Q_in - S_eff p drives the pump-down transient; a
lumped thermal network follows the average heat load; the EUV gas transmission
follows Beer–Lambert absorption on the buffer gas (manual LE-10). Faults
VT-F01..F04.
"""
from __future__ import annotations

import math

from ..core.base import DeviceModel
from ..core.units import Quality
from .common import SourceState
from .signals_catalog import IN, OUT


class VacuumThermal(DeviceModel):
    le_id = "LE-10"
    name = "源室真空气体与热网络"

    def declare_ports(self):
        self._ports += [
            IN("SOURCE_STATE"),
            OUT("PRESSURE_ZONES"), OUT("VAC_P_CHAMBER"), OUT("GAS_COMPOSITION"),
            OUT("EUV_GAS_TRANS"), OUT("THERMAL_NODES"), OUT("STRUCT_DRIFT"),
            OUT("VAC_READY"),
        ]
        self._p = {p.name: p for p in self._ports}

    def initialize(self):
        p = self.ctx.params[self.le_id]
        self.p_chamber = p["p_start_Pa"]
        self.T_coll = p["T_cool_K"]
        self.T_noz = p["T_cool_K"]
        self.T_wall = p["T_cool_K"]
        self.h2_frac = 0.0

    def _pump_speed(self, p_base):
        p = self.ctx.params[self.le_id]
        S = p["S_eff_m3s"]
        # roughing regime is less effective at high pressure
        if self.p_chamber > p["rough_threshold_Pa"]:
            S = p["S_rough_m3s"]
        if self.ctx.faults.is_active(self.le_id, "VT-F01", self.ctx.t):
            S *= 0.3
        return S

    def slow_step(self, t, dt):
        p = self.ctx.params[self.le_id]
        state = self.read("SOURCE_STATE", SourceState.OFF)

        # --- vacuum dynamics ----------------------------------------------
        pumping = state >= SourceState.PUMP
        S = self._pump_speed(self.p_chamber) if pumping else 0.0
        Q_out = p["outgas_Pam3s"]
        if self.ctx.faults.is_active(self.le_id, "VT-F02", t):
            Q_out *= 20.0                       # leak / extra outgassing
        # buffer gas only flows while running
        Q_gas = p["h2_flow_Pam3s"] if state >= SourceState.RUN else 0.0
        self.h2_frac = 1.0 if Q_gas > 0 else max(self.h2_frac - dt / 5.0, 0.0)

        V = p["volume_m3"]
        dp = (Q_out + Q_gas - S * self.p_chamber) / V
        self.p_chamber = max(self.p_chamber + dp * dt, p["p_floor_Pa"])

        # --- thermal network ------------------------------------------------
        heat = p["heat_load_run_W"] if state >= SourceState.RUN else p["heat_load_idle_W"]
        if self.ctx.faults.is_active(self.le_id, "VT-F03", t):
            heat *= 2.0
        R = p["R_th_KW"]; Cth = p["C_th_JK"]
        self.T_coll += ((heat / 3.0) - (self.T_coll - p["T_cool_K"]) / R) * dt / Cth
        self.T_noz += ((heat / 3.0) - (self.T_noz - p["T_cool_K"]) / R) * dt / Cth
        self.T_wall += ((heat / 3.0) - (self.T_wall - p["T_cool_K"]) / R) * dt / Cth

        # --- EUV gas transmission (Beer–Lambert) ---------------------------
        n = self.p_chamber / (1.380649e-23 * max(self.T_wall, 1.0))
        T_gas = math.exp(-n * p["sigma_EUV_m2"] * p["path_len_m"])
        T_gas = max(min(T_gas, 1.0), 0.0)

        # --- structural drift from thermal gradient ------------------------
        drift = p["drift_m_per_K"] * (self.T_coll - p["T_cool_K"])

        vac_ready = self.p_chamber < p["p_ready_Pa"]
        q = Quality.OK
        self.emit(self._p["PRESSURE_ZONES"], self.p_chamber, q, t=t)
        self.emit(self._p["VAC_P_CHAMBER"], self.p_chamber, q, t=t)
        self.emit(self._p["GAS_COMPOSITION"], self.h2_frac, q, t=t)
        self.emit(self._p["EUV_GAS_TRANS"], T_gas, q, t=t)
        self.emit(self._p["THERMAL_NODES"], [self.T_coll, self.T_noz, self.T_wall], q, t=t)
        self.emit(self._p["STRUCT_DRIFT"], drift, q, t=t)
        self.emit(self._p["VAC_READY"], vac_ready, q, t=t)
