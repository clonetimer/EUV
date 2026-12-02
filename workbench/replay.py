"""Read-only HDF5 history and time-cursor replay for workbench runs."""
from __future__ import annotations

import re
from pathlib import Path
import math
from typing import Any

import h5py
import numpy as np

from ..devices.signals_catalog import _SPEC as SIGNAL_SPEC


_RUN_ID = re.compile(r"^[0-9a-f]{32}$")


def _run_file(root: str | Path, run_id: str) -> Path:
    if not _RUN_ID.fullmatch(run_id):
        raise ValueError("invalid run_id")
    base = Path(root).resolve()
    target = (base / run_id / "result.h5").resolve()
    if base not in target.parents:
        raise ValueError("run path escapes output root")
    if not target.is_file():
        raise FileNotFoundError(f"run archive not found: {run_id}")
    return target


def _decode(value: Any) -> Any:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace").rstrip("\x00")
    if isinstance(value, np.generic):
        return _decode(value.item())
    if isinstance(value, np.ndarray):
        items = value.tolist()
        if isinstance(items, list):
            return [_decode(item) for item in items]
        return _decode(items)
    if isinstance(value, (list, tuple)):
        return [_decode(item) for item in value]
    return value


def list_history(root: str | Path) -> list[dict]:
    base = Path(root).resolve()
    if not base.exists():
        return []
    rows = []
    for folder in base.iterdir():
        if not folder.is_dir() or not _RUN_ID.fullmatch(folder.name):
            continue
        archive = folder / "result.h5"
        if not archive.is_file():
            continue
        try:
            with h5py.File(archive, "r") as f:
                attrs = dict(f.get("run_metadata", {}).attrs) if "run_metadata" in f else {}
                events = f.get("time/events")
                slow = f.get("time/slow")
                rows.append({
                    "run_id": folder.name,
                    "scenario": _decode(attrs.get("scenario", "unknown")),
                    "execution_mode": _decode(attrs.get("execution_mode", "unknown")),
                    "t_end_s": float(attrs.get("t_end_s", 0.0)),
                    "event_count": int(len(events)) if events is not None else 0,
                    "slow_samples": int(len(slow)) if slow is not None else 0,
                    "archive_bytes": archive.stat().st_size,
                })
        except (OSError, ValueError):
            continue
    return sorted(rows, key=lambda row: row["run_id"], reverse=True)


def audit_archived_balances(balances: dict) -> dict:
    """Compute run-level closure diagnostics; not physical model validation."""
    result = {}
    energy = balances.get("energy_balance", {})
    outputs = ("euv_inband_J", "euv_outband_J", "kinetic_J",
               "backreflected_J", "transmitted_J", "residual_heat_J")
    required = set(("laser_on_target_J",) + outputs)
    if required.issubset(energy):
        source = float(energy["laser_on_target_J"])
        components = {name: float(energy[name]) for name in outputs}
        output_sum = sum(components.values())
        residual = source - output_sum
        tolerance = max(1e-12, abs(source) * 1e-10)
        nonnegative = all(v >= -tolerance for v in [source] + list(components.values()))
        result["energy_partition"] = {
            "status": "within_roundoff_tolerance" if abs(residual) <= tolerance and nonnegative else "outside_roundoff_tolerance",
            "input_J": source, "output_sum_J": output_sum,
            "closure_residual_J": residual,
            "relative_residual": residual / abs(source) if abs(source) > 1e-15 else None,
            "tolerance_J": tolerance, "components_J": components,
            "nonnegative_components": nonnegative,
            "basis": "LE-07 cumulative energy partition identity",
        }
    else:
        result["energy_partition"] = {"status": "not_assessable_missing_components",
                                      "missing_components": sorted(required - set(energy))}
    mass = balances.get("mass_balance", {})
    mass_keys = ("tin_dispensed_kg", "tin_fired_kg", "tin_dumped_kg")
    if set(mass_keys).issubset(mass):
        dispensed, fired, dumped = [float(mass[k]) for k in mass_keys]
        residual = dispensed - fired - dumped
        tolerance = max(1e-15, abs(dispensed) * 1e-10)
        nonnegative = all(v >= -tolerance for v in (dispensed, fired, dumped))
        result["tin_mass_accounting"] = {
            "status": "within_roundoff_tolerance" if abs(residual) <= tolerance and nonnegative else "outside_roundoff_tolerance",
            "dispensed_kg": dispensed, "fired_kg": fired, "dumped_kg": dumped,
            "closure_residual_kg": residual, "tolerance_kg": tolerance,
            "nonnegative_components": nonnegative,
            "basis": "dispensed = fired + dumped bookkeeping identity",
        }
    else:
        result["tin_mass_accounting"] = {"status": "not_assessable_missing_components",
                                         "missing_components": sorted(set(mass_keys) - set(mass))}
    flow_keys = ("tin_fired_kg", "tin_to_collector_kg", "tin_to_if_kg",
                 "tin_captured_kg", "tin_pumped_or_other_kg")
    if set(flow_keys).issubset(mass):
        fired, to_collector, to_if, captured, other = [float(mass[k]) for k in flow_keys]
        residual = fired - to_collector - to_if - captured - other
        tolerance = max(1e-15, abs(fired) * 1e-10)
        nonnegative = all(v >= -tolerance for v in
                          (fired, to_collector, to_if, captured, other))
        result["tin_fate_accounting"] = {
            "status": "within_roundoff_tolerance" if abs(residual) <= tolerance and nonnegative else "outside_roundoff_tolerance",
            "fired_kg": fired, "to_collector_kg": to_collector,
            "to_if_kg": to_if, "captured_kg": captured,
            "pumped_or_other_kg": other, "closure_residual_kg": residual,
            "tolerance_kg": tolerance, "nonnegative_components": nonnegative,
            "basis": "fired = to_collector + to_if + captured + pumped_or_other",
        }
    else:
        result["tin_fate_accounting"] = {
            "status": "not_assessable_missing_components",
            "missing_components": sorted(set(flow_keys) - set(mass)),
        }
    return result


