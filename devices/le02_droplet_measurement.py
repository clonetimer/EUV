"""LE-02 液滴照明、成像与轨迹估计 (measurement / estimation, L1).

Converts the true droplet state into a noisy camera measurement, then estimates
centroid / velocity / diameter and predicts the arrival time at the interaction
point ZE with a standard deviation (manual LE-02). Fault models DM-F01..F04.
"""
from __future__ import annotations

import math

from ..core.base import DeviceModel
from ..core.scheduler import EvKind
from ..core.units import Quality
from . import common as C
from .signals_catalog import IN, OUT


class DropletMeasurement(DeviceModel):
    le_id = "LE-02"
    name = "液滴照明成像与轨迹估计"

    def declare_ports(self):
        self._ports += [
            OUT("MEAS_DROP_POS"), OUT("MEAS_DROP_VEL"), OUT("MEAS_DROP_DIAM"),
            OUT("PRED_T_ZE"), OUT("PRED_SIGMA_T"), OUT("MEAS_DROP_QUALITY"),
        ]
        self._p = {p.name: p for p in self._ports}

    def initialize(self):
        p = self.ctx.params[self.le_id]
        self.bias = [0.0, 0.0, 0.0]

    def slow_step(self, t, dt):
        # DM-F03 calibration drift accumulates a slow position bias
        f = self.ctx.faults.is_active(self.le_id, "DM-F03", t)
        if f:
            rate = f.params.get("bias_rate_ms", 0.0) * 1e-3
            self.bias[2] += rate * dt

    def on_event(self, kind, payload):
        if kind != EvKind.MEASURE:
            return
        p = self.ctx.params[self.le_id]
        t_spawn = payload["t_spawn"]
        drop = payload.get("droplet", {})
        d = drop.get("d", 0.0)
        v = drop.get("v", 0.0)
        drop_id = payload.get("drop_id")

        quality = Quality.OK
        # DM-F01 camera frame drop -> no measurement this droplet
        if self.ctx.faults.is_active(self.le_id, "DM-F01", t_spawn):
            if self.env.uniform(0, 1) < p["frame_drop_prob"]:
                quality |= Quality.SENSOR_INVALID

        if d <= 0 or v <= 0:
            quality |= Quality.SENSOR_INVALID

        # measurement plane part-way along the flight path
        z_meas = C.NOZZLE_TO_ZE * C.MEAS_FRAC
        t_meas = t_spawn + (C.NOZZLE_TO_ZE - z_meas) / v if v > 0 else t_spawn

        # noisy measurement of position / velocity / diameter
        sigma_pos = p["sigma_pos_m"]
        sigma_vel = p["sigma_vel_rel"] * v
        if self.ctx.faults.is_active(self.le_id, "DM-F02", t_spawn):
            sigma_pos *= 3.0
            sigma_vel *= 3.0
            quality |= Quality.DEGRADED

        pos_meas = [self.bias[0] + self.env.normal(0, sigma_pos),
                    self.bias[1] + self.env.normal(0, sigma_pos),
                    z_meas + self.bias[2] + self.env.normal(0, sigma_pos)]
        v_meas = max(v + self.env.normal(0, sigma_vel), 1e-3)
        d_meas = max(d * (1.0 + self.env.normal(0, p["sigma_diam_rel"])), 0.0)

        # constant-velocity arrival prediction at ZE (z = 0)
        t_ZE = t_meas + pos_meas[2] / v_meas
        sigma_t = math.sqrt((sigma_pos / v_meas) ** 2
                            + (pos_meas[2] * sigma_vel / v_meas ** 2) ** 2)
        # DM-F04 satellite misassociation corrupts the trajectory link
        if self.ctx.faults.is_active(self.le_id, "DM-F04", t_spawn):
            sigma_t *= 4.0
            quality |= Quality.MODEL_EXTRAPOLATION

        self.emit(self._p["MEAS_DROP_POS"], pos_meas, quality, drop_id, t=t_meas)
        self.emit(self._p["MEAS_DROP_VEL"], [0, 0, -v_meas], quality, drop_id, t=t_meas)
        self.emit(self._p["MEAS_DROP_DIAM"], d_meas, quality, drop_id, t=t_meas)
        self.emit(self._p["PRED_T_ZE"], int(round(t_ZE * 1e9)), quality, drop_id, t=t_meas)
        self.emit(self._p["PRED_SIGMA_T"], sigma_t, quality, drop_id, t=t_meas)
        self.emit(self._p["MEAS_DROP_QUALITY"], 1.0 if quality.usable else 0.0,
                  quality, drop_id, t=t_meas)

        payload["meas"] = {
            "t_meas": t_meas, "t_ZE": t_ZE, "sigma_t": sigma_t,
            "pos": pos_meas, "v": v_meas, "d": d_meas, "quality": quality,
            "usable": quality.usable,
        }
