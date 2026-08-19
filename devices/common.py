"""Shared physical constants and small helpers for the device models.

Values are representative public-data anchors for a low-repetition-rate
2 um Sn-LPP research platform (whitepaper chapter 4 / 6). They are parameters,
not claims about any proprietary machine.
"""
from __future__ import annotations

import numpy as np

# --- tin --------------------------------------------------------------------
RHO_SN = 7000.0          # kg/m^3, liquid tin near operating temperature
T_MELT_SN = 505.0        # K, tin melting point
GAMMA_SN = 0.55          # N/m, surface tension (liquid Sn, ~500 K)

# --- EUV band definition ----------------------------------------------------
LAMBDA_EUV = 13.5e-9     # m, centre wavelength
BANDWIDTH_FRAC = 0.02    # in-band = 13.5 nm within 2% bandwidth

# --- default geometry -------------------------------------------------------
NOZZLE_TO_ZE = 0.020     # m, flight distance nozzle -> interaction point
MEAS_FRAC = 0.5          # measurement plane sits at 50% of the flight path

# --- helpers ----------------------------------------------------------------
def gaussian_peak_energy(energy_J, tau_s, radius_m):
    """Peak irradiance of a top-hat-equivalent pulse on a spot of given radius."""
    area = np.pi * radius_m ** 2
    if area <= 0 or tau_s <= 0:
        return 0.0
    return energy_J / (tau_s * area)


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def erf_like(x):
    """Smooth 0..1 gate used for thresholds."""
    return 0.5 * (1.0 + np.tanh(2.0 * x))


class SourceState:
    """Operating state machine of manual 5.1 (source module)."""
    OFF = 0
    SAFE = 1
    PUMP = 2
    READY = 3
    RUN = 4
    DEGRADED = 5
    FAULT = 6
    MAINT = 7

    NAMES = {0: "OFF", 1: "SAFE", 2: "PUMP", 3: "READY", 4: "RUN",
             5: "DEGRADED", 6: "FAULT", 7: "MAINT"}
