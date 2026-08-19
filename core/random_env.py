"""Correlated random processes (manual 7.3).

Droplet size, arrival time, laser energy, pointing and measurement noise are
*not* independent. This module provides a small set of named, time-correlated
processes (AR2, random walk, white Gaussian) that multiple devices can draw
from, so a single physical disturbance (e.g. supply-pressure ripple) coherently
modulates every signal it affects.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

import numpy as np


@dataclass
class ProcessSpec:
    name: str
    type: str                     # 'AR2' | 'random_walk' | 'gaussian'
    sigma: float = 0.0            # steady-state std (AR2/gaussian) or rate (rw)
    tau_s: float = 1.0            # correlation time for AR2
    affects: List[str] = field(default_factory=list)


class RandomEnv:
    """Drives all correlated processes from a single seeded generator."""

    def __init__(self, specs: List[ProcessSpec], seed: int = 0, dt: float = 1e-3):
        self.specs = {s.name: s for s in specs}
        self.rng = np.random.default_rng(seed)
        self.dt = dt
        self.seed = seed
        self._state: Dict[str, np.ndarray] = {}
        self._value: Dict[str, float] = {}
        for s in specs:
            if s.type == "AR2":
                self._state[s.name] = np.zeros(2)
            elif s.type == "random_walk":
                self._state[s.name] = np.zeros(1)
            else:
                self._state[s.name] = np.zeros(1)
            self._value[s.name] = 0.0

    # -- one integration step for the continuous (AR2 / rw) processes ------
    def step(self, dt: float) -> None:
        for name, s in self.specs.items():
            if s.type == "AR2":
                self._value[name] = self._ar2_step(name, s, dt)
            elif s.type == "random_walk":
                st = self._state[name]
                st[0] += s.sigma * np.sqrt(dt) * self.rng.standard_normal()
                self._value[name] = st[0]
            # 'gaussian' is white: refreshed on demand via sample()

    def _ar2_step(self, name: str, s: ProcessSpec, dt: float) -> float:
        # Discretised 2nd-order autoregression with correlation time tau.
        st = self._state[name]
        omega = 1.0 / max(s.tau_s, 1e-9)
        phi = np.exp(-dt * omega)
        x1, x0 = st[1], st[0]
        drive = s.sigma * np.sqrt(1.0 - phi ** 2) * self.rng.standard_normal()
        xnew = phi * x1 + 0.0 * x0 + drive
        st[0], st[1] = x1, xnew
        return xnew

    # -- access -------------------------------------------------------------
    def value(self, name: str) -> float:
        """Current (time-correlated) value of a process."""
        return self._value.get(name, 0.0)

    def sample_gaussian(self, name: str) -> float:
        """White (uncorrelated) draw scaled by the process sigma."""
        s = self.specs.get(name)
        sigma = s.sigma if s is not None else 0.0
        return sigma * self.rng.standard_normal()

    def uniform(self, lo: float, hi: float) -> float:
        return self.rng.uniform(lo, hi)

    def normal(self, mu: float = 0.0, sigma: float = 1.0) -> float:
        return mu + sigma * self.rng.standard_normal()
