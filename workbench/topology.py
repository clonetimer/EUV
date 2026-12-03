"""System topology derived from the native ICD wiring.

Edges are interface connections from ICD Link records, not inferred causal
relationships. Categories describe signal role only.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from functools import lru_cache

from ..config.defaults import default_params
from ..devices import DEVICE_CLASSES
from ..sim import build_sim
from .catalog import _DEVICE_LABELS


def _signal_role(signal: str, producer: str, consumers: list[str]) -> str:
    name = signal.upper()
    if (name.startswith(("MEAS_", "PRED_", "QUALITY_"))
            or "QUALITY" in name):
        return "measurement"
    if (name.endswith(("_CMD", "_SP", "_PERMIT"))
            or name in {"SOURCE_READY", "PERMIT_LASER", "INTERLOCK_WORD"}
            or producer in {"LE-12", "LE-13"}
            or any(le in {"LE-12", "LE-13"} for le in consumers)):
        return "control"
    return "physical"


def get_system_topology() -> dict:
    """Return a fresh copy of cached ICD topology to safely add runtime overlays."""
    return deepcopy(_cached_system_topology())


@lru_cache(maxsize=1)
def _cached_system_topology() -> dict:
    """Build static topology once from ICD-validated native links."""
    bundle = build_sim(
        t_end=0.02, dt_macro=0.02, seed=0,
        params=default_params(), out_h5=None,
        scenario_name="topology-introspection",
    )
    devices_by_id = {device.le_id: device for device in bundle.devices}
    nodes = []
    for cls in DEVICE_CLASSES:
        device = devices_by_id[cls.le_id]
        ports = device.ports()
        producer_signals = sorted(port.name for port in ports if port.direction.value == "out")
        consumer_signals = sorted(port.name for port in ports if port.direction.value == "in")
        nodes.append({
            "id": cls.le_id,
            "name": _DEVICE_LABELS.get(cls.le_id, cls.name),
            "model_name": cls.name,
            "fidelity": getattr(cls, "default_fidelity", "L1"),
            "producer_signals": producer_signals,
            "consumer_signals": consumer_signals,
            "interface_signals": sorted(set(producer_signals) | set(consumer_signals)),
        })
    grouped: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for link in bundle.links:
        for consumer in link.consumers:
            role = _signal_role(link.signal, link.producer, [consumer])
            grouped[(link.producer, consumer, role)].append(link.signal)
    edges = [
        {
            "id": f"{source}:{target}:{role}",
            "source": source,
            "target": target,
            "role": role,
            "signals": sorted(signals),
            "evidence": "native_icd_link",
            "semantics": "interface_connection_not_causality",
        }
        for (source, target, role), signals in sorted(grouped.items())
    ]
    for node in nodes:
        le_id = node["id"]
        connected_outputs = {
            link.signal for link in bundle.links if link.producer == le_id and link.consumers
        }
        connected_inputs = {
            link.signal for link in bundle.links if le_id in link.consumers
        }
        node["connected_output_signals"] = sorted(connected_outputs)
        node["connected_input_signals"] = sorted(connected_inputs)
        node["unconsumed_output_signals"] = sorted(
            set(node["producer_signals"]) - connected_outputs
        )
        node["unconnected_input_signals"] = sorted(
            set(node["consumer_signals"]) - connected_inputs
        )
        node["connected_signals"] = sorted(connected_outputs | connected_inputs)
    return {
        "nodes": nodes,
        "edges": edges,
        "semantics": "native_icd_interface_topology",
        "limitations": [
            "连线来自原生 ICD producer/consumer 契约，不表示因果关系或物理空间位置",
            "信号角色是按接口名称和端点职责分类；不替代设备机理审查",
            "仅展示已声明并通过 ICD validate 的连接",
        ],
    }



def summarize_device_signals(interface_signals: list[str], current_signals: dict) -> dict:
    """Summarize only the current samples belonging to one device's ICD ports."""
    observed = {
        name: current_signals[name]
        for name in interface_signals if name in current_signals
    }
    usable_count = sum(1 for sample in observed.values() if sample.get("usable") is True)
    degraded_count = sum(1 for sample in observed.values() if sample.get("usable") is False)
    unknown_quality_count = sum(
        1 for sample in observed.values()
        if sample.get("usable") is None
    )
    return {
        "observed_signals": observed,
        "observed_signal_count": len(observed),
        "usable_signal_count": usable_count,
        "degraded_signal_count": degraded_count,
        "unknown_quality_signal_count": unknown_quality_count,
    }
