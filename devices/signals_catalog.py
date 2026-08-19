"""Canonical signal catalog — single source of truth for the ICD.

Every interface variable is declared once with its SI unit, coordinate frame,
update semantics and validity range. Devices obtain :class:`Port` objects from
this catalog, which guarantees that producers and consumers agree on units and
frames (manual chapter 5, global ICD). Naming follows appendix A.
"""
from __future__ import annotations

from typing import Dict, Optional

from ..core.signals import Direction, Port, Update
from ..core.units import Validity


def _v(lo=None, hi=None) -> Validity:
    return Validity(lo, hi)


# name -> dict(unit, frame, update, rate_hz, validity, doc)
_SPEC: Dict[str, dict] = {
    # ---- LE-01 droplet generator ----
    "DG_CMD_ENABLE":   dict(unit="-", update=Update.PERIODIC, rate_hz=5, doc="允许供滴"),
    "DG_P_FEED_SP":    dict(unit="Pa", update=Update.PERIODIC, rate_hz=5, doc="供给压力设定"),
    "DG_T_RES_SP":     dict(unit="K", update=Update.PERIODIC, rate_hz=1, doc="储液温度设定"),
    "DG_F_PZT_SP":     dict(unit="Hz", update=Update.PERIODIC, rate_hz=5, doc="压电扰动频率"),
    "VAC_P_CHAMBER":   dict(unit="Pa", update=Update.PERIODIC, rate_hz=10, doc="源室压力边界"),
    "DG_DROP_DIAM":    dict(unit="m", frame="ZE", update=Update.EVENT, doc="液滴直径"),
    "DG_DROP_POS":     dict(unit="m", frame="ZE", update=Update.EVENT, doc="生成点坐标"),
    "DG_DROP_VEL":     dict(unit="m/s", frame="ZE", update=Update.EVENT, doc="初速度"),
    "DG_DROP_TEMP":    dict(unit="K", update=Update.EVENT, doc="液滴温度"),
    "DG_HEALTH":       dict(unit="-", update=Update.PERIODIC, rate_hz=1, validity=_v(0, 1), doc="喷嘴健康度"),

    # ---- LE-02 droplet measurement ----
    "MEAS_DROP_POS":   dict(unit="m", frame="ZE", update=Update.EVENT, doc="估计位置"),
    "MEAS_DROP_VEL":   dict(unit="m/s", frame="ZE", update=Update.EVENT, doc="估计速度"),
    "MEAS_DROP_DIAM":  dict(unit="m", update=Update.EVENT, doc="直径估计"),
    "PRED_T_ZE":       dict(unit="ns", update=Update.EVENT, doc="预计到达作用区时间"),
    "PRED_SIGMA_T":    dict(unit="s", update=Update.EVENT, doc="到时标准差"),
    "MEAS_DROP_QUALITY": dict(unit="-", update=Update.EVENT, validity=_v(0, 1), doc="测量质量"),

    # ---- LE-03 prepulse laser ----
    "PP_ENERGY_SP":    dict(unit="J", update=Update.EVENT, validity=_v(0, None), doc="预脉冲能量设定"),
    "PP_ENERGY_ACT":   dict(unit="J", update=Update.EVENT, validity=_v(0, None), doc="预脉冲实际能量"),
    "PP_TARGET_IRR":   dict(unit="W/m^2", frame="ZE", update=Update.EVENT, doc="预脉冲靶面峰值辐照度"),
    "PP_SPOT_POS":     dict(unit="m", frame="ZE", update=Update.EVENT, doc="预脉冲焦斑位置"),
    "PP_FAULT":        dict(unit="-", update=Update.EVENT, doc="预脉冲故障字"),

    # ---- LE-04 main pulse laser ----
    "MP_ENERGY_SP":    dict(unit="J", update=Update.EVENT, validity=_v(0, None), doc="主脉冲能量设定"),
    "MP_ENERGY_ACT":   dict(unit="J", update=Update.EVENT, validity=_v(0, None), doc="主脉冲实际能量"),
    "MP_BACKREFLECT":  dict(unit="J", update=Update.EVENT, validity=_v(0, None), doc="回光能量"),
    "MP_HEALTH":       dict(unit="-", update=Update.PERIODIC, rate_hz=1, validity=_v(0, 1), doc="主激光健康度"),

    # ---- LE-05 beam transport ----
    "TARGET_IRRADIANCE": dict(unit="W/m^2", frame="ZE", update=Update.EVENT, doc="主脉冲靶面峰值辐照度"),
    "FOCUS_POS":       dict(unit="m", frame="ZE", update=Update.EVENT, doc="焦点坐标"),
    "PATH_TRANSMISSION": dict(unit="-", update=Update.EVENT, validity=_v(0, 1), doc="传输效率"),
    "WAVEFRONT_RMS":   dict(unit="m", update=Update.PERIODIC, rate_hz=1, doc="波前RMS"),

    # ---- LE-06 preformed target ----
    "TARGET_RADIUS":   dict(unit="m", update=Update.EVENT, validity=_v(0, None), doc="等效半径"),
    "TARGET_THICKNESS": dict(unit="m", update=Update.EVENT, validity=_v(0, None), doc="中心厚度"),
    "TARGET_AREAL_DENS": dict(unit="kg/m^2", update=Update.EVENT, validity=_v(0, None), doc="平均面密度"),
    "TARGET_FRAGMENT": dict(unit="-", update=Update.EVENT, validity=_v(0, 1), doc="破碎质量分数"),
    "TARGET_HIT_OFFSET": dict(unit="m", update=Update.EVENT, doc="激光-靶偏心距"),

    # ---- LE-07 plasma & EUV ----
    "EUV_E_INBAND":    dict(unit="J", update=Update.EVENT, validity=_v(0, None), doc="带内EUV能量(2%带宽)"),
    "EUV_E_OUTBAND":   dict(unit="J", update=Update.EVENT, validity=_v(0, None), doc="带外辐射能量"),
    "EUV_CE":          dict(unit="-", update=Update.EVENT, validity=_v(0, 1), doc="带内转换效率"),
    "EUV_SOURCE_SIZE": dict(unit="m", update=Update.EVENT, validity=_v(0, None), doc="源尺寸FWHM"),
    "DEBRIS_MASS_ION": dict(unit="kg", update=Update.EVENT, validity=_v(0, None), doc="离子碎屑质量"),
    "DEBRIS_MASS_NEUT": dict(unit="kg", update=Update.EVENT, validity=_v(0, None), doc="中性/微滴碎屑质量"),
    "LASER_REFLECT":   dict(unit="J", update=Update.EVENT, validity=_v(0, None), doc="等离子体回光"),

    # ---- LE-08 collector & IF ----
    "IF_E_INBAND":     dict(unit="J", update=Update.EVENT, validity=_v(0, None), doc="IF带内能量"),
    "IF_POS":          dict(unit="m", frame="IF", update=Update.EVENT, doc="IF位置"),
    "IF_ETENDUE":      dict(unit="m^2.sr", update=Update.PERIODIC, rate_hz=1, validity=_v(0, None), doc="光学扩展量"),
    "COLL_R_REL":      dict(unit="-", update=Update.PERIODIC, rate_hz=0.1, validity=_v(0, 1), doc="相对反射率"),
    "COLL_LIFE_RUL":   dict(unit="s", update=Update.PERIODIC, rate_hz=0.01, validity=_v(0, None), doc="剩余寿命估计"),

    # ---- LE-09 debris mitigation ----
    "FLUX_TO_COLLECTOR": dict(unit="kg", update=Update.EVENT, validity=_v(0, None), doc="到镜面碎屑质量"),
    "FLUX_TO_IF":      dict(unit="kg", update=Update.EVENT, validity=_v(0, None), doc="到IF碎屑质量"),
    "TIN_CAPTURED":    dict(unit="kg", update=Update.PERIODIC, rate_hz=0.1, validity=_v(0, None), doc="累计捕集锡"),
    "CLEAN_EFF":       dict(unit="-", update=Update.PERIODIC, rate_hz=0.1, validity=_v(0, 1), doc="清洗效率"),
    "COLL_SN_THICK":   dict(unit="m", update=Update.PERIODIC, rate_hz=0.1, validity=_v(0, None), doc="收集镜锡沉积厚度"),

    # ---- LE-10 vacuum / gas / thermal ----
    "PRESSURE_ZONES":  dict(unit="Pa", update=Update.PERIODIC, rate_hz=10, validity=_v(0, None), doc="分区压力(源室)"),
    "GAS_COMPOSITION": dict(unit="mol/mol", update=Update.PERIODIC, rate_hz=1, doc="组分(H2占比)"),
    "EUV_GAS_TRANS":   dict(unit="-", update=Update.PERIODIC, rate_hz=1, validity=_v(0, 1), doc="气体EUV传输率"),
    "THERMAL_NODES":   dict(unit="K", update=Update.PERIODIC, rate_hz=1, doc="热节点温度"),
    "STRUCT_DRIFT":    dict(unit="m", update=Update.PERIODIC, rate_hz=1, doc="基准热漂移"),
    "VAC_READY":       dict(unit="-", update=Update.PERIODIC, rate_hz=1, doc="真空合格"),

    # ---- LE-11 metrology ----
    "MEAS_E_INBAND":   dict(unit="J", update=Update.EVENT, validity=_v(0, None), doc="带内能量测量"),
    "MEAS_UC":         dict(unit="-", update=Update.EVENT, validity=_v(0, None), doc="合成相对不确定度"),
    "MEAS_IF_QUALITY": dict(unit="-", update=Update.EVENT, doc="IF测量质量位码"),

    # ---- LE-12 controller ----
    "SOURCE_STATE":    dict(unit="-", update=Update.EVENT, doc="系统状态机枚举"),
    "SOURCE_HEALTH":   dict(unit="-", update=Update.PERIODIC, rate_hz=1, validity=_v(0, 1), doc="综合健康度"),
    "E_IF_SETPOINT":   dict(unit="J", update=Update.EVENT, validity=_v(0, None), doc="IF带内能量设定"),

    # ---- LE-13 safety ----
    "PERMIT_LASER":    dict(unit="-", update=Update.EVENT, doc="激光许可"),
    "INTERLOCK_WORD":  dict(unit="-", update=Update.EVENT, doc="联锁位码"),

    # ---- LE-14 IF load ----
    "SOURCE_READY":    dict(unit="-", update=Update.EVENT, doc="源就绪"),
    "DOSE_DELIVERED":  dict(unit="J", update=Update.EVENT, validity=_v(0, None), doc="累计交付IF剂量"),
}


def P(name: str, direction: Direction) -> Port:
    """Build a Port for *name* in the given direction from the catalog."""
    spec = _SPEC[name]
    return Port(
        name=name,
        direction=direction,
        unit=spec["unit"],
        frame=spec.get("frame"),
        update=spec.get("update", Update.PERIODIC),
        rate_hz=spec.get("rate_hz"),
        validity=spec.get("validity") or Validity(),
        doc=spec.get("doc", ""),
    )


def IN(name: str) -> Port:
    return P(name, Direction.IN)


def OUT(name: str) -> Port:
    return P(name, Direction.OUT)
