"""Source-grounded fault-effect evidence map tests."""
from euv_sim.workbench.catalog import list_scenarios, list_signals


def test_each_fault_scenario_has_effect_evidence_and_catalogued_signals():
    scenarios = {item["name"]: item for item in list_scenarios()}
    signals = {item["name"] for item in list_signals()}
    assert set(scenarios) >= {f"SCN-{i:03d}" for i in range(1, 13)}
    for index in range(3, 13):
        scenario = scenarios[f"SCN-{index:03d}"]
        assert scenario["effect_checks"], scenario["name"]
        injected = {(fault["le_id"], fault["code"]) for fault in scenario["faults"]}
        mapped = {(check["le_id"], check["fault_code"])
                  for check in scenario["effect_checks"]}
        assert injected == mapped, scenario["name"]
        for check in scenario["effect_checks"]:
            assert check["mechanism"]
            assert check["evidence"]
            assert check["limitation"]
            assert check["signals"]
            assert set(check["signals"]) <= signals


def test_known_fault_effect_limitations_are_not_hidden():
    scenarios = {item["name"]: item for item in list_scenarios()}
    scn007 = scenarios["SCN-007"]["effect_checks"][0]
    assert "复用DMG-F03" in scn007["mechanism"]
    assert "等价性需单独审查" in scn007["limitation"]
    assert scn007["review_required"] is True

    scn012_metrology = scenarios["SCN-012"]["effect_checks"][1]
    assert scn012_metrology["conditional"] is True
    assert "无独立可观测效应" in scn012_metrology["limitation"]
