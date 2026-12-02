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
        "stage-collector", "stage-metrology", "stage-vacuum",
        "scenarioFaults", "historyList", "loadHistory", "replayPanel", "replaySlider",
        "replayPlay", "replayPause", "replayEnd", "replayTimeline",
        "experimentScenario", "experimentMode", "experimentSeeds", "experimentExecution",
        "startExperiment", "experimentStatus", "experimentResults",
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
    block = re.search(r'const signalMap=\{([\s\S]*?)\};', html)
    assert block, "signalMap not found in workbench page"
    mapped = set(re.findall(r'"([A-Z][A-Z0-9_]+)"', block.group(1)))
    available = {item["name"] for item in list_signals()}
    assert mapped
    assert mapped <= available, f"unknown signal names: {sorted(mapped - available)}"



def test_workbench_exposes_fault_injection_window_visualization():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "renderFaultPlan" in html
    assert "activeInjectionDevices" in html
    assert "注入窗口内" in html
    assert 'data-injection' in html



def test_workbench_fault_plan_renders_mechanism_evidence_and_limitations():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "effect_checks" in html
    assert "check.mechanism" in html
    assert "check.signals" in html
    assert "check.evidence" in html
    assert "check.limitation" in html



def test_workbench_exposes_fault_experiment_runner_and_drop_pair_viewer():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    for token in ("startExperiment", "dropPairSelect", "paired_delta_median",
                  "跨随机种子汇总", "导出实验 JSON", "/api/experiments"):
        assert token in html


def test_workbench_replay_exposes_drop_id_chain_selector_and_stage_view():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert 'id="replayDropSelect"' in html
    assert 'id="dropChainView"' in html
    assert "/drops/" in html
    assert "loadDropChain" in html


def test_drop_pair_viewer_keeps_fault_code_and_values_separate():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "fault_code:row.fault_code" in html
    assert "baseline_value:p.baseline" in html
    assert "fault_value:p.fault" in html
    assert "p.fault_code" in html
    assert "p.baseline_value" in html
    assert "p.fault_value" in html


def test_fault_experiment_viewer_exposes_per_drop_propagation_comparison():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "loadDropPropagation" in html
    assert "/drops/" in html and "/compare" in html
    assert "首次观测差异" in html
    assert "基线—故障工艺链差异" in html


def test_drop_pair_selection_triggers_archived_baseline_fault_chain_comparison():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "loadDropPropagation(seed,Number(id))" in html
    assert "/api/experiments/" in html
    assert "first_observed_difference" in html


def test_fault_propagation_view_labels_process_order_and_multi_drop_distribution():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "工艺顺序上的观测证据路径（非因果结论）" in html
    assert "paired_delta_mean" in html
    assert "paired_delta_stdev" in html
    assert "changed_fraction" in html


def test_experiment_report_export_includes_reproducibility_and_limitations():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "导出实验报告 Markdown" in html
    assert "随机种子" in html
    assert "Baseline median" in html
    assert "DROP_ID 配对和工艺顺序差异不单独证明因果关系" in html
    assert "result.limitations" in html


def test_workbench_exposes_native_icd_system_topology_panel():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert 'id="loadSystemTopology"' in html
    assert 'id="systemTopology"' in html
    assert 'api("/api/topology"+(runId?' in html
    assert "原生 ICD 拓扑" in html


def test_system_topology_panel_uses_current_run_and_renders_runtime_state():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert '?run_id=' in html
    assert "node.runtime" in html
    assert "fault_injection" in html
    assert "alarm" in html



def test_topology_runtime_overlay_refreshes_during_active_run_and_shows_signal_coverage():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "lastTopologyRefresh" in html
    assert "observed_signal_count" in html
    assert "interface_signal_count" in html
    assert "usable_signal_count" in html
    assert "telemetry_missing" in html


def test_topology_cards_render_per_device_signal_values_and_quality():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "rt.observed_signals" in html
    assert "sample.value" in html
    assert "sample.quality" in html
    assert "telemetry_degraded" in html



