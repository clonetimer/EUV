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
                "quality": int(sample["quality"]) if sample.get("quality") is not None else None,
                "usable": sample.get("usable") if isinstance(sample.get("usable"), bool) else None,
            })
    return observe


def _window_stats(rows: list[dict], signal: str, start: float, end: float) -> dict:
    raw = [row for row in rows
           if row["signal"] == signal and start <= row["time_s"] < end]
    selected = [row for row in raw if row.get("usable") is True]
    values = [row["value"] for row in selected]
    return {
        "count": len(values),
        "raw_count": len(raw),
        "unknown_quality_count": sum(row.get("usable") is None for row in raw),
        "excluded_unusable_count": sum(row.get("usable") is False for row in raw),
        "median": statistics.median(values) if values else None,
        "mean": statistics.fmean(values) if values else None,
        "min": min(values) if values else None,
        "max": max(values) if values else None,
        "stdev": statistics.stdev(values) if len(values) > 1 else None,
    }


_DROP_FIELDS = {
    "DG_DROP_DIAM": "d", "DG_DROP_VEL": "v",
    "PP_ENERGY_ACT": "pp_energy", "MP_ENERGY_ACT": "mp_energy",
    "EUV_CE": "ce", "EUV_E_INBAND": "E_IB",
    "IF_E_INBAND": "E_IF", "MEAS_E_INBAND": "meas_E",
    "TARGET_HIT_OFFSET": "hit_offset",
}


def _drop_comparisons(baseline_bundle, fault_bundle, scenario) -> list[dict]:
    """Compare shared DROP_ID pulse records inside each declared fault window."""
    baseline = {int(row["drop_id"]): row for row in baseline_bundle.ctx.state.get("pulses", []) if row.get("drop_id") is not None}
    faulted = {int(row["drop_id"]): row for row in fault_bundle.ctx.state.get("pulses", []) if row.get("drop_id") is not None}
    output = []
    for fault in scenario.faults:
        checks = [x for x in get_fault_effects(scenario.name) if x["le_id"] == fault.le_id and x["fault_code"] == fault.code]
        for check in checks:
            for signal in check["signals"]:
                field = _DROP_FIELDS.get(signal)
                if field is None:
                    continue
                pairs = []
                for drop_id in sorted(set(baseline) & set(faulted)):
                    b, f = baseline[drop_id], faulted[drop_id]
                    tb, tf = float(b.get("t_spawn") or 0.0), float(f.get("t_spawn") or 0.0)
                    if not (fault.t_start <= tb < fault.t_end and fault.t_start <= tf < fault.t_end):
                        continue
                    try:
                        vb, vf = float(b[field]), float(f[field])
                    except (KeyError, TypeError, ValueError):
                        continue
                    if math.isfinite(vb) and math.isfinite(vf):
                        pairs.append({"drop_id": drop_id, "baseline": vb, "fault": vf, "delta": vf-vb})
                def summary(values):
                    return {"count": len(values), "median": statistics.median(values) if values else None,
                            "mean": statistics.fmean(values) if values else None,
                            "stdev": statistics.stdev(values) if len(values)>1 else None}
                output.append({"le_id": fault.le_id, "fault_code": fault.code, "signal": signal,
                    "field": field, "window_s": [float(fault.t_start), float(fault.t_end)],
                    "matched_drop_ids": len(pairs),
                    "baseline": summary([x["baseline"] for x in pairs]),
                    "fault": summary([x["fault"] for x in pairs]),
                    "paired_delta_median": statistics.median([x["delta"] for x in pairs]) if pairs else None,
                    "paired_delta_mean": statistics.fmean([x["delta"] for x in pairs]) if pairs else None,
                    "paired_delta_stdev": statistics.stdev([x["delta"] for x in pairs]) if len(pairs) > 1 else None,
                    "paired_delta_min": min((x["delta"] for x in pairs), default=None),
                    "paired_delta_max": max((x["delta"] for x in pairs), default=None),
                    "changed_fraction": (sum(abs(x["delta"]) > 1e-12 for x in pairs) / len(pairs)) if pairs else None,
                    "paired": pairs, "status": "paired" if pairs else "no_matched_drops",
                    "interpretation": "per_drop_descriptive"})
    return output

