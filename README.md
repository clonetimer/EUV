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
pip install numpy scipy h5py pyyaml pydantic matplotlib pytest
```

## 快速开始

```python
from euv_sim.sim import build_sim, run
from euv_sim.scenarios import SCN_001

bundle = build_sim(t_end=3.0, dt_macro=0.05, seed=0,
                   out_h5="run.h5", scenario_name="SCN-001")
run(bundle)
```

或加载并运行一个场景（可选执行其验收断言）：

```python
from euv_sim.sim import run_scenario
from euv_sim.scenarios import SCN_002

run_scenario(SCN_002, out_h5="scn002.h5", check=True)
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


## 可视化仿真工作台（R1 开发中）

R1 在保留原生仿真 API 的基础上增加本地 Web 工作台与独立仿真进程。当前入口仅监听本机回环地址：

```bash
# 推荐以 Python 包名克隆（在目标工作目录的上一级执行）
git clone https://github.com/clonetimer/EUV.git euv_sim
cd euv_sim
python -m euv_sim.workbench.server
```

如果已经将仓库克隆为其他目录名，请将其父目录加入 `PYTHONPATH`，并确保该目录可作为 `euv_sim` 包导入。

浏览器打开 `http://127.0.0.1:8765`。默认运行输出写入当前工作目录的 `runs/<run_id>/result.h5`。可通过环境变量调整：

- `EUV_WORKBENCH_HOST`：默认 `127.0.0.1`，R1 不建议绑定公网地址。
- `EUV_WORKBENCH_PORT`：默认 `8765`。
- `EUV_WORKBENCH_RUNS`：默认 `runs`。

工作台通过独立 spawn 子进程执行仿真，主服务线程不会直接执行数值仿真。停止操作是宏步边界的协作式停止，不是硬实时中断。参数覆盖仅接受已有参数键、匹配的数据类型和有限数值；没有在模型中声明的参数单位/物理范围不会被界面臆造。

R1 当前是本机研发原型，尚未完成安全加固、认证、跨网络部署和真人验收；不要将其作为真实 EUV 设备控制界面。


### 实时仿真与设备数字样机（R1）

工作台提供两种运行模式：

- **快速仿真**：按可用计算速度执行，适合回归、场景验收和批量实验。
- **实时仿真（1×）**：Scheduler 按仿真时间与墙钟时间同步推进；例如仿真 10 s 约需 10 s 墙钟时间。停止请求在下一个宏步边界检查。

设备面板展示 LE-01～LE-14 的结构化图示与功能说明；中央示意图用逐滴、预脉冲、主脉冲、等离子体、收集等动画表达过程。实时动画由运行状态和 Scheduler 事件流驱动；没有真实信号采样的设备显示“未观测”。该 SVG 是 L1 数字样机的示意表达，不是设备实物照片、CAD 级几何模型或光学追迹可视化。


### 仿真历史与回放

工作台的“仿真历史与回放”区域会扫描 `EUV_WORKBENCH_RUNS/<run_id>/result.h5`，展示场景、执行模式、仿真时长和事件数量。打开某次运行后，可拖动时间轴或播放/暂停，按仿真时间重建已发生事件、逐滴归档、报警、慢变量信号和能量/质量账本。回放只读原始 HDF5 归档，不重新执行仿真，也不生成补造的采样点。若原始运行没有跟踪某个慢变量，该变量不会出现在回放中。


### 故障注入过程可视化

选择 SCN-003～SCN-012 时，工作台会显示该场景在原生仿真定义中登记的故障目标设备、故障代码、注入时间窗和参数。仿真运行期间，时间轴推进到相应窗口时，目标设备卡片与整机示意热点会高亮。此高亮只代表故障注入窗口已生效，不代表故障物理效果已经通过验收；各故障场景仍需独立的响应指标和 acceptance predicate。


### 故障效果证据

选择故障场景后，工作台不仅显示注入目标和时间窗，还显示每项故障的物理机理、建议观测信号、验证证据及解释限制。该信息用于指导实验分析，不代表系统已自动确认故障效果。

### 正常基线—故障对照实验

工作台研发服务新增成对对照执行能力：对同一故障场景运行无故障基线和故障注入版本，使用相同随机种子与参数，输出候选信号在故障时间窗内的统计变化，并分别保存 HDF5。结果为描述性证据，不自动判定故障通过；逐滴级统计和定量验收阈值仍在建设中。


### 故障实验进度补充

SCN-006～008 的第二批方向性回归已通过 CI。SCN-009～011 第三批回归正在建设，其中控制器状态历史已加入运行摘要，便于验证 TRIP 和 ABORT 后的状态变化。SCN-007 的场景描述与实际 DMG-F03 实现差异仍被保留为待修复模型问题。


### 故障对照实验操作

在工作台“故障对照实验”区域选择 SCN-003～SCN-012，选择单种子或多种子模式，配置随机种子并启动。任务以异步方式执行，可查看逐滴 DROP_ID 配对值和跨种子统计，并导出 JSON。每个种子的基线与故障 HDF5 分别保存在实验任务目录下。结果仍为描述性证据，不等同于自动物理验收结论。


### 实验任务恢复

故障对照实验任务会持久化到 `runs/fault-experiments/{task_id}/task.json`。服务重启后可恢复已完成/失败任务；运行中断的任务会标记为 interrupted，保留 HDF5 文件供检查，不会自动重复运行。

本轮补充：故障对照实验任务现在持久化 task.json；服务重启后恢复已完成/失败任务，将未完成任务标记为 interrupted。逐滴对照结果按随机种子与 DROP_ID 联合追溯。


### 单液滴工艺链回放

在仿真历史回放中选择一个已归档 DROP_ID，可以查看该液滴的生成状态、预脉冲、靶状态、主脉冲、EUV源、收集/中间焦点、计量数据，以及同一 DROP_ID 的调度事件和报警。未单独归档的阶段会明确标记为未归档。


### 基线与故障工艺链逐滴对照

故障实验结果中选择一个 Seed + DROP_ID，可以读取对应的正常基线和故障 HDF5，逐阶段比较共同归档字段，并显示首次观测差异。该差异仅表示归档工艺链中最早出现的可观测不同，不自动证明因果起点。
