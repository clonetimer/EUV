"""Signal / port model and the co-simulation bus.

A *port* is one named interface variable with direction, SI unit, coordinate
frame, update semantics and a validity range — exactly the fields required by
the global ICD (manual chapter 5). Devices declare their ports; the bus wires
producers to consumers and records the latest sample of every signal.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional

from .units import Quality, Sample, Validity


class Direction(str, Enum):
    IN = "in"
    OUT = "out"


class Update(str, Enum):
    """Sampling semantics required by manual 4.3."""
    PERIODIC = "periodic"      # 周期采样
    EVENT = "event"            # 事件触发 (逐滴)
    HELD = "held"              # 保持值
    WINDOW = "window"          # 窗口积分


@dataclass
class Port:
    name: str
    direction: Direction
    unit: str = "-"
    frame: Optional[str] = None
    update: Update = Update.PERIODIC
    rate_hz: Optional[float] = None      # for periodic ports
    validity: Validity = field(default_factory=Validity)
    doc: str = ""

    def key(self) -> str:
        return self.name


class Bus:
    """Central signal store. Latest-value semantics per signal.

    The bus does not own physics; it only carries :class:`Sample` objects and
    enforces that a consumer never reads a signal that has no producer.
    """

    def __init__(self) -> None:
        self._latest: Dict[str, Sample] = {}
        self._producers: Dict[str, str] = {}   # signal name -> device le_id
        self._consumers: Dict[str, List[str]] = {}

    # -- wiring -------------------------------------------------------------
    def register_producer(self, le_id: str, port: Port) -> None:
        if port.name in self._producers and self._producers[port.name] != le_id:
            raise ValueError(
                f"signal '{port.name}' produced by both "
                f"'{self._producers[port.name]}' and '{le_id}'"
            )
        self._producers[port.name] = le_id

    def register_consumer(self, le_id: str, port: Port) -> None:
        self._consumers.setdefault(port.name, []).append(le_id)

    # -- IO -----------------------------------------------------------------
    def write(self, name: str, sample: Sample, le_id: str = "?") -> None:
        if name not in self._producers:
            raise KeyError(f"signal '{name}' has no registered producer")
        self._latest[name] = sample

    def read(self, name: str, default: Optional[Sample] = None) -> Optional[Sample]:
        return self._latest.get(name, default)

    def value(self, name: str, default=None):
        s = self._latest.get(name)
        return s.value if s is not None else default

    def has(self, name: str) -> bool:
        return name in self._latest

    # -- introspection ------------------------------------------------------
    def unconnected_inputs(self) -> List[str]:
        missing = []
        for sig, consumers in self._consumers.items():
            if sig not in self._producers and consumers:
                missing.append(sig)
        return sorted(missing)

    def signals(self) -> List[str]:
        return sorted(self._latest.keys())

    def snapshot(self) -> Dict[str, dict]:
        """Return a detached, serialization-friendly snapshot of latest samples.

        Values are observational only: this method never mutates samples or
        participates in device calculations. Quality is retained as an integer
        bitmask so API/UI layers can interpret flags without losing information.
        """
        result: Dict[str, dict] = {}
        for name, sample in self._latest.items():
            result[name] = {
                "value": copy.deepcopy(sample.value),
                "unit": sample.unit,
                "frame": sample.frame,
                "time_ns": int(sample.time_ns),
                "quality": int(sample.quality),
                "usable": bool(sample.usable),
                "drop_id": sample.drop_id,
                "uncertainty_std": sample.uncertainty_std,
            }
        return result