def run_fault_comparison(
    scenario_name: str,
    baseline_h5: str | None = None,
    fault_h5: str | None = None,
    execution_mode: str = "fast",
    seed: int | None = None,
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
        execution_mode=execution_mode, seed=seed,
    )
    # Replace the scenario faults only in this comparison baseline.
    baseline_bundle.ctx.faults = FaultBus()
    baseline_bundle.sched.faults = baseline_bundle.ctx.faults
    baseline_result = execute_run(baseline_bundle, baseline_obj)

    fault_bundle, fault_obj = prepare_run(
        scenario_name, out_h5=fault_h5,
        progress_callback=_collecting_callback(fault_rows),
        execution_mode=execution_mode, seed=seed,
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
        "seed": int(scenario.seed if seed is None else seed),
        "execution_mode": execution_mode,
        "baseline": baseline_result,
        "fault_run": fault_result,
        "comparisons": comparisons,
        "drop_comparisons": _drop_comparisons(baseline_bundle, fault_bundle, scenario),
        "limitations": [
            "信号变化为描述性成对对照，不是自动故障效果PASS判据",
            "宏步信号统计与DROP_ID逐滴配对统计分别报告；仅配对两次运行共有且时间均落入故障窗口的DROP_ID",
            "同一随机种子控制随机序列起点，但故障改变事件路径时不保证逐事件完全配对",
            "质量不可用的样本不纳入统计",
        ],
    }


def run_fault_multiseed(
    scenario_name: str,
    seeds: list[int],
    execution_mode: str = "fast",
    output_root: str | None = None,
) -> dict:
    """Run paired baseline/fault experiments over explicit independent seeds.

    Confidence bounds are descriptive normal-approximation intervals over
    seed-level paired medians; they are not a substitute for a pre-registered
    inferential design.
    """
    if not seeds or len(set(seeds)) != len(seeds):
        raise ValueError("seeds 必须是非空且不重复的整数列表")
    from pathlib import Path
    root = Path(output_root) if output_root is not None else None
    runs = []
    for seed in seeds:
        kwargs = {}
        if root is not None:
            seed_root = root / ('seed_' + str(int(seed)))
            seed_root.mkdir(parents=True, exist_ok=True)
            kwargs = {'baseline_h5': str(seed_root / 'baseline.h5'),
                      'fault_h5': str(seed_root / 'fault.h5')}
        runs.append(run_fault_comparison(
            scenario_name, execution_mode=execution_mode, seed=int(seed), **kwargs
        ))
    groups: dict[tuple[str, str], list[dict]] = {}
    for run in runs:
        for row in run["drop_comparisons"]:
            if row["status"] == "paired" and row["paired_delta_median"] is not None:
                groups.setdefault((row["fault_code"], row["signal"]), []).append({
                    "seed": run["seed"],
                    "delta_median": float(row["paired_delta_median"]),
                    "matched_drop_ids": int(row["matched_drop_ids"]),
                })
    summaries = []
    for (fault_code, signal), rows in sorted(groups.items()):
        values = [row["delta_median"] for row in rows]
        mean = statistics.fmean(values)
        sd = statistics.stdev(values) if len(values) > 1 else None
        se = sd / math.sqrt(len(values)) if sd is not None else None
        summaries.append({
            "fault_code": fault_code,
            "signal": signal,
            "seed_count": len(values),
            "seed_results": rows,
            "mean_seed_delta": mean,
            "stdev_seed_delta": sd,
            "ci95_normal_approx": [mean - 1.96 * se, mean + 1.96 * se] if se is not None else None,
            "interpretation": "multi_seed_descriptive",
        })
    return {
        "scenario": scenario_name,
        "method": "multi_seed_paired_drop_id",
        "seeds": [int(seed) for seed in seeds],
        "runs": runs,
        "summaries": summaries,
        "limitations": [
            "置信区间为种子级配对中位数的正态近似描述区间，种子数较少时不作为确认性推断",
            "每个种子内部仅匹配两次运行共有且均落入故障窗口的DROP_ID",
            "场景模型、故障语义和预注册验收阈值仍需独立审查",
        ],
    }
