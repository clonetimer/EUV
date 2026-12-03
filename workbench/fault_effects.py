"""Source-grounded observability guide for registered fault scenarios.

This is an evidence map, not an acceptance oracle. It lists the native
signals/state evidence that should be inspected for each injected fault.
No scenario is marked as physically validated by this metadata alone.
"""
from __future__ import annotations


FAULT_EFFECTS = {
    "SCN-003": {
        "checks": [{
            "le_id": "LE-01", "fault_code": "DG-F04",
            "mechanism": "压力纹波增益提高，液滴直径/速度随纹波变化",
            "signals": ["DG_DROP_DIAM", "DG_DROP_VEL"],
            "evidence": "比较注入窗口与注入前液滴直径、速度离散度；进一步观察CE响应",
            "limitation": "液滴量是逐滴事件数据，不能仅凭慢变量趋势图判定",
        }],
    },
    "SCN-004": {
        "checks": [{
            "le_id": "LE-03", "fault_code": "PP-F02",
            "mechanism": "预脉冲提取效率降为标称值的50%",
            "signals": ["PP_ENERGY_ACT", "PP_FAULT", "EUV_CE"],
            "evidence": "比较预脉冲实际能量及后续CE/源尺寸变化",
            "limitation": "必须按DROP_ID关联预脉冲与对应主脉冲结果",
        }],
    },
    "SCN-005": {
        "checks": [{
            "le_id": "LE-07", "fault_code": "PL-F01",
            "mechanism": "烧穿故障使CE乘以0.5",
            "signals": ["EUV_CE", "EUV_E_INBAND"],
            "evidence": "比较相同输入能量附近的CE与带内EUV能量",
            "limitation": "需按逐滴事件配对，排除输入能量及靶状态差异",
        }],
    },
    "SCN-006": {
        "checks": [{
            "le_id": "LE-09", "fault_code": "DMG-F03",
            "mechanism": "清洗蚀刻速率降至10%，清洗效率降至20%",
            "signals": ["CLEAN_EFF", "COLL_SN_THICK", "COLL_R_REL", "COLL_LIFE_RUL"],
            "evidence": "检查清洗效率下降、锡沉积厚度增长/下降变慢及反射率/RUL响应",
            "limitation": "沉积厚度趋势需考虑初始厚度与其他沉积通量",
        }],
    },
    "SCN-007": {
        "checks": [{
            "le_id": "LE-09", "fault_code": "DMG-F03",
            "mechanism": "当前场景复用DMG-F03，降低清洗蚀刻速率与清洗效率",
            "signals": ["CLEAN_EFF", "COLL_SN_THICK", "COLL_R_REL"],
            "evidence": "检查清洗效率及沉积/反射率趋势",
            "limitation": "场景描述为氢气流量下降，但实现为LE-09清洗故障；两者的物理等价性需单独审查",
            "review_required": True,
        }],
    },
    "SCN-008": {
        "checks": [{
            "le_id": "LE-10", "fault_code": "VT-F01",
            "mechanism": "有效抽速降低至原来的30%",
            "signals": ["VAC_P_CHAMBER", "PRESSURE_ZONES", "EUV_GAS_TRANS"],
            "evidence": "比较注入窗口前后的腔室压力及EUV气体透射率",
            "limitation": "响应受泵送状态、气体流量和压力工作点影响",
        }],
    },
    "SCN-009": {
        "checks": [{
            "le_id": "LE-12", "fault_code": "CTL-F01",
            "mechanism": "主脉冲触发时序错位，持续错位按控制逻辑触发TRIP",
            "signals": ["SOURCE_STATE", "SOURCE_HEALTH", "EUV_CE", "MP_ENERGY_ACT"],
            "evidence": "检查时序偏差、状态机是否进入FAULT/TRIP以及后续发光是否停止",
            "limitation": "需核实场景设定的trip计数门限与8秒运行窗口是否足以触发锁存",
        }],
    },
    "SCN-010": {
        "checks": [{
            "le_id": "LE-14", "fault_code": "ABORT",
            "mechanism": "负载撤回SOURCE_READY握手，控制器应停止发光",
            "signals": ["SOURCE_READY", "SOURCE_STATE", "DOSE_DELIVERED", "EUV_E_INBAND"],
            "evidence": "检查READY撤回、控制器状态转移及ABORT后是否仍有新主脉冲",
            "limitation": "累计剂量不会回退；应检查ABORT后的增量而非总剂量绝对值",
        }],
    },
    "SCN-011": {
        "checks": [{
            "le_id": "LE-11", "fault_code": "MET-F02",
            "mechanism": "计量滤光片污染使测量灵敏度降低20%",
            "signals": ["MEAS_E_INBAND", "MEAS_IF_QUALITY", "MEAS_UC"],
            "evidence": "同一DROP_ID下比较计量值与IF真实带内能量的比值及质量标志",
            "limitation": "必须比较MEAS_E_INBAND与IF_E_INBAND，不能只看测量值本身",
        }],
    },
    "SCN-012": {
        "checks": [
            {
                "le_id": "LE-10", "fault_code": "VT-F02",
                "mechanism": "额外放气/泄漏使outgassing负荷乘以20",
                "signals": ["VAC_P_CHAMBER", "PRESSURE_ZONES", "EUV_GAS_TRANS"],
                "evidence": "检查腔室压力与气体透射率响应",
                "limitation": "与MET-F01同时注入，需分别建立两个故障的独立证据",
            },
            {
                "le_id": "LE-11", "fault_code": "MET-F01",
                "mechanism": "探测器饱和逻辑将测量值限制在sat_J并标记SENSOR_INVALID",
                "signals": ["MEAS_E_INBAND", "MEAS_IF_QUALITY"],
                "evidence": "仅当无故障预测测量值超过sat_J时，才应观察到限幅及SENSOR_INVALID",
                "limitation": "项目论文说明MET-F01在当前仿真中无独立可观测效应；不得把该注入直接判为有效故障",
                "conditional": True,
            },
        ],
    },
}


def get_fault_effects(scenario_name: str) -> list[dict]:
    """Return a detached evidence map for a registered scenario."""
    import copy
    return copy.deepcopy(FAULT_EFFECTS.get(scenario_name, {}).get("checks", []))