def test_device_detail_exposes_signal_metadata_quality_and_history_trends():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    for token in ("qualityLabels", "currentSignalHistory", "meta?.description",
                  "meta.validity", "sample.quality", "drawChart(canvas.id",
                  "暂无历史曲线样本"):
        assert token in html


def test_device_trend_view_supports_selectable_time_windows():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert 'id="deviceTrendWindow"' in html
    assert "最近 10 s" in html
    assert "最近 30 s" in html
    assert "最近 60 s" in html
    assert "全部历史" in html
    assert "deviceTrendWindow>0?allHistory.filter" in html


def test_device_detail_uses_complete_icd_signal_inventory():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "deviceInterfaceSignals[d[0]]" in html
    assert "new Set" in html
    assert "loadSystemTopology()" in html



def test_device_trends_support_multi_signal_overlay_and_alarm_time_markers():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "多信号归一化叠加比较" in html
    assert "selectedDeviceTrendSignals" in html
    assert "drawDeviceMultiTrend" in html
    assert "alarmMarkers" in html
    assert 'a.le_id===d[0]' in html
    assert "currentRunAlarms=s.alarms||[]" in html



def test_alarm_list_supports_device_trend_navigation_and_related_fault_scenario_lookup():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "定位报警时刻与设备趋势" in html
    assert "预配置关联故障实验" in html
    assert "selectEquipment(a.le_id" in html
    assert "f.le_id===a.le_id" in html
    assert "暂无登记的关联故障场景；未选择无关场景。" in html


def test_multi_signal_overlay_is_present_and_uses_actual_history():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "多信号归一化叠加比较" in html
    assert "selectedDeviceTrendSignals" in html
    assert "drawDeviceMultiTrend" in html
    assert "currentSignalHistory[name]" in html
    assert "min-max" in html



def test_alarm_navigation_expands_history_and_selects_device_signal():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "定位报警时刻与设备趋势" in html
    assert "deviceTrendWindow=0" in html
    assert "selectedDeviceTrendSignals.add(candidate)" in html
    assert "currentRunAlarms" in html


def test_alarm_fault_shortcut_preconfigures_only_same_device_evidence_signals():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "预配置关联故障实验" in html
    assert "s.faults||[]).some(f=>f.le_id===a.le_id)" in html
    assert "scenario.effect_checks" in html
    assert "check?.signals||[]" in html
    assert "未选择无关场景" in html



def test_selected_alarm_timestamp_is_highlighted_on_single_and_overlay_trends():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "selectedAlarmTime" in html
    assert "Math.abs(marker.time_s-selectedAlarmTime)" in html
    assert "Math.abs(a.time_s-selectedAlarmTime)" in html
    assert 'inspect.textContent="定位报警时刻与设备趋势"' in html


def test_system_topology_exports_device_health_and_alarm_snapshot_report():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "导出设备健康摘要 Markdown" in html
    assert "EUV 设备健康与遥测摘要" in html
    assert "当前运行报警" in html
    assert "不代表长期健康诊断或真实设备状态" in html
    assert "degraded_signal_count" in html



def test_experiment_results_offer_same_device_baseline_fault_signal_comparison():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "设备信号：正常基线 / 故障工况并排对照" in html
    assert 'id="pairedSignalSeed"' in html
    assert 'id="pairedSignalDevice"' in html
    assert 'id="pairedSignalName"' in html
    assert 'id="pairedSignalCanvas"' in html
    assert "loadPairedSignalComparison" in html
    assert "正常基线" in html
    assert "故障工况" in html
    assert "不插值、不强行对齐" in html
    assert "loadSystemTopology();" in html



def test_paired_signal_comparison_refreshes_when_seed_device_or_signal_changes():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "seedSelect.onchange" in html
    assert "deviceSelect.onchange" in html
    assert "signalSelect.onchange" in html
    assert "基线缺失" in html
    assert "故障侧缺失" in html


