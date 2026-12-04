# euv_sim — EUV LPP 光源系统级联合仿真

`euv_sim` 是**锡滴 LPP（Laser-Produced Plasma）EUV 光源的系统级联合仿真数字样机（L1 digital prototype）**，采用契约优先（contract-first）实现，遵循接口契约 `EUV-SRC-SIM-ICD-001` (V1.0)。

版本：`0.1.0`

## 目标

在统一的时间、单位、坐标与数据契约下，让 **14 个逻辑设备（LE-01 .. LE-14）** 联合运行，覆盖：

- 逐滴事件链：液滴生成 → 测量 → 预脉冲 → 靶整形 → 主脉冲 → 等离子体辐射 → 收集 → 计量 → 剂量闭环
- 慢过程：真空 / 热 / 污染
- 控制与安全逻辑
- 场景库与故障注入

## 设计路线

采用 **路线 A（Python 原生契约联合仿真）**：

- 每个 LE 是一个 Python 模块，由主控调度器（Scheduler）驱动
- 信号契约通过 ICD 层强校验（单位 / 方向 / 有效域 / 质量标志）
- HDF5 归档（`h5py`，遵循手册附录 C 结构）
- pytest 单元 / 接口 / 回归 / 闭合测试
- 契约层与 FMI 3.0.2 语义同构，FMU 封装作为后续可选出口（本期不做）

> FMI 版本语义目标为 `3.0.2`，但本期以原生 Python 执行（Route A），不导出 `.fmu`。

## 保真度策略

按手册 L0–L3 分级：

- **本期实现：全部 14 个 LE 的 L1 模型**（ODE / 响应面 / 随机过程 / 状态机），保留守恒与主要动态
- **预留替换接口**：LE-06（靶流体力学）与 LE-07（等离子体辐射）的接口可换入 L2 降阶 PDE / 代理模型，接口契约保持不变
- **明确不做**：L3 高保真（辐射流体、物理光学）、真实设备 V&V、功能安全认证

## 仓库结构

```text
.
├── sim.py                  # 构建与运行联合仿真、HDF5 归档（Route A 入口）
├── __init__.py             # 版本 / ICD 文档号 / FMI 语义目标
├── core/                   # 仿真内核
│   ├── base.py             # Context / 运行时上下文
│   ├── contract.py         # ICD 契约层（信号名/单位/方向/有效域校验）
│   ├── signals.py          # Bus / 信号总线
│   ├── units.py            # 统一 SI 单位
│   ├── scheduler.py        # 事件驱动多速率主控调度
│   ├── random_env.py       # 相关随机过程（AR2 / 随机游走 / 协方差注入）
│   └── archiver.py         # HDF5 归档（逐滴 /pulses/<DROP_ID>）
├── devices/                # 14 个逻辑设备实现
│   ├── le01_droplet_generator.py .. le14_if_load.py
│   ├── signals_catalog.py  # 信号目录
│   └── common.py
├── config/                 # 默认参数与随机过程配方
├── scenarios/              # 场景库（SCN-001 .. SCN-012）
├── tools/                  # 工具脚本
└── paper/                  # 可行性评估、IEEE 评审与论文草稿
```

## 环境依赖

建议用独立虚拟环境（Python 3.12 或 3.13）：

| 依赖 | 用途 |
|------|------|
| numpy / scipy | 数值积分、ODE、随机过程 |
| h5py | HDF5 归档 |
| pyyaml | 配方 / 参数集 / 随机过程配置 |
| pydantic v2 | ICD 契约强校验 |
| matplotlib | 结果可视化 |
| pytest | 测试 |

```bash
python -m venv .venv
.venv\Scripts\activate      # Windows
python -m pip install -e .
```

## 快速开始

```bash
euv-sim --list-scenarios
euv-sim --scenario SCN-002 --out runs/scn002.h5
```

生成冷启动和剂量工况的归档后，可在同一个浏览器页面切换查看。

```bash
euv-sim --scenario SCN-001 --out runs/scn001.h5
euv-sim-view runs/scn001.h5 runs/scn002.h5
```

打开终端显示的本机地址。「跳到关键时刻」可定位光源状态或中间焦点能量设定变化。拖动游标、逐帧或点击压力曲线可定位原始慢采样帧。点击脉冲曲线或输入锡滴编号可查看对应的归档事件，设备状态取该时刻及之前最近的慢采样帧。没有触发主脉冲的锡滴可定位到生成时刻。能量收支使用此归档的全程汇总量。

慢采样以宏步结束时刻归档，最后一帧对应配置的结束时刻。如果最后一个宏步不足完整步长，连续模型和环境随机过程均只推进剩余时长。剂量设定在进入相应宏步时生效，该步结束的采样记录生效后的设定值。

导出文件位于 HDF5 同目录，子目录以本次输出文件命名。绘图前安装 `python -m pip install -e ".[plots]"`。

```python
from euv_sim.sim import build_sim, run
from euv_sim.scenarios import SCN001

bundle = build_sim(t_end=3.0, dt_macro=0.05, seed=0,
                   out_h5="run.h5", scenario_name="SCN-001")
run(bundle)
```

或加载并运行一个场景（可选执行其验收断言）：

```python
from euv_sim.sim import run_scenario
from euv_sim.scenarios import SCN002

run_scenario(SCN002, out_h5="scn002.h5", check=True)
```

## 关键技术点

- **事件驱动多速率调度**：宏步长推进慢模型 + 事件队列激活 Clock 分区；事件迭代上限 8 次，超限置数值故障位（手册附录 B BIT3）
- **直接馈通 / 代数环**：强耦合环在事件迭代内闭合或一拍延迟
- **相关随机性**：每次运行记录种子与配方哈希，保证可复现
- **能量 / 质量 / 时间闭合自检**：逐滴与批次两级账本，作为回归测试硬断言

## 文档

详细可行性评估见 `paper/feasibility_assessment_v0.1.md`；IEEE 评审与响应见 `paper/review_ieee_round*.md`、`paper/response_round*.md`、`paper/euv_diagnostic_paper.md`。

## License

见仓库内 LICENSE（如有）；未指定前保留所有权利。
