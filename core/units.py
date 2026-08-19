"""Unified unit, coordinate-frame, time and data-quality rules.

Implements manual chapter 4 (统一坐标、单位、时间和数据规则). All interface
values are SI; frames are explicit; every timestamped quantity carries
quality flags and validity ranges.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntFlag
from typing import Optional, Tuple


# ---------------------------------------------------------------------------
# Coordinate frames (manual 4.2). Each pose is a right-handed frame; positions
# are exchanged together with their frame id. We never assume a default frame.
# ---------------------------------------------------------------------------
FRAMES = ("SRC", "ZE", "LAS-PP", "LAS-MP", "COL", "IF")


class Frame(str):
    """A thin string subtype that must be a known frame id."""

    def __new__(cls, name: str):
        if name not in FRAMES:
            raise ValueError(f"unknown coordinate frame '{name}'")
        return super().__new__(cls, name)


# ---------------------------------------------------------------------------
# Quality flags (manual 4.4 & appendix B). A bitmask carried with every
# measurement / model output so consumers can reason about validity.
# ---------------------------------------------------------------------------
class Quality(IntFlag):
    OK = 0
    SENSOR_INVALID = 1 << 0      # BIT0 传感器无效
    OUT_OF_RANGE = 1 << 1        # BIT1 输入超范围
    MODEL_EXTRAPOLATION = 1 << 2 # BIT2 模型外推
    NOT_CONVERGED = 1 << 3       # BIT3 数值未收敛
    TIME_SYNC_ERROR = 1 << 4     # BIT4 时间同步异常
    CALIBRATION_EXPIRED = 1 << 5 # BIT5 校准过期
    COMM_TIMEOUT = 1 << 6        # BIT6 通信超时
    DEGRADED = 1 << 7            # BIT7 设备降额
    TRIPPED = 1 << 8             # BIT8 设备 TRIP
    EMERGENCY = 1 << 9           # BIT9 紧急停机

    @property
    def usable(self) -> bool:
        """True if the value may enter a control / dose loop."""
        bad = (Quality.SENSOR_INVALID | Quality.OUT_OF_RANGE
               | Quality.MODEL_EXTRAPOLATION | Quality.NOT_CONVERGED
               | Quality.TIME_SYNC_ERROR | Quality.CALIBRATION_EXPIRED)
        return not (self & bad)


# ---------------------------------------------------------------------------
# Fault severity (manual appendix B).
# ---------------------------------------------------------------------------
class Severity(IntFlag):
    INFO = 0
    ADVISORY = 1
    WARNING = 2
    TRIP = 3
    EMERGENCY = 4


# ---------------------------------------------------------------------------
# A sampled signal value: value + SI unit + frame + timestamp + quality.
# This is the atomic unit that travels across the co-simulation bus.
# ---------------------------------------------------------------------------
@dataclass
class Sample:
    value: object
    unit: str = "-"
    frame: Optional[str] = None
    time_ns: int = 0              # UInt64 ns timestamp (manual 4.3)
    quality: Quality = Quality.OK
    drop_id: Optional[int] = None  # DROP_ID linkage for per-droplet signals
    uncertainty_std: Optional[float] = None

    @property
    def usable(self) -> bool:
        return self.quality.usable


def s_to_ns(t_s: float) -> int:
    """Convert simulation seconds (float64) to integer nanoseconds."""
    return int(round(t_s * 1e9))


def ns_to_s(t_ns: int) -> float:
    return t_ns * 1e-9


# ---------------------------------------------------------------------------
# Validity domain helper: clamp-and-flag policy (manual 11, extrapolation_policy).
# ---------------------------------------------------------------------------
@dataclass
class Validity:
    lo: Optional[float] = None
    hi: Optional[float] = None

    def check(self, x: float) -> Tuple[float, bool]:
        """Return (clamped_value, extrapolated_flag)."""
        extrapolated = False
        xc = x
        if self.lo is not None and x < self.lo:
            xc = self.lo
            extrapolated = True
        if self.hi is not None and x > self.hi:
            xc = self.hi
            extrapolated = True
        return xc, extrapolated