def test_paired_signal_comparison_displays_descriptive_statistics():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "data.baseline_summary" in html
    assert "data.fault_summary" in html
    assert "标准差" in html
    assert "pairedSignalStats" in html


def test_paired_signal_view_displays_fault_relative_before_during_after_windows():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "故障前" in html
    assert "故障期间" in html
    assert "故障后" in html
    assert "data.fault_windows" in html
    assert "样本不足" in html


def test_paired_signal_api_checks_seed_membership_and_fault_spec_window():
    server = (Path(__file__).parents[1] / "workbench" / "server.py").read_text(encoding="utf-8")
    assert "seed not in allowed_seeds" in server
    assert "fault.t_start" in server and "fault.t_end" in server
    assert "fault_windows" in server


def test_paired_signal_view_displays_post_fault_recovery_deviation_without_verdict():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "故障后相对基线偏差" in html
    assert "未登记恢复容差" in html
    assert "item.absolute_deviation" in html
    assert "item.relative_deviation" in html



def test_multiseed_recovery_summary_action_is_available_in_experiment_results():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "汇总多随机种子故障后偏差" in html
    assert "/recovery/" in html
    assert "multiSeedRecovery" in html
    assert "不作恢复成功判定" in html


def test_multiseed_recovery_api_uses_completed_task_seed_archives_and_faultspec():
    server = (Path(__file__).parents[1] / "workbench" / "server.py").read_text(encoding="utf-8")
    assert '"/recovery/" in path' in server
    assert 'manifest.get("status") != "completed"' in server
    assert 'result.get("seeds")' in server
    assert 'fault.t_start' in server and 'fault.t_end' in server
    assert "summarize_multiseed_recovery(seed_results)" in server



def test_multiseed_recovery_ui_reports_available_denominator_and_relative_deviation():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "item.available_seed_count" in html
    assert "item.relative_deviation.mean" in html
    assert "item.status" in html
    assert "Seed "+'"+item.seed+"："+item.status' in html


def test_scenario_cards_surface_explicit_physics_review_required_flag():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "check.review_required" in html
    assert "需先审查故障物理语义" in html

def test_device_trends_filter_unusable_samples_and_use_native_time_axis():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "x.usable!==false" in html
    assert ".sort((a,b)=>a.time_s-b.time_s)" in html
    assert "质量不可用样本：" in html
    assert "旧版归档" in html
    assert "if(p.usable===false){drawing=false;return}" in html

def test_paired_experiment_viewer_displays_quality_completeness_and_sample_counts():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "quality_completeness" in html
    assert "verified_usable_count" in html
    assert "unknown_quality_count" in html
    assert "excluded_unusable_count" in html
    assert "质量元数据未知" in html

def test_replay_displays_run_level_energy_and_mass_balance_audit():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "replayBalances" in html
    assert "renderReplayBalances" in html
    assert "能量分配" in html
    assert "锡质量收支" in html
    assert "不等同于独立光学物理验证" in html

def test_replay_exposes_le07_to_le08_per_drop_transfer_audit():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "le07_to_le08_optical_energy" in html
    assert "LE-07 → LE-08 逐滴能量传递" in html
    assert "缺失" in html
    assert "不等同于独立光学物理验证" in html

def test_replay_shows_tin_fate_and_le14_dose_reconciliation():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "tin_fate_accounting" in html
    assert "已触发锡质量去向" in html
    assert "le14_dose_accumulation" in html
    assert "LE-14 累计剂量" in html

def test_topology_runtime_displays_unknown_quality_separately():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "unknown_quality_signal_count" in html
    assert "质量未知" in html
    assert "telemetry_quality_unknown" in html

def test_device_topology_card_and_health_export_show_port_connectivity_gaps():
    page = Path(__file__).parents[1] / "workbench" / "static" / "index.html"
    html = page.read_text(encoding="utf-8")
    assert "unconnected_input_signals" in html
    assert "unconsumed_output_signals" in html
    assert "未连接输入" in html
    assert "无下游输出" in html
    assert "已连接输入/输出" in html