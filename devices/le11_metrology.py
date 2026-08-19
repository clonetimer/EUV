"""LE-11 EUV 计量与中间焦点监测 (metrology, L1).

y = K_cal x E_IF + b + n, with a slow calibration drift in dose and
temperature, detector saturation and an uncertainty budget (manual LE-11).
Faults MET-F01..F04.
"""
from __future__ import annotations

from ..core.base import DeviceModel
from ..core.scheduler import EvKind
from ..core.units import Quality
from .signals_catalog import IN, OUT


class EUVMetrology(DeviceModel):
    le_id = "LE-11"
    name = "EUV计量与中间焦点监测"

    def declare_ports(self):
        self._ports += [
            OUT("MEAS_E_INBAND"), OUT("MEAS_UC"), OUT("MEAS_IF_QUALITY"),
        ]
        self._p = {p.name: p for p in self._ports}

    def initialize(self):
        p = self.ctx.params[self.le_id]
        self.dose_cum = 0.0
        self.K = p["K_cal0"]

    def slow_step(self, t, dt):
        p = self.ctx.params[self.le_id]
        # calibration drifts with accumulated dose and detector temperature
        dose_drift = p["drift_per_J"] * self.dose_cum
        temp = self.env.value("coolant_drift")
        self.K = p["K_cal0"] * (1.0 + dose_drift + p["drift_per_K"] * temp)
        # MET-F04 expired calibration -> quality flag on measurements
        if self.ctx.faults.is_active(self.le_id, "MET-F04", t):
            self.K *= 1.05

    def on_event(self, kind, payload):
        if kind != EvKind.MAINPULSE:
            return
        p = self.ctx.params[self.le_id]
        drop_id = payload.get("drop_id")
        t = payload.get("if", {}).get("t", payload["t_spawn"])
        E_IF = payload.get("if", {}).get("E_IF", 0.0)

        quality = Quality.OK
        noise = self.env.normal(0, p["noise_rel"]) * max(E_IF, 0.0)
        meas = self.K * E_IF + p["bias_J"] + noise

        # MET-F01 detector saturation clips the reading
        if meas > p["sat_J"] or self.ctx.faults.is_active(self.le_id, "MET-F01", t):
            meas = min(meas, p["sat_J"])
            quality |= Quality.SENSOR_INVALID
        # MET-F02 filter contamination reduces sensitivity
        if self.ctx.faults.is_active(self.le_id, "MET-F02", t):
            meas *= 0.8
            quality |= Quality.DEGRADED
        if self.ctx.faults.is_active(self.le_id, "MET-F04", t):
            quality |= Quality.CALIBRATION_EXPIRED

        # combined relative uncertainty (calibration + noise)
        u_c = (p["u_cal_rel"] ** 2 + p["noise_rel"] ** 2) ** 0.5

        self.dose_cum += meas
        self.emit(self._p["MEAS_E_INBAND"], meas, quality, drop_id, t=t)
        self.emit(self._p["MEAS_UC"], u_c, quality, drop_id, t=t)
        self.emit(self._p["MEAS_IF_QUALITY"], int(quality), quality, drop_id, t=t)

        payload["meas_euv"] = {"E": meas, "u_c": u_c, "quality": quality}
