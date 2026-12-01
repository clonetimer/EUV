"""Static contract checks for the interactive workbench page."""
import re
from pathlib import Path

from euv_sim.workbench.catalog import list_signals


def test_workbench_page_contains_required_equipment_and_realtime_controls():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    required_ids = {
        "fastMode", "realtimeMode", "modeNote", "euvVisual", "equipmentList",
        "equipmentDetail", "chartEnergy", "chartPressure", "timeline",
        "stage-droplet", "stage-prepulse", "stage-mainpulse", "stage-plasma",
        "stage-collector", "stage-metrology", "stage-vacuum",\n        "historyList", "loadHistory", "replayPanel", "replaySlider",\n        "replayPlay", "replayPause", "replayEnd", "replayTimeline",
    }
    ids = re.findall(r'\bid="([^"]+)"', html)
    assert required_ids.issubset(set(ids))
    duplicates = sorted({item for item in ids if ids.count(item) > 1})
    assert not duplicates, f"duplicate HTML ids: {duplicates}"
    for index in range(1, 15):
        assert f'"LE-{index:02d}"' in html


def test_workbench_equipment_signal_map_only_references_catalog_signals():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    block = re.search(r'const signalMap=\{(.*?)\n\};', html, re.S)
    assert block, "signalMap not found in workbench page"
    mapped = set(re.findall(r'"([A-Z][A-Z0-9_]+)"', block.group(1)))
    available = {item["name"] for item in list_signals()}
    assert mapped
    assert mapped <= available, f"unknown signal names: {sorted(mapped - available)}"