def audit_if_energy_transfer(pulses: list[dict], balances: dict | None = None) -> dict:
    """Check archived per-drop LE-07/08 transfer and LE-14 cumulative dose arithmetic."""
    required = ("E_IB", "E_IF", "collect_frac", "R", "T_geom", "T_spectral", "T_gas")
    rows = []
    missing = 0
    for pulse in pulses:
        flags = pulse.get("quality_flags", {})
        if flags and not bool(flags.get("fired", False)):
            continue
        source = pulse.get("euv_source", {})
        collector = pulse.get("collector_if", {})
        values = {"E_IB": source.get("E_IB", collector.get("E_IB"))}
        values.update({key: collector.get(key) for key in required if key != "E_IB"})
        if any(value is None for value in values.values()):
            missing += 1
            continue
        try:
            numeric = {key: float(value) for key, value in values.items()}
        except (TypeError, ValueError):
            missing += 1
            continue
        expected = (numeric["E_IB"] * numeric["collect_frac"] * numeric["R"]
                    * numeric["T_geom"] * numeric["T_spectral"] * numeric["T_gas"])
        actual = numeric["E_IF"]
        residual = actual - expected
        tolerance = max(1e-15, abs(actual) * 1e-10)
        rows.append({
            "drop_id": int(pulse["drop_id"]),
            "E_IB_J": numeric["E_IB"],
            "E_IF_archived_J": actual,
            "E_IF_reconstructed_J": expected,
            "residual_J": residual,
            "tolerance_J": tolerance,
            "status": "consistent_with_archived_transfer_equation" if abs(residual) <= tolerance else "inconsistent_with_archived_transfer_equation",
        })
    checked = len(rows)
    failed = sum(row["status"] != "consistent_with_archived_transfer_equation" for row in rows)
    result = {
        "status": ("not_assessable_no_complete_records" if checked == 0 else
                   "inconsistent" if failed else "consistent_with_archived_transfer_equation"),
        "checked_drop_count": checked,
        "missing_transfer_data_count": missing,
        "inconsistent_drop_count": failed,
        "max_abs_residual_J": max((abs(row["residual_J"]) for row in rows), default=None),
        "drop_results": rows,
        "basis": "E_IF = E_IB * collect_frac * R * T_geom * T_spectral * T_gas",
        "interpretation": "archive/model-interface arithmetic consistency only; not independent optical-physics validation",
    }
    dose = (balances or {}).get("energy_balance", {}).get("if_dose_delivered_J")
    complete_if = [row["E_IF_archived_J"] for row in rows]
    if dose is not None and checked and missing == 0:
        reconstructed_dose = sum(complete_if)
        dose_residual = float(dose) - reconstructed_dose
        dose_tolerance = max(1e-12, abs(float(dose)) * 1e-10)
        result["le14_dose_accumulation"] = {
            "status": "consistent_with_archived_drop_sum" if abs(dose_residual) <= dose_tolerance else "inconsistent_with_archived_drop_sum",
            "dose_delivered_J": float(dose),
            "sum_archived_E_IF_J": reconstructed_dose,
            "residual_J": dose_residual,
            "tolerance_J": dose_tolerance,
            "basis": "LE-14 dose accumulator equals sum of LE-08 per-drop E_IF",
        }
    else:
        result["le14_dose_accumulation"] = {
            "status": "not_assessable_missing_dose_or_complete_drop_records",
            "dose_delivered_J": float(dose) if dose is not None else None,
            "complete_drop_count": checked,
            "missing_transfer_data_count": missing,
        }
    return result


