from .base import Scenario, apply_warm_start
from .scn001_cold_start import SCN001
from .scn002_steady_dose import SCN002
from . import fault_library

REGISTRY = {SCN001.name: SCN001, SCN002.name: SCN002}
for sc in fault_library.ALL:
    REGISTRY[sc.name] = sc


def get(name: str) -> Scenario:
    if name not in REGISTRY:
        raise KeyError(f"unknown scenario '{name}'; available: {sorted(REGISTRY)}")
    return REGISTRY[name]


__all__ = ["Scenario", "apply_warm_start", "SCN001", "SCN002",
           "fault_library", "REGISTRY", "get"]
