"""LE-07 锡等离子体与 EUV 辐射 (plasma / radiation, L1 semi-empirical).

Maps the main-pulse irradiance and the preformed target into in-band EUV
energy via a conversion-efficiency response surface anchored to public 2 um
Sn-LPP data (whitepaper 2.2, refs [3][4][5]). The absorbed laser energy is
partitioned into in-band, out-of-band, kinetic, back-reflection, transmission
and residual heat, closed to machine precision by construction.
"""
from __future__ import annotations

import math

import numpy as np

from ..core.base import DeviceModel
from ..core.scheduler import EvKind
from ..core.units import Quality
from . import common as C
from .signals_catalog import IN, OUT


class PlasmaEUV(DeviceModel):
    le_id = "LE-07"
    name = "锡等离子体与EUV辐射"

    def declare_ports(self):
        self._ports += [
            IN("TARGET_IRRADIANCE"),
            OUT("EUV_E_INBAND"), OUT("EUV_E_OUTBAND"), OUT("EUV_CE"),
            OUT("EUV_SOURCE_SIZE"), OUT("DEBRIS_MASS_ION"),
            OUT("DEBRIS_MASS_NEUT"), OUT("LASER_REFLECT"),
        ]
        self._p = {p.name: p for p in self._ports}

    def initialize(self):
        p = self.ctx.params[self.le_id]
        # cumulative energy partition for the run-level energy balance
        self.cum = {"in": 0.0, "IB": 0.0, "OOB": 0.0, "KE": 0.0,
                    "REF": 0.0, "TRANS": 0.0, "HEAT": 0.0}
        self.n_fired = 0

    # -- conversion-efficiency response surface ------------------------------
    def _ce(self, I, sigma, hit_offset, formed, p):
        quality = Quality.OK
        # validity domain (manifest example): clamp-and-flag extrapolation
        Ic, extr_I = self._clamp_domain(I, p["I_lo"], p["I_hi"])
        sc, extr_s = self._clamp_domain(sigma, p["sigma_lo"], p["sigma_hi"])
        if extr_I or extr_s:
            quality |= Quality.MODEL_EXTRAPOLATION

        f_I = math.exp(-0.5 * ((math.log(max(Ic, 1.0)) - math.log(p["I_opt"]))
                               / p["sigma_lnI"]) ** 2) if Ic > 0 else 0.0
        f_s = math.exp(-0.5 * ((sc - p["sigma_opt"]) / p["sigma_sigma"]) ** 2)
        f_hit = math.exp(-0.5 * (hit_offset / p["sigma_hit_m"]) ** 2)
        f_formed = 1.0 if formed else p["ce_unformed_factor"]

        ce = p["eta_peak"] * f_I * f_s * f_hit * f_formed
        # PL-F02 over-dense self-absorption caps usable in-band output
        if self.ctx.faults.is_active(self.le_id, "PL-F02", self.ctx.t):
            ce *= 0.6
            quality |= Quality.DEGRADED
        # PL-F01 burn-through: too little mass -> laser punches through
        if self.ctx.faults.is_active(self.le_id, "PL-F01", self.ctx.t):
            ce *= 0.5
            quality |= Quality.DEGRADED
        return max(ce, 0.0), quality

    @staticmethod
    def _clamp_domain(x, lo, hi):
        if x < lo:
            return lo, True
        if x > hi:
            return hi, True
        return x, False

    # -- main-pulse physics --------------------------------------------------
    def on_event(self, kind, payload):
        if kind != EvKind.MAINPULSE:
            return
        p = self.ctx.params[self.le_id]
        drop_id = payload.get("drop_id")
        t = payload.get("mp", {}).get("t", payload["t_spawn"])

        mp_irr = payload.get("mp_irr", {})
        target = payload.get("target", {})
        I = mp_irr.get("irradiance", 0.0)
        E_in = mp_irr.get("energy_on_target", 0.0)
        m_d = target.get("m_d", 0.0)

        ce, quality = self._ce(I, target.get("sigma", 0.0),
                               target.get("hit_offset", 0.0),
                               target.get("formed", False), p)

        # ---- energy partition (closure by construction) -------------------
        a = p["alpha_abs_mp"]
        E_IB = ce * E_in
        E_IB = min(E_IB, a * E_in)                       # cannot exceed absorbed
        E_REF = (1.0 - a) * p["f_ref_unabs"] * E_in
        E_TRANS = (1.0 - a) * (1.0 - p["f_ref_unabs"]) * E_in
        absorbed_left = a * E_in - E_IB
        E_OOB = p["f_OOB_abs"] * absorbed_left
        E_KE = p["f_KE_abs"] * absorbed_left
        E_HEAT = absorbed_left - E_OOB - E_KE            # residual, >= 0
        if E_HEAT < 0:
            E_HEAT = 0.0

        # ---- source size & spectrum ---------------------------------------
        R_s = target.get("R_s", 0.0)
        src_fwhm = max(p["src_size_factor"] * R_s, p["src_size_min_m"])
        spectrum = self._build_spectrum(E_IB, E_OOB, p)

        # ---- debris --------------------------------------------------------
        f_ion = p["f_ion_debris"]
        m_ion = f_ion * m_d
        m_neut = (1.0 - f_ion) * m_d

        self.emit(self._p["EUV_E_INBAND"], E_IB, quality, drop_id, t=t)
        self.emit(self._p["EUV_E_OUTBAND"], E_OOB, quality, drop_id, t=t)
        self.emit(self._p["EUV_CE"], ce, quality, drop_id, t=t)
        self.emit(self._p["EUV_SOURCE_SIZE"], src_fwhm, quality, drop_id, t=t)
        self.emit(self._p["DEBRIS_MASS_ION"], m_ion, quality, drop_id, t=t)
        self.emit(self._p["DEBRIS_MASS_NEUT"], m_neut, quality, drop_id, t=t)
        self.emit(self._p["LASER_REFLECT"], E_REF, quality, drop_id, t=t)

        self.cum["in"] += E_in
        self.cum["IB"] += E_IB
        self.cum["OOB"] += E_OOB
        self.cum["KE"] += E_KE
        self.cum["REF"] += E_REF
        self.cum["TRANS"] += E_TRANS
        self.cum["HEAT"] += E_HEAT
        if E_in > 0:
            self.n_fired += 1

        payload["plasma"] = {
            "t": t, "ce": ce, "quality": quality,
            "E_in": E_in, "E_IB": E_IB, "E_OOB": E_OOB, "E_KE": E_KE,
            "E_REF": E_REF, "E_TRANS": E_TRANS, "E_HEAT": E_HEAT,
            "src_fwhm": src_fwhm, "spectrum": spectrum,
            "m_ion": m_ion, "m_neut": m_neut, "m_d": m_d,
        }

    def _build_spectrum(self, E_IB, E_OOB, p):
        """Return (lambda_nm, J/nm) with in-band integral = E_IB by design."""
        lam = np.linspace(p["spec_lo_nm"], p["spec_hi_nm"], p["spec_n"])
        l0 = C.LAMBDA_EUV * 1e9
        bw = C.BANDWIDTH_FRAC * l0                       # 2% bandwidth in nm
        sigma_in = bw / 2.355
        g = np.exp(-0.5 * ((lam - l0) / sigma_in) ** 2)
        area_in = np.trapezoid(g, lam)
        in_band = (E_IB / area_in) * g if area_in > 0 else np.zeros_like(lam)
        continuum = (E_OOB / (lam[-1] - lam[0])) * np.ones_like(lam)
        return lam, in_band + continuum

    # -- balances ------------------------------------------------------------
    def balance_report(self):
        e = {
            "laser_on_target_J": self.cum["in"],
            "euv_inband_J": self.cum["IB"],
            "euv_outband_J": self.cum["OOB"],
            "kinetic_J": self.cum["KE"],
            "backreflected_J": self.cum["REF"],
            "transmitted_J": self.cum["TRANS"],
            "residual_heat_J": self.cum["HEAT"],
        }
        return (e, {})