def read_replay(root: str | Path, run_id: str, time_s: float | None = None) -> dict:
    archive = _run_file(root, run_id)
    with h5py.File(archive, "r") as f:
        metadata = {
            key: _decode(value)
            for key, value in (dict(f["run_metadata"].attrs).items()
                               if "run_metadata" in f else [])
        }
        slow_t = np.asarray(f["time/slow"], dtype=float) if "time/slow" in f else np.asarray([])
        end = float(slow_t[-1]) if len(slow_t) else float(metadata.get("t_end_s", 0.0))
        cursor = end if time_s is None else min(max(float(time_s), 0.0), end)
        slow_index = int(np.searchsorted(slow_t, cursor, side="right") - 1) if len(slow_t) else -1
        signals = {}
        signal_history = {}
        if "devices/slow" in f:
            group = f["devices/slow"]
            for name, dataset in group.items():
                unit = SIGNAL_SPEC.get(name, {}).get("unit")
                values = np.asarray(dataset, dtype=float)
                quality_path = f"devices/slow_quality/{name}"
                usable_path = f"devices/slow_usable/{name}"
                qualities = (np.asarray(f[quality_path], dtype=np.uint16)
                             if quality_path in f else None)
                usability = (np.asarray(f[usable_path], dtype=bool)
                             if usable_path in f else None)
                count = min(len(values), slow_index + 1)
                signal_history[name] = [
                    {
                        "time_s": float(slow_t[i]),
                        "value": float(values[i]),
                        "unit": unit,
                        "quality": int(qualities[i]) if qualities is not None and i < len(qualities) else None,
                        "usable": bool(usability[i]) if usability is not None and i < len(usability) else None,
                    }
                    for i in range(count)
                ]
                if len(dataset) > slow_index >= 0:
                    signals[name] = {
                        "value": _decode(dataset[slow_index]),
                        "time_s": float(slow_t[slow_index]),
                        "unit": unit,
                        "quality": int(qualities[slow_index]) if qualities is not None and slow_index < len(qualities) else None,
                        "usable": bool(usability[slow_index]) if usability is not None and slow_index < len(usability) else None,
                    }
        events = []
        if "time/events" in f:
            for row in f["time/events"]:
                event_time = float(row["t_ns"]) / 1e9
                if event_time <= cursor:
                    events.append({
                        "time_s": event_time,
                        "sequence": int(row["seq"]),
                        "drop_id": int(row["drop_id"]),
                        "kind": _decode(row["kind"]),
                    })
        pulses = []
        all_pulses = []
        if "pulses" in f:
            for drop_id in f["pulses"]:
                g = f["pulses"][drop_id]
                record = {"drop_id": int(drop_id)}
                for section in g:
                    record[section] = {}
                    for key, ds in g[section].items():
                        value = _decode(np.asarray(ds))
                        record[section][key] = value
                all_pulses.append(record)
                if record.get("droplet_state", {}).get("t_spawn", 0) <= cursor:
                    pulses.append(record)
        alarms = []
        if "alarms" in f:
            for row in f["alarms"]:
                alarm_time = float(row["time_s"])
                if alarm_time <= cursor:
                    alarms.append({
                        "time_s": alarm_time,
                        "le_id": _decode(row["le_id"]),
                        "severity": int(row["severity"]),
                        "code": _decode(row["code"]),
                        "drop_id": int(row["drop_id"]),
                    })
        balances = {}
        for name in ("energy_balance", "mass_balance"):
            if name in f:
                ds = f[name]
                names = _decode(ds.attrs.get("names", []))
                values = np.asarray(ds, dtype=float).tolist()
                balances[name] = dict(zip(names, values))
        balance_checks = audit_archived_balances(balances)
        cross_stage_checks = {
            "le07_to_le08_optical_energy": audit_if_energy_transfer(all_pulses, balances)
        }
        return {
            "run_id": run_id,
            "cross_stage_checks": cross_stage_checks,
            "metadata": metadata,
            "balance_checks": balance_checks,
            "cursor_time_s": cursor,
            "end_time_s": end,
            "progress": cursor / end if end > 0 else 1.0,
            "slow_sample_index": slow_index,
            "signals": signals,
            "signal_history": signal_history,
            "events": events,
            "pulses": pulses,
            "alarms": alarms,
            "balances": balances,
        }



