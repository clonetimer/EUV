# EUV 工作台 R1 功能—数据映射与验收矩阵

| 工作台功能 | 内核数据来源 | 当前能力 | R1 验收要求 |
|---|---|---|---|
| 场景选择 | `scenarios.REGISTRY` | SCN-001～012 注册 | 12 个场景均可枚举；分类、说明、故障注入、accept 可见 |
| 参数配置 | `config.defaults.default_params()`、Scenario.build_params | 有 14 个设备参数块 | 每个字段有明确标签/单位/默认值；无范围声明时不伪造范围 |
| 仿真构建 | `sim.build_sim` | 构建 14 LE 并校验 ICD | 非法参数/未知场景在启动前返回可读错误 |
| 运行控制 | `sim.run`、`Scheduler.run` | 同步执行 | Worker 隔离；状态转换可查询；停止为协作式 |
| 运行进度 | `Scheduler.t`、`t_end`、`n_events` | 仅执行期间内存可见 | 可选观测钩子给出仿真时间、进度和事件数 |
| 设备监控 | `devices.DEVICE_CLASSES`、设备内部状态、Bus | 14 LE 和信号总线 | 展示有证据的状态；没有映射的设备显示“未观测” |
| 实时曲线 | `Archiver.slow_t/slow_series`、Bus 样本 | 慢变量在内存中采集 | 通过观测 DTO 推送；明确采样频率与单位 |
| 逐滴时间线 | Scheduler 事件、`ctx.state["pulses"]` | 逐滴事件及脉冲记录 | 可按 DROP_ID 查看关键阶段和结果 |
| 报警 | `ctx.log` / HDF5 alarms | 仿真日志 | 展示时间、设备、严重度、代码、消息 |
| 结果摘要 | `ctx.state["mass"]`、设备 balance_report | 能量/质量账本 | 单位、闭合误差/判据、缺失值均透明 |
| 历史记录 | run 目录与 HDF5 metadata | 原生 HDF5 归档 | 可按时间/场景查看，读取只读且可复现 |
| 导出 | HDF5 与派生结果 | HDF5 已有 | CSV/JSON/PNG 导出不改变原始归档 |

## 场景分类

- 基准/正常场景：SCN-001（冷启动）、SCN-002（稳态剂量控制）。
- 故障注入场景：SCN-003～SCN-012。
- 只有 SCN-001/002 当前定义 acceptance predicate。SCN-003～012 的运行结果应标记为“已运行、待故障效果验收”，不能仅凭无异常退出标记为 PASS。

## 关键监控信号候选

| 主题 | 信号 | 单位 | 更新语义 |
|---|---|---:|---|
| 液滴 | DG_DROP_DIAM | m | event |
| 液滴 | DG_DROP_VEL | m/s | event |
| 真空 | PRESSURE_ZONES | Pa | periodic |
| 激光 | PP_ENERGY_ACT | J | event |
| 激光 | MP_ENERGY_ACT | J | event |
| 靶 | TARGET_HIT_OFFSET | m | event |
| 等离子体 | EUV_E_INBAND | J | event |
| 等离子体 | EUV_CE | 1 | event |
| 中间焦点 | IF_E_INBAND | J | event |
| 收集镜 | COLL_R_REL | 1 | periodic |
| 收集镜 | COLL_LIFE_RUL | s | periodic |
| 控制 | SOURCE_STATE | enum | event |
| 安全 | PERMIT_LASER | bool/enum | event |
| 负载 | DOSE_DELIVERED | J | event |

上述信号来自现有信号目录；工作台必须保留样本时间、质量标志和有效性信息，不能只显示裸数值。
