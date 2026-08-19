"""LE-01 锡储液与液滴发生器 (fluid / thermal, L1).

Produces the droplet train: timing series t_k = t0 + k/f_drop + eps_t, with
diameter / velocity modulated by the correlated supply-pressure ripple
(manual 7.3) and degraded by the declared fault models DG-F01..F04.
"""
from __future__ import annotations

import math

from ..core.base import DeviceModel
from ..core.scheduler import EvKind
from ..core.signals import Direction
from ..core.units import Quality
from . import common as C
from .signals_catalog import IN, OUT


class DropletGenerator(DeviceModel):
    le_id = "LE-01"
    name = "锡储液与液滴发生器"

    def declare_ports(self):
        self._ports += [
            IN("DG_CMD_ENABLE"), IN("DG_P_FEED_SP"), IN("DG_T_RES_SP"),
            IN("DG_F_PZT_SP"), IN("VAC_P_CHAMBER"),
            OUT("DG_DROP_DIAM"), OUT("DG_DROP_POS"), OUT("DG_DROP_VEL"),
            OUT("DG_DROP_TEMP"), OUT("DG_HEALTH"),
        ]
        self._p = {p.name: p for p in self._ports}

    def initialize(self):
        p = self.ctx.params[self.le_id]
        self.T_res = p["T_res0_K"]
        self.p_feed = p["p_feed0_Pa"]
        self.h_noz = 1.0
        self.m_res = p["inventory_kg"]
        self.m_dispensed = 0.0
        self.m_dumped = 0.0
        self.m_fired = 0.0
        self.drop_count = 0
        self.t_last = None

    # -- slow thermal / pressure control ------------------------------------
    def slow_step(self, t, dt):
        p = self.ctx.params[self.le_id]
        T_sp = self.read("DG_T_RES_SP", p["T_res_sp_K"])
        p_sp = self.read("DG_P_FEED_SP", p["p_feed_sp_Pa"])
        # first-order heater & pressure regulator toward setpoints
        tau_T, tau_p = p["tau_heater_s"], p["tau_pressure_s"]
        self.T_res += (T_sp - self.T_res) * (dt / tau_T)
        self.p_feed += (p_sp - self.p_feed) * (dt / tau_p)
        # DG-F03 heating failure: reservoir cools toward ambient
        if self.ctx.faults.is_active(self.le_id, "DG-F03", t):
            self.T_res += (p["T_ambient_K"] - self.T_res) * (dt / p["tau_cool_s"])
        # nozzle health slow degradation + DG-F01 partial clogging
        deg = p.get("wear_rate_per_s", 0.0)
        self.h_noz = max(0.0, self.h_noz - deg * dt)
        f01 = self.ctx.faults.is_active(self.le_id, "DG-F01", t)
        if f01:
            self.h_noz = max(0.0, self.h_noz - f01.params.get("rate", 1e-3) * dt)
        self.emit(self._p["DG_HEALTH"], self.h_noz)

    # -- droplet scheduling -------------------------------------------------
    def schedule_first_droplet(self):
        p = self.ctx.params[self.le_id]
        self.schedule_drop(p["t_first_drop_s"])

    def schedule_drop(self, t):
        self.ctx.sched.schedule(t, EvKind.DROP_SPAWN, {"t_spawn": t})

    def _next_period(self):
        f = self.read("DG_F_PZT_SP", self.ctx.params[self.le_id]["f_drop_sp_Hz"])
        f = max(f, 1.0)
        jitter = self.env.sample_gaussian("timing_jitter")
        return 1.0 / f + jitter

    # -- per-droplet physics ------------------------------------------------
    def on_event(self, kind, payload):
        if kind != EvKind.DROP_SPAWN:
            return
        p = self.ctx.params[self.le_id]
        t = payload["t_spawn"]
        enabled = bool(self.read("DG_CMD_ENABLE", False))
        heated_ok = self.T_res > p["T_min_extrude_K"]

        self.drop_count += 1
        drop_id = self.drop_count

        # correlated pressure ripple -> diameter & velocity (manual 7.3)
        ripple = self.env.value("pressure_ripple")
        f04 = self.ctx.faults.is_active(self.le_id, "DG-F04", t)
        if f04:
            ripple *= f04.params.get("gain", 5.0)
        rel = ripple / max(p["p_feed_sp_Pa"], 1.0)

        d_nom = p["d_droplet_nom_m"]
        v_nom = p["v_droplet_nom_ms"]
        d = d_nom * (1.0 + p["k_diam_ripple"] * rel
                     + self.env.normal(0, p["diam_noise_rel"]))
        v = v_nom * (1.0 + p["k_vel_ripple"] * rel
                     + self.env.normal(0, p["vel_noise_rel"]))

        quality = Quality.OK
        # DG-F01 clogging: shrink droplets, raise dispersion
        if self.ctx.faults.is_active(self.le_id, "DG-F01", t):
            d *= (0.6 + 0.4 * self.h_noz)
            quality |= Quality.DEGRADED
        # DG-F02 satellite/merged droplets: bimodal size
        if self.ctx.faults.is_active(self.le_id, "DG-F02", t):
            d *= self.env.uniform(0.6, 1.5)
            quality |= Quality.DEGRADED
        # DG-F03 heater failure: too cold to extrude -> drop missing
        if not heated_ok or not enabled:
            d = 0.0
            v = 0.0
            quality |= Quality.SENSOR_INVALID

        d = max(d, 0.0)
        m_d = C.RHO_SN * math.pi / 6.0 * d ** 3 if d > 0 else 0.0
        pos = [0.0, 0.0, C.NOZZLE_TO_ZE]          # nozzle location (ZE frame)
        vel = [0.0, 0.0, -v]                       # travels toward ZE origin

        self.emit(self._p["DG_DROP_DIAM"], d, quality, drop_id, t=t)
        self.emit(self._p["DG_DROP_POS"], pos, quality, drop_id, t=t)
        self.emit(self._p["DG_DROP_VEL"], vel, quality, drop_id, t=t)
        self.emit(self._p["DG_DROP_TEMP"], self.T_res, quality, drop_id, t=t)

        payload["drop_id"] = drop_id
        payload["droplet"] = {
            "d": d, "m": m_d, "v": v, "T": self.T_res,
            "pos": pos, "vel": vel, "quality": quality,
        }
        self.m_dispensed += m_d
        self.m_res -= m_d
        self.ctx.state["mass"]["dispensed"] += m_d

        # the droplet clock always runs; a disabled supply yields d=0 droplets
        # that downstream stages dump without firing
        self.schedule_drop(t + self._next_period())