def read_drop_chain(root: str | Path, run_id: str, drop_id: int) -> dict:
    """Read one archived DROP_ID through the native LPP process-chain sections."""
    archive = _run_file(root, run_id)
    if isinstance(drop_id, bool) or int(drop_id) < 0:
        raise ValueError("drop_id must be a non-negative integer")
    with h5py.File(archive, "r") as f:
        path = f"pulses/{int(drop_id)}"
        if path not in f:
            raise KeyError(f"DROP_ID {drop_id} not found")
        group = f[path]
        sections = {}
        for section in group:
            fields = {}
            node = group[section]
            for key, value in node.items():
                fields[key] = _decode(np.asarray(value))
            fields.update({key: _decode(value) for key, value in node.attrs.items()})
            sections[section] = fields

        spawn = sections.get("droplet_state", {}).get("t_spawn")
        event_rows = []
        if "time/events" in f:
            for row in f["time/events"]:
                if int(row["drop_id"]) == int(drop_id):
                    event_rows.append({
                        "time_s": float(row["t_ns"]) / 1e9,
                        "sequence": int(row["seq"]),
                        "kind": _decode(row["kind"]),
                    })
        alarms = []
        if "alarms" in f:
            for row in f["alarms"]:
                if int(row["drop_id"]) == int(drop_id):
                    alarms.append({
                        "time_s": float(row["time_s"]),
                        "le_id": _decode(row["le_id"]),
                        "severity": int(row["severity"]),
                        "code": _decode(row["code"]),
                    })

        stages = [
            {"stage": "液滴生成与状态", "le_id": "LE-01", "section": "droplet_state"},
            {"stage": "液滴测量", "le_id": "LE-02", "section": "droplet_metrology"},
            {"stage": "预脉冲作用", "le_id": "LE-03", "section": "pre_pulse"},
            {"stage": "靶状态", "le_id": "LE-06", "section": "target_state"},
            {"stage": "主脉冲作用", "le_id": "LE-04", "section": "main_pulse"},
            {"stage": "等离子体与EUV辐射", "le_id": "LE-07", "section": "euv_source"},
            {"stage": "收集与中间焦点", "le_id": "LE-08", "section": "collector_if"},
            {"stage": "EUV计量", "le_id": "LE-11", "section": "measurements"},
            {"stage": "液滴质量标记", "le_id": "LE-01", "section": "quality_flags"},
        ]
        chain = []
        for item in stages:
            data = sections.get(item["section"], {})
            chain.append({
                "stage": item["stage"], "le_id": item["le_id"],
                "section": item["section"], "available": bool(data),
                "data": data,
            })
        metadata = {
            key: _decode(value)
            for key, value in (dict(f["run_metadata"].attrs).items()
                               if "run_metadata" in f else [])
        }
        return {
            "run_id": run_id, "drop_id": int(drop_id),
            "t_spawn": _decode(spawn), "metadata": metadata,
            "chain": chain, "events": event_rows, "alarms": alarms,
            "interpretation": "archived_per_drop_record",
            "limitations": [
                "仅展示 HDF5 已归档的逐滴字段和事件，不补造缺失环节数据",
                "该记录按仿真调度链归档，不代表所有设备均有独立的逐滴物理模型",
            ],
        }

