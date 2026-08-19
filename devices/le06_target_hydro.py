"""LE-06 预成形锡靶流体动力学 (fluid, L1 reduced-order).

The prepulse turns the spherical droplet into an expanding disk. Impulse model
m_d dv = C_m E_abs sets the expansion speed; radial growth R_s(t)=R_0+u_s t;
volume conservation gives the centre thickness and areal density; a Weber
criterion gives the fragmented mass fraction (manual LE-06). Faults TF-F01..F04.
"""
from __future__ import annotations

import math

from ..core.base import DeviceModel
from ..core.scheduler import EvKind
from ..core.units import Quality
from . import common as C
from .signals_catalog import IN, OUT


class PreformedTarget(DeviceModel):
    le_id = "LE-06"
    name = "预成形锡靶流体动力学"

    def declare_ports(self):
        self._ports += [
            OUT("TARGET_RADIUS"), OUT("TARGET_THICKNESS"),
            OUT("TARGET_AREAL_DENS"), OUT("TARGET_FRAGMENT"),
            OUT("TARGET_HIT_OFFSET"),
        ]
        self._p = {p.name: p for p in self._ports}

    def initialize(self):
        pass

    def on_event(self, kind, payload):
        p = self.ctx.params[self.le_id]
        drop_id = payload.get("drop_id")

        if kind == EvKind.PREPULSE:
            self._start_expansion(payload, p)
        elif kind == EvKind.MAINPULSE:
            self._evaluate(payload, p, drop_id)
        elif kind == "drop.dump":
            # droplet dumped without a prepulse: record it as spherical/unused
            payload["target"] = {"formed": False}

    # -- prepulse: set expansion kinematics ---------------------------------
    def _start_expansion(self, payload, p):
        drop = payload.get("droplet", {})
        pp = payload.get("pp_irr", {})
        t_pp = payload.get("pp", {}).get("t", payload["t_spawn"])

        m_d = drop.get("m", 0.0)
        d = drop.get("d", 0.0)
        E_on_target = pp.get("energy_on_target", 0.0)

        # TF-F04 abnormal prepulse->main delay is handled via MP_DELAY; the
        # impulse itself depends on absorbed prepulse energy.
        E_abs = p["alpha_abs_pp"] * E_on_target
        # TF-F01 prepulse missed the droplet -> no impulse
        missed = self.ctx.faults.is_active(self.le_id, "TF-F01", t_pp)
        pointing_off = payload.get("pp", {}).get("pointing", [0.0, 0.0])
        hit_offset = math.hypot(pointing_off[0], pointing_off[1])
        if missed or hit_offset > p["miss_offset_m"] or m_d <= 0:
            E_abs = 0.0

        J = p["C_m_Ns_per_J"] * E_abs              # impulse [N s]
        dv = J / m_d if m_d > 0 else 0.0
        u_s = p["k_exp"] * dv
        # TF-F03 asymmetric expansion -> effective radial speed reduced
        if self.ctx.faults.is_active(self.le_id, "TF-F03", t_pp):
            u_s *= 0.6

        payload["expansion"] = {
            "u_s": u_s, "t0": t_pp, "R0": 0.5 * d, "m_d": m_d, "d": d,
            "hit_offset": hit_offset, "formed": E_abs > 0,
        }

    # -- main pulse: evaluate target at impact time -------------------------
    def _evaluate(self, payload, p, drop_id):
        exp = payload.get("expansion", {"u_s": 0.0, "t0": payload["t_spawn"],
                                        "R0": 0.0, "m_d": 0.0, "d": 0.0,
                                        "hit_offset": 0.0, "formed": False})
        t_mp = payload.get("mp", {}).get("t", payload["t_spawn"])
        dt_exp = max(t_mp - exp["t0"], 0.0)
        # TF-F04: abnormal delay changes how far the target has expanded
        u_s = exp["u_s"]
        R_s = exp["R0"] + u_s * dt_exp
        m_d = exp["m_d"]

        V = math.pi / 6.0 * exp["d"] ** 3
        h_c = 2.0 * V / (math.pi * R_s ** 2) if R_s > 0 else 0.0
        sigma = m_d / (math.pi * R_s ** 2) if R_s > 0 else 0.0

        # Weber-number fragmentation criterion
        We = C.RHO_SN * u_s ** 2 * exp["d"] / C.GAMMA_SN if exp["d"] > 0 else 0.0
        f_frag = C.clamp((We - p["We_crit"]) / p["We_scale"], 0.0, p["f_frag_max"])
        if self.ctx.faults.is_active(self.le_id, "TF-F02", t_mp):
            f_frag = min(f_frag + 0.4, 1.0)

        quality = Quality.OK if exp["formed"] else Quality.MODEL_EXTRAPOLATION
        self.emit(self._p["TARGET_RADIUS"], R_s, quality, drop_id, t=t_mp)
        self.emit(self._p["TARGET_THICKNESS"], h_c, quality, drop_id, t=t_mp)
        self.emit(self._p["TARGET_AREAL_DENS"], sigma, quality, drop_id, t=t_mp)
        self.emit(self._p["TARGET_FRAGMENT"], f_frag, quality, drop_id, t=t_mp)
        self.emit(self._p["TARGET_HIT_OFFSET"], exp["hit_offset"], quality, drop_id, t=t_mp)

        payload["target"] = {
            "R_s": R_s, "h_c": h_c, "sigma": sigma, "f_frag": f_frag,
            "m_d": m_d, "hit_offset": exp["hit_offset"], "formed": exp["formed"],
        }
