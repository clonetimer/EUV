"""Paired baseline-vs-fault experiments for registered EUV fault scenarios.

This produces descriptive signal deltas, not an automatic acceptance verdict.
Both runs use identical scenario parameters and random seed; only the declared
FaultSpec list differs. Numeric scalar samples are collected from the native
Bus observer at macro-step boundaries.
"""
from __future__ import annotations

import copy
import math
import statistics
from dataclasses import replace
from typing import Any

from ..scenarios import REGISTRY
from ..core.scheduler import FaultBus
from .fault_effects import get_fault_effects
from .service import execute_run, prepare_run


def _collecting_callback(rows: list[dict]):
    seen: set[tuple[str, int]] = set()

    def observe(update: dict) -> None:
        t = float(update.get("sim_time_s", 0.0))
        for name, sample in update.get("signals", {}).items():
            value = sample.get("value")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            value = float(value)
            if not math.isfinite(value):
                continue
            time_ns = int(sample.get("time_ns", int(t * 1e9)))
            identity = (name, time_ns)
            if identity in seen:
                continue
            seen.add(identity)
            rows.append({
                "signal": name,
                "time_s": time_ns / 1e9,
                "value": value,
                "quality": int(sample.get("quality", 0)),
                "usable": bool(sample.get("usable", True)),
            })
    return observe


def _window_stats(rows: list[dict], signal: str, start: float, end: float) -> dict:
    selected = [
        row for row in rows
        if row["signal"] == signal and start <= row["time_s"] < end
        and row["usable"]
    ]
    values = [row["value"] for row in selected]
    return {
        "count": len(values),
        "median": statistics.median(values) if values else None,
        "mean": statistics.fmean(values) if values else None,
        "min": min(values) if values else None,
        "max": max(values) if values else None,
        "stdev": statistics.stdev(values) if len(values) > 1 else None,
    }


def run_fault_comparison(
    scenario_name: str,
    baseline_h5: str | None = None,
    fault_h5: str | None = None,
    execution_mode: str = "fast",
) -> dict:
    """Run matched no-fault and fault-injected simulations and compare signals."""
    if scenario_name not in REGISTRY:
        raise ValueError(f"未知仿真场景: {scenario_name}")
    scenario = REGISTRY[scenario_name]
    if not scenario.faults:
        raise ValueError(f"{scenario_name} 没有登记故障注入")
    checks = get_fault_effects(scenario_name)

    baseline_rows: list[dict] = []
    fault_rows: list[dict] = []
    baseline_bundle, baseline_obj = prepare_run(
        scenario_name, out_h5=baseline_h5,
        progress_callback=_collecting_callback(baseline_rows),
        execution_mode=execution_mode,
    )
    # Replace the scenario faults only in this comparison baseline.
    baseline_bundle.ctx.faults = FaultBus()
    baseline_bundle.sched.faults = baseline_bundle.ctx.faults
    baseline_result = execute_run(baseline_bundle, baseline_obj)

    fault_bundle, fault_obj = prepare_run(
        scenario_name, out_h5=fault_h5,
        progress_callback=_collecting_callback(fault_rows),
        execution_mode=execution_mode,
    )
    fault_result = execute_run(fault_bundle, fault_obj)

    comparisons = []
    for fault in scenario.faults:
        for check in checks:
            if check["le_id"] != fault.le_id or check["fault_code"] != fault.code:
                continue
            start, end = float(fault.t_start), float(fault.t_end)
            for signal in check["signals"]:
                base_stats = _window_stats(baseline_rows, signal, start, end)
                fault_stats = _window_stats(fault_rows, signal, start, end)
                b, f = base_stats["median"], fault_stats["median"]
                delta = (f - b) if b is not None and f is not None else None
                relative = (delta / abs(b)) if delta is not None and abs(b) > 1e-15 else None
                comparisons.append({
                    "le_id": fault.le_id,
                    "fault_code": fault.code,
                    "signal": signal,
                    "window_s": [start, end],
                    "baseline": base_stats,
                    "fault": fault_stats,
                    "delta": delta,
                    "stdev_delta": (fault_stats["stdev"] - base_stats["stdev"] if fault_stats["stdev"] is not None and base_stats["stdev"] is not None else None),
                    "relative_delta": relative,
                    "status": (
                        "comparable" if base_stats["count"] and fault_stats["count"]
                        else "insufficient_samples"
                    ),
                    "interpretation": "descriptive_only",
                })

    return {
        "scenario": scenario_name,
        "method": "paired_same_seed_baseline_vs_fault",
        "seed": int(scenario.seed),
        "execution_mode": execution_mode,
        "baseline": baseline_result,
        "fault_run": fault_result,
        "comparisons": comparisons,
        "limitations": [
            "信号变化为描述性成对对照，不是自动故障效果PASS判据",
            "当前只统计总线宏步观测到的数值标量；逐滴事件量需按DROP_ID另行分析",
            "同一随机种子控制随机序列起点，但故障改变事件路径时不保证逐事件完全配对",
            "质量不可用的样本不纳入统计",
        ],
    }
