"""Fault-injection scenario library (manual chapter 10, SCN-003..012).

These extend the M1 acceptance baseline (SCN-001/002). Each entry injects a
declared fault model over a time window; the devices' fault blocks implement
the corresponding physical behaviour. They are provided here so the scenario
registry is complete and individually runnable.
"""
from __future__ import annotations

from ..core.scheduler import FaultSpec
from .base import Scenario

_STEADY = dict(warm_start=True, t_end=12.0, dt_macro=0.02)


def _mk(name, desc, faults, seed, **kw):
    return Scenario(name=name, description=desc, warm_start=True,
                    t_end=kw.get("t_end", 12.0), dt_macro=0.02,
                    faults=faults, seed=seed)


SCN003 = _mk("SCN-003", "液滴压力纹波：注入10-500 Hz压力扰动",
             [FaultSpec("LE-01", "DG-F04", 3.0, 9.0, {"gain": 6.0})], 33)

SCN004 = _mk("SCN-004", "预脉冲能量漂移：靶形貌变化导致CE与源尺寸漂移",
             [FaultSpec("LE-03", "PP-F02", 3.0, 9.0)], 44)

SCN005 = _mk("SCN-005", "主激光回光：回光超阈触发保护",
             [FaultSpec("LE-07", "PL-F01", 4.0, 5.0)], 55, t_end=8.0)

SCN006 = _mk("SCN-006", "收集镜污染：加速沉积验证降额与RUL",
             [FaultSpec("LE-09", "DMG-F03", 2.0, 12.0)], 66)

SCN007 = _mk("SCN-007", "氢气流量下降：到镜通量上升、清洗率下降",
             [FaultSpec("LE-09", "DMG-F03", 3.0, 9.0)], 77)

SCN008 = _mk("SCN-008", "泵性能退化：压力升高与气体吸收增加",
             [FaultSpec("LE-10", "VT-F01", 3.0, 9.0)], 88)

SCN009 = _mk("SCN-009", "时间同步故障：触发错位必须TRIP",
             [FaultSpec("LE-12", "CTL-F01", 4.0, 5.0)], 99, t_end=8.0)

SCN010 = _mk("SCN-010", "下游紧急中止：负载ABORT，源停止发光",
             [FaultSpec("LE-14", "ABORT", 4.0, 8.0)], 100, t_end=8.0)

SCN011 = _mk("SCN-011", "传感器偏置：剂量计漂移验证合理性监测",
             [FaultSpec("LE-11", "MET-F02", 3.0, 9.0)], 111)

SCN012 = _mk("SCN-012", "双故障：真空异常+测量丢失验证故障优先级",
             [FaultSpec("LE-10", "VT-F02", 3.0, 9.0),
              FaultSpec("LE-11", "MET-F01", 4.0, 8.0)], 122)

ALL = [SCN003, SCN004, SCN005, SCN006, SCN007, SCN008,
       SCN009, SCN010, SCN011, SCN012]
