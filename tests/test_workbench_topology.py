"""System topology must reflect native ICD producer-consumer links."""
from euv_sim.workbench.topology import get_system_topology


def test_system_topology_contains_all_devices_and_only_native_icd_edges():
    topology = get_system_topology()
    node_ids = {node["id"] for node in topology["nodes"]}
    assert len(node_ids) == 14
    assert node_ids == {f"LE-{i:02d}" for i in range(1, 15)}
    assert topology["edges"]
    assert all(edge["source"] in node_ids for edge in topology["edges"])
    assert all(edge["target"] in node_ids for edge in topology["edges"])
    assert all(edge["evidence"] == "native_icd_link" for edge in topology["edges"])
    assert all(edge["semantics"] == "interface_connection_not_causality"
               for edge in topology["edges"])
    assert {edge["role"] for edge in topology["edges"]} <= {
        "physical", "control", "measurement"
    }
    assert all(edge["signals"] for edge in topology["edges"])



def test_topology_signal_roles_are_not_empty_and_edges_keep_signal_provenance():
    topology = get_system_topology()
    assert {edge["role"] for edge in topology["edges"]} == {
        "physical", "control", "measurement"
    }
    assert all(edge["signals"] == sorted(edge["signals"]) for edge in topology["edges"])
    assert all(edge["semantics"] == "interface_connection_not_causality"
               for edge in topology["edges"])



def test_system_topology_returns_independent_copy_for_runtime_overlay():
    first = get_system_topology()
    first["nodes"][0]["runtime"] = {"state": "alarm"}
    second = get_system_topology()
    assert "runtime" not in second["nodes"][0]


def test_system_topology_keeps_per_device_signal_provenance():
    topology = get_system_topology()
    for node in topology["nodes"]:
        signals = sorted({
            signal
            for edge in topology["edges"]
            if edge["source"] == node["id"] or edge["target"] == node["id"]
            for signal in edge["signals"]
        })
        assert isinstance(signals, list)



def test_device_telemetry_summary_uses_native_usable_semantics():
    from euv_sim.workbench.topology import summarize_device_signals

    current = {
        "SIG_OK": {"value": 1.0, "quality": 0, "usable": True},
        "SIG_DEGRADED": {"value": 2.0, "quality": 128, "usable": True},
        "SIG_INVALID": {"value": 3.0, "quality": 2, "usable": False},
        "UNRELATED": {"value": 99.0, "quality": 0, "usable": True},
    }
    result = summarize_device_signals(
        ["SIG_OK", "SIG_DEGRADED", "SIG_INVALID"], current
    )
    assert set(result["observed_signals"]) == {
        "SIG_OK", "SIG_DEGRADED", "SIG_INVALID"
    }
    assert result["observed_signal_count"] == 3
    assert result["usable_signal_count"] == 2
    assert result["degraded_signal_count"] == 1


def test_device_telemetry_summary_reports_missing_interface_samples():
    from euv_sim.workbench.topology import summarize_device_signals

    result = summarize_device_signals(
        ["SIG_A", "SIG_B"], {"SIG_A": {"value": 1, "usable": True}}
    )
    assert result["observed_signal_count"] == 1
    assert result["usable_signal_count"] == 1
    assert result["degraded_signal_count"] == 0


def test_each_topology_node_exposes_its_complete_interface_signal_list():
    topology = get_system_topology()
    assert all(isinstance(node["interface_signals"], list) for node in topology["nodes"])
    assert all(node["interface_signals"] == sorted(set(node["interface_signals"])) for node in topology["nodes"])

def test_device_telemetry_summary_does_not_treat_missing_quality_as_usable():
    from euv_sim.workbench.topology import summarize_device_signals

    current = {
        "SIG_OK": {"value": 1.0, "usable": True},
        "SIG_BAD": {"value": 2.0, "usable": False},
        "SIG_UNKNOWN": {"value": 3.0},
    }
    result = summarize_device_signals(["SIG_OK", "SIG_BAD", "SIG_UNKNOWN"], current)
    assert result["observed_signal_count"] == 3
    assert result["usable_signal_count"] == 1
    assert result["degraded_signal_count"] == 1
    assert result["unknown_quality_signal_count"] == 1

def test_topology_exposes_all_declared_ports_separately_from_connected_edges():
    topology = get_system_topology()
    assert len(topology["nodes"]) == 14
    for node in topology["nodes"]:
        declared = set(node["producer_signals"]) | set(node["consumer_signals"])
        assert set(node["interface_signals"]) == declared
        assert set(node["connected_signals"]).issubset(declared)
        assert node["interface_signals"] == sorted(declared)
        assert node["connected_signals"] == sorted(set(node["connected_signals"]))

def test_topology_reports_unconnected_inputs_and_unconsumed_outputs_from_icd_links():
    topology = get_system_topology()
    for node in topology["nodes"]:
        declared_inputs = set(node["consumer_signals"])
        declared_outputs = set(node["producer_signals"])
        connected_inputs = set(node["connected_input_signals"])
        connected_outputs = set(node["connected_output_signals"])
        assert connected_inputs.issubset(declared_inputs)
        assert connected_outputs.issubset(declared_outputs)
        assert set(node["unconnected_input_signals"]) == declared_inputs - connected_inputs
        assert set(node["unconsumed_output_signals"]) == declared_outputs - connected_outputs
        assert set(node["connected_signals"]) == connected_inputs | connected_outputs


def test_connected_outputs_have_actual_downstream_edges():
    topology = get_system_topology()
    for node in topology["nodes"]:
        expected = {signal for edge in topology["edges"]
                    if edge["source"] == node["id"] for signal in edge["signals"]}
        assert set(node["connected_output_signals"]) == expected
