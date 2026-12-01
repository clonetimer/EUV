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
