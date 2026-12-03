#!/usr/bin/env python3
"""Generate an auditable 12-scenario fault-evidence coverage matrix."""
from __future__ import annotations
import argparse
import ast
import csv
import importlib.util
import json
from pathlib import Path
import sys

def load_repository_package(root: Path) -> None:
    spec = importlib.util.spec_from_file_location(
        "euv_sim", root / "__init__.py",
        submodule_search_locations=[str(root)],
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load EUV package from {root}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["euv_sim"] = module
    spec.loader.exec_module(module)

def discover_scenario_tests(root: Path) -> dict[str, list[str]]:
    """Find pytest functions that explicitly reference each scenario ID."""
    found: dict[str, list[str]] = {f"SCN-{i:03d}": [] for i in range(1, 13)}
    for path in sorted((root / "tests").glob("test_*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or not node.name.startswith("test_"):
                continue
            literals = {item.value for item in ast.walk(node)
                        if isinstance(item, ast.Constant) and isinstance(item.value, str)}
            haystack = node.name + " " + " ".join(literals)
            for index in range(1, 13):
                scenario = f"SCN-{index:03d}"
                compact = f"SCN{index:03d}"
                if scenario in haystack or compact in haystack:
                    found[scenario].append(
                        f"{path.relative_to(root).as_posix()}::{node.name}"
                    )
    return {key: sorted(set(value)) for key, value in found.items()}


def build_matrix() -> list[dict]:
    from euv_sim.workbench.catalog import list_scenarios, list_signals
    signals = {item["name"] for item in list_signals()}
    scenarios = {item["name"]: item for item in list_scenarios()}
    test_refs = discover_scenario_tests(Path(__file__).resolve().parents[1])
    rows = []
    for index in range(1, 13):
        name = f"SCN-{index:03d}"
        scenario = scenarios.get(name)
        if scenario is None:
            rows.append({"scenario": name, "registered": False, "evidence_status": "missing_scenario"})
            continue
        faults = scenario.get("faults", [])
        checks = scenario.get("effect_checks", [])
        injected = {(item["le_id"], item["code"]) for item in faults}
        mapped = {(item["le_id"], item["fault_code"]) for item in checks}
        missing_signals = sorted({signal for check in checks for signal in check.get("signals", []) if signal not in signals})
        review = any(check.get("review_required", False) for check in checks)
        conditional = any(check.get("conditional", False) for check in checks)
        mapping_complete = injected == mapped
        if not faults and scenario.get("has_acceptance"):
            status = "native_acceptance_predicate_present"
        elif not mapping_complete:
            status = "fault_evidence_mapping_incomplete"
        elif missing_signals:
            status = "evidence_signal_not_in_catalog"
        elif review:
            status = "manual_physics_review_required"
        elif conditional:
            status = "conditional_observability_review_required"
        elif checks:
            status = "evidence_map_present_not_physical_validation"
        else:
            status = "no_effect_evidence_map"
        rows.append({
            "scenario": name, "registered": True,
            "description": scenario.get("description", ""),
            "fault_count": len(faults),
            "faults": faults,
            "regression_tests": test_refs.get(name, []),
            "regression_test_count": len(test_refs.get(name, [])),
            "regression_test_status": (
                "test_references_present_not_execution_proof"
                if test_refs.get(name) else "no_scenario_specific_test_reference"
            ),
            "effect_check_count": len(checks),
            "mapped_faults": mapping_complete,
            "missing_signals": missing_signals,
            "has_acceptance_predicate": bool(scenario.get("has_acceptance")),
            "review_required": review, "conditional": conditional,
            "evidence_status": status,
            "checks": checks,
            "interpretation": "登记/证据映射不等于仿真运行通过或物理效应已验证",
        })
    return rows

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/scenario-evidence"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    out = args.output_dir if args.output_dir.is_absolute() else root / args.output_dir
    out.mkdir(parents=True, exist_ok=True)
    load_repository_package(root)
    rows = build_matrix()
    (out / "scenario-evidence-matrix.json").write_text(
        json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    fields = ["scenario", "registered", "fault_count", "effect_check_count",
              "mapped_faults", "regression_test_count", "regression_test_status",
              "has_acceptance_predicate", "review_required", "conditional",
              "missing_signals", "evidence_status"]
    with (out / "scenario-evidence-matrix.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({**row,
                             "missing_signals": ";".join(row.get("missing_signals", [])),
                             "regression_test_count": row.get("regression_test_count", 0)})
    print(f"Scenario evidence matrix: {out}")
    for row in rows:
        print(f"{row['scenario']}: {row['evidence_status']}")
    return 0 if all(row.get("registered") and row.get("evidence_status") not in {"missing_scenario", "fault_evidence_mapping_incomplete", "evidence_signal_not_in_catalog", "no_effect_evidence_map"} for row in rows) else 1

if __name__ == "__main__":
    raise SystemExit(main())