_CHAIN_SECTIONS = [
    ("液滴生成与状态", "LE-01", "droplet_state"),
    ("液滴测量", "LE-02", "droplet_metrology"),
    ("预脉冲作用", "LE-03", "pre_pulse"),
    ("靶状态", "LE-06", "target_state"),
    ("主脉冲作用", "LE-04", "main_pulse"),
    ("等离子体与EUV辐射", "LE-07", "euv_source"),
    ("收集与中间焦点", "LE-08", "collector_if"),
    ("EUV计量", "LE-11", "measurements"),
    ("液滴质量标记", "LE-01", "quality_flags"),
]


def compare_drop_chain_archives(
    baseline_archive: str | Path,
    fault_archive: str | Path,
    drop_id: int,
    tolerance: float = 1e-12,
) -> dict:
    """Compare one DROP_ID's archived process-chain fields across two HDF5 runs.

    Only fields present in both archives are compared. This is descriptive
    propagation evidence, not a causal attribution or acceptance verdict.
    """
    if isinstance(drop_id, bool) or int(drop_id) < 0:
        raise ValueError("drop_id must be a non-negative integer")

    def load(path):
        with h5py.File(path, "r") as f:
            key = f"pulses/{int(drop_id)}"
            if key not in f:
                raise KeyError(f"DROP_ID {drop_id} not found")
            sections = {}
            for section in f[key]:
                node = f[key][section]
                fields = {name: _decode(np.asarray(value)) for name, value in node.items()}
                fields.update({name: _decode(value) for name, value in node.attrs.items()})
                sections[section] = fields
            spawn = sections.get("droplet_state", {}).get("t_spawn")
            return sections, spawn

    baseline, baseline_spawn = load(baseline_archive)
    fault, fault_spawn = load(fault_archive)
    stages = []
    first_difference = None
    for label, le_id, section in _CHAIN_SECTIONS:
        bfields, ffields = baseline.get(section, {}), fault.get(section, {})
        fields = []
        for name in sorted(set(bfields) & set(ffields)):
            bv, fv = bfields[name], ffields[name]
            comparable = (
                isinstance(bv, (int, float)) and not isinstance(bv, bool)
                and isinstance(fv, (int, float)) and not isinstance(fv, bool)
                and math.isfinite(float(bv)) and math.isfinite(float(fv))
            )
            if comparable:
                delta = float(fv) - float(bv)
                changed = abs(delta) > tolerance
                fields.append({
                    "field": name, "baseline": float(bv), "fault": float(fv),
                    "delta": delta, "changed": changed,
                })
                if changed and first_difference is None:
                    first_difference = {"stage": label, "le_id": le_id, "field": name}
            elif bv != fv:
                fields.append({"field": name, "baseline": bv, "fault": fv,
                               "delta": None, "changed": True, "comparable": False})
                if first_difference is None:
                    first_difference = {"stage": label, "le_id": le_id, "field": name}
        stages.append({
            "stage": label, "le_id": le_id, "section": section,
            "available_baseline": bool(bfields), "available_fault": bool(ffields),
            "fields": fields,
            "status": "comparable" if bfields and ffields else "missing_stage_data",
        })
    propagation_path = [
        {
            "order": index + 1,
            "stage": stage["stage"],
            "le_id": stage["le_id"],
            "status": stage["status"],
            "changed_fields": [field["field"] for field in stage["fields"] if field["changed"]],
            "evidence_type": "observed_archive_difference" if any(field["changed"] for field in stage["fields"]) else "no_observed_difference",
            "edge_semantics": "process_order_only_not_causality",
        }
        for index, stage in enumerate(stages)
    ]
    topology = {
        "semantics": "process_order_only_not_causality",
        "nodes": [
            {"id": stage["le_id"], "stage": stage["stage"],
             "status": stage["status"], "changed_fields": stage["changed_fields"]}
            for stage in propagation_path
        ],
        "edges": [
            {"from": propagation_path[index]["le_id"],
             "to": propagation_path[index + 1]["le_id"],
             "semantics": "process_order_only_not_causality"}
            for index in range(len(propagation_path) - 1)
        ],
    }
    return {
        "drop_id": int(drop_id),
        "baseline_t_spawn": baseline_spawn, "fault_t_spawn": fault_spawn,
        "stages": stages, "propagation_path": propagation_path,
        "topology": topology,
        "first_observed_difference": first_difference,
        "interpretation": "descriptive_propagation_evidence",
        "limitations": [
            "只比较两个HDF5中同一DROP_ID且同名的已归档字段",
            "首次观测差异不等同于因果起点，受模型耦合、采样和归档字段范围限制",
            "缺失阶段不进行插值或推断",
        ],
    }



