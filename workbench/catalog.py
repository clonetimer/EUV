"""Stable, framework-independent catalogs for the EUV workbench.

This module exposes existing simulation metadata without importing a web
framework or changing the native simulation entry points.
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any, Dict

from ..config.defaults import default_params
from ..devices import DEVICE_CLASSES
from ..devices.signals_catalog import _SPEC as SIGNAL_SPEC
from ..scenarios import REGISTRY
from .fault_effects import get_fault_effects


_DEVICE_LABELS = {
    "LE-01": "锡滴发生器", "LE-02": "液滴测量", "LE-03": "预脉冲激光",
    "LE-04": "主脉冲激光", "LE-05": "光束传输", "LE-06": "靶流体整形",
    "LE-07": "等离子体与EUV辐射", "LE-08": "收集镜与中间焦点",
    "LE-09": "碎屑缓解", "LE-10": "真空与热管理",
    "LE-11": "EUV计量", "LE-12": "系统控制器",
    "LE-13": "安全联锁", "LE-14": "中间焦点负载",
}

# Only units verified from the parameter definitions/model usage are listed.
# Unknown units remain None and must be shown as "未声明" in the UI.
_PARAMETER_UNITS = {
    ("LE-01", "T_res0_K"): "K", ("LE-01", "T_res_sp_K"): "K",
    ("LE-01", "p_feed0_Pa"): "Pa", ("LE-01", "p_feed_sp_Pa"): "Pa",
    ("LE-01", "f_drop_sp_Hz"): "Hz", ("LE-01", "d_droplet_nom_m"): "m",
    ("LE-01", "v_droplet_nom_ms"): "m/s",
    ("LE-03", "E_pp_sp_J"): "J", ("LE-04", "E_mp_sp_J"): "J",
    ("LE-10", "p_start_Pa"): "Pa", ("LE-10", "p_ready_Pa"): "Pa",
    ("LE-12", "E_if_sp_J"): "J", ("LE-12", "E_mp_sp0_J"): "J",
    ("LE-12", "E_pp_sp_J"): "J",
}


def _humanize(key: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", key).replace("_", " ")


def list_devices() -> list[dict]:
    """Return the 14 logical devices in execution/architecture order."""
    return [
        {"le_id": cls.le_id, "name": _DEVICE_LABELS.get(cls.le_id, cls.name),
         "model_name": cls.name, "fidelity": getattr(cls, "default_fidelity", "L1")}
        for cls in DEVICE_CLASSES
    ]


def list_scenarios() -> list[dict]:
    """Return registered scenarios; only scenarios with predicates claim acceptance."""
    result = []
    for name, scenario in sorted(REGISTRY.items()):
        is_fault = bool(scenario.faults)
        result.append({
            "name": name,
            "description": scenario.description,
            "category": "fault" if is_fault else "baseline",
            "t_end_s": float(scenario.t_end),
            "dt_macro_s": float(scenario.dt_macro),
            "seed": int(scenario.seed),
            "faults": [
                {"le_id": f.le_id, "code": f.code, "t_start_s": f.t_start,
                 "t_end_s": f.t_end, "params": copy.deepcopy(f.params)}
                for f in scenario.faults
            ],
            "has_acceptance": scenario.accept is not None,
            "effect_checks": get_fault_effects(name),
        })
    return result


def list_parameters() -> list[dict]:
    """Expose parameter defaults without inventing missing units or ranges."""
    params = default_params()
    result = []
    for le_id, values in params.items():
        for key, value in values.items():
            validity = None
            result.append({
                "path": f"{le_id}.{key}",
                "le_id": le_id,
                "device_name": _DEVICE_LABELS.get(le_id, le_id),
                "key": key,
                "label": _humanize(key),
                "default": copy.deepcopy(value),
                "unit": _PARAMETER_UNITS.get((le_id, key)),
                "validity": validity,
                "description": "",
                "editable": isinstance(value, (int, float)) and not isinstance(value, bool),
            })
    return result


def list_signals() -> list[dict]:
    """Return signal definitions, preserving unit/update/domain semantics."""
    result = []
    for name, spec in sorted(SIGNAL_SPEC.items()):
        validity = spec.get("validity")
        result.append({
            "name": name,
            "unit": spec.get("unit", "-"),
            "frame": spec.get("frame"),
            "update": getattr(spec.get("update"), "value", spec.get("update")),
            "rate_hz": spec.get("rate_hz"),
            "validity": {
                "lo": getattr(validity, "lo", None),
                "hi": getattr(validity, "hi", None),
            },
            "description": spec.get("doc", ""),
        })
    return result


def validate_parameter_overrides(overrides: Dict[str, Dict[str, Any]]) -> dict:
    """Validate a partial parameter tree against known keys and value types.

    The core currently declares validity domains for ICD signals, not for every
    configuration parameter. This validator therefore rejects unknown paths,
    non-finite numbers and type changes, but does not invent physical limits.
    """
    if not isinstance(overrides, dict):
        raise ValueError("参数覆盖必须是按 LE 分组的对象")
    defaults = default_params()
    cleaned: dict = {}
    for le_id, block in overrides.items():
        if le_id not in defaults:
            raise ValueError(f"未知逻辑设备: {le_id}")
        if not isinstance(block, dict):
            raise ValueError(f"{le_id} 参数必须是对象")
        for key, value in block.items():
            if key not in defaults[le_id]:
                raise ValueError(f"未知参数: {le_id}.{key}")
            default = defaults[le_id][key]
            if isinstance(default, bool):
                if not isinstance(value, bool):
                    raise ValueError(f"{le_id}.{key} 必须为布尔值")
            elif isinstance(default, (int, float)):
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ValueError(f"{le_id}.{key} 必须为数值")
                if not math.isfinite(float(value)):
                    raise ValueError(f"{le_id}.{key} 必须为有限数值")
            elif not isinstance(value, type(default)):
                raise ValueError(f"{le_id}.{key} 类型不匹配")
            cleaned.setdefault(le_id, {})[key] = value
    return cleaned
