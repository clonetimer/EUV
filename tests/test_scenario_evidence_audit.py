"""Regression tests for the static 12-scenario evidence coverage matrix."""
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parents[1]
build_matrix = run_path(str(ROOT / "scripts" / "audit_scenario_evidence.py"))["build_matrix"]

def test_all_twelve_scenarios_have_traceable_registration_and_fault_mapping():
    rows = build_matrix()
    assert len(rows) == 12
    assert all(row["registered"] for row in rows)
    assert all(row.get("mapped_faults", True) for row in rows)
    assert all(not row.get("missing_signals") for row in rows)

def test_baseline_scenarios_retain_native_acceptance_and_fault_limits_are_visible():
    rows = {row["scenario"]: row for row in build_matrix()}
    assert rows["SCN-001"]["evidence_status"] == "native_acceptance_predicate_present"
    assert rows["SCN-002"]["evidence_status"] == "native_acceptance_predicate_present"
    assert rows["SCN-007"]["evidence_status"] == "manual_physics_review_required"
    assert rows["SCN-012"]["evidence_status"] == "conditional_observability_review_required"
    assert "不等于仿真运行通过" in rows["SCN-007"]["interpretation"]


def test_each_scenario_row_links_to_regression_tests_without_claiming_execution():
    rows = {row["scenario"]: row for row in build_matrix()}
    for index in range(1, 13):
        row = rows[f"SCN-{index:03d}"]
        assert row["regression_test_count"] > 0, row["scenario"]
        assert row["regression_test_status"] == "test_references_present_not_execution_proof"
        assert all("::test_" in ref for ref in row["regression_tests"])