def read_paired_signal_history(
    baseline_archive: str | Path,
    fault_archive: str | Path,
    signal_name: str,
    fault_windows: list[dict] | None = None,
) -> dict:
    """Read actual slow-signal histories and summarize fault-relative windows."""
    if signal_name not in SIGNAL_SPEC:
        raise ValueError(f"unknown signal: {signal_name}")

    def read_one(path):
        with h5py.File(path, "r") as f:
            if "time/slow" not in f or f"devices/slow/{signal_name}" not in f:
                return []
            times = np.asarray(f["time/slow"], dtype=float)
            values = np.asarray(f[f"devices/slow/{signal_name}"], dtype=float)
            quality_path = f"devices/slow_quality/{signal_name}"
            usable_path = f"devices/slow_usable/{signal_name}"
            qualities = (np.asarray(f[quality_path], dtype=np.uint16)
                         if quality_path in f else None)
            usability = (np.asarray(f[usable_path], dtype=bool)
                         if usable_path in f else None)
            count = min(len(times), len(values))
            return [
                {
                    "time_s": float(times[i]),
                    "value": float(values[i]),
                    "quality": int(qualities[i]) if qualities is not None and i < len(qualities) else None,
                    "usable": bool(usability[i]) if usability is not None and i < len(usability) else None,
                }
                for i in range(count) if math.isfinite(float(values[i]))
            ]

    baseline = read_one(baseline_archive)
    fault = read_one(fault_archive)

    def summarize(samples):
        included_samples = [item for item in samples if item.get("usable") is not False]
        values = np.asarray([item["value"] for item in included_samples], dtype=float)
        excluded = sum(item.get("usable") is False for item in samples)
        verified_usable = sum(item.get("usable") is True for item in included_samples)
        unknown_quality = sum(item.get("usable") is None for item in included_samples)
        quality_completeness = (
            "complete" if unknown_quality == 0 else
            "unknown" if verified_usable == 0 else "partial"
        )
        if not len(values):
            return {"count": 0, "raw_count": len(samples),
                    "verified_usable_count": 0, "unknown_quality_count": 0,
                    "excluded_unusable_count": excluded,
                    "quality_completeness": "complete",
                    "mean": None, "median": None, "min": None, "max": None,
                    "std": None, "first_time_s": None, "last_time_s": None}
        return {
            "count": int(len(values)),
            "raw_count": len(samples),
            "verified_usable_count": int(verified_usable),
            "unknown_quality_count": int(unknown_quality),
            "excluded_unusable_count": int(excluded),
            "quality_completeness": quality_completeness,
            "mean": float(np.mean(values)),
            "median": float(np.median(values)),
            "min": float(np.min(values)),
            "max": float(np.max(values)),
            "std": float(np.std(values, ddof=1)) if len(values) > 1 else None,
            "first_time_s": included_samples[0]["time_s"],
            "last_time_s": included_samples[-1]["time_s"],
        }
    def summarize_window(samples, start_s, end_s):
        selected = [item for item in samples
                    if (start_s is None or item["time_s"] >= start_s)
                    and (end_s is None or item["time_s"] < end_s)]
        summary = summarize(selected)
        summary["window_start_s"] = start_s
        summary["window_end_s"] = end_s
        summary["status"] = "available" if summary["count"] >= 2 else "sparse" if summary["count"] else "no_usable_samples" if summary["raw_count"] else "no_samples"
        return summary

    window_results = []
    for window in fault_windows or []:
        start_s, end_s = float(window["start_s"]), float(window["end_s"])
        baseline_windows = {
            "before": summarize_window(baseline, None, start_s),
            "during": summarize_window(baseline, start_s, end_s),
            "after": summarize_window(baseline, end_s, None),
        }
        fault_phase_windows = {
            "before": summarize_window(fault, None, start_s),
            "during": summarize_window(fault, start_s, end_s),
            "after": summarize_window(fault, end_s, None),
        }
        baseline_after = baseline_windows["after"]["median"]
        fault_after = fault_phase_windows["after"]["median"]
        recovery_delta = fault_after - baseline_after if fault_after is not None and baseline_after is not None else None
        recovery_relative = recovery_delta / abs(baseline_after) if recovery_delta is not None and abs(baseline_after) > 1e-15 else None
        window_results.append({
            "le_id": window["le_id"],
            "fault_code": window["fault_code"],
            "start_s": start_s,
            "end_s": end_s,
            "baseline": baseline_windows,
            "fault": fault_phase_windows,
            "recovery": {
                "baseline_after_median": baseline_after,
                "fault_after_median": fault_after,
                "absolute_deviation": recovery_delta,
                "relative_deviation": recovery_relative,
                "status": "insufficient_data" if recovery_delta is None else "not_classified_no_recovery_tolerance",
                "recovery_time_s": None,
                "note": "未登记该信号的恢复容差与持续时间判据，仅报告故障后相对基线偏差，不判定恢复成功。",
            },
        })
    return {
        "signal": signal_name,
        "unit": SIGNAL_SPEC[signal_name].get("unit", "-"),
        "baseline": baseline,
        "fault": fault,
        "baseline_summary": summarize(baseline),
        "fault_summary": summarize(fault),
        "fault_windows": window_results,
        "alignment": "native_sample_times_no_interpolation",
        "interpretation": "descriptive_time_series_comparison",
        "limitations": [
            "仅返回两份HDF5中实际保存的slow信号样本",
            "基线和故障曲线保留各自采样时间，不插值、不强行对齐",
            "不同随机轨迹的时间序列差异不单独证明因果关系",
        ],
    }



