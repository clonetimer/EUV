"""Regression tests for the static 12-scenario evidence coverage matrix."""
from scripts.audit_scenario_evidence import build_matrix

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