def summarize_multiseed_recovery(seed_results: list[dict]) -> dict:
    """Aggregate post-fault deviations across seeds; never infer recovery success."""
    import statistics

    keys = sorted({
        (window["le_id"], window["fault_code"])
        for result in seed_results for window in result.get("fault_windows", [])
    })
    summaries = []
    for le_id, fault_code in keys:
        rows = []
        for result in seed_results:
            window = next((item for item in result.get("fault_windows", [])
                           if item["le_id"] == le_id and item["fault_code"] == fault_code), None)
            recovery = (window or {}).get("recovery", {})
            rows.append({
                "seed": int(result["seed"]),
                "absolute_deviation": recovery.get("absolute_deviation"),
                "relative_deviation": recovery.get("relative_deviation"),
                "status": recovery.get("status") or result.get("status", "no_window"),
                "fault_after_count": (window or {}).get("fault", {}).get("after", {}).get("count", 0),
                "baseline_after_count": (window or {}).get("baseline", {}).get("after", {}).get("count", 0),
            })
        absolute = [float(row["absolute_deviation"]) for row in rows
                    if row["absolute_deviation"] is not None and math.isfinite(float(row["absolute_deviation"]))]
        relative = [float(row["relative_deviation"]) for row in rows
                    if row["relative_deviation"] is not None and math.isfinite(float(row["relative_deviation"]))]
        def stats(values):
            return {
                "count": len(values),
                "mean": statistics.fmean(values) if values else None,
                "median": float(np.median(values)) if values else None,
                "min": min(values) if values else None,
                "max": max(values) if values else None,
                "std": statistics.stdev(values) if len(values) > 1 else None,
            }
        summaries.append({
            "le_id": le_id,
            "fault_code": fault_code,
            "seed_count": len(seed_results),
            "available_seed_count": sum(row["absolute_deviation"] is not None for row in rows),
            "classified_recovery_count": 0,
            "absolute_deviation": stats(absolute),
            "relative_deviation": stats(relative),
            "seed_results": rows,
            "status": "descriptive_only_no_recovery_tolerance",
        })
    return {
        "seed_count": len(seed_results),
        "summaries": summaries,
        "interpretation": "multi_seed_descriptive_recovery_deviation",
        "limitations": [
            "跨随机种子只汇总故障后相对基线的描述性偏差",
            "未登记信号级恢复容差与持续时间判据，不计算恢复成功率或恢复时间",
            "缺失归档或样本不足的 Seed 保留在逐 Seed 结果中，不补零",
            "各 Seed 的统计不构成时间对齐的逐点配对推断",
        ],
    }
