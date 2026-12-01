# EUV 工作台 R1 功能—数据映射与验收矩阵

| 工作台功能 | 内核数据来源 | 当前能力 | R1 验收要求 |
|---|---|---|---|
| 场景选择 | `scenarios.REGISTRY` | SCN-001～012 注册 | 12 个场景均可枚举；分类、说明、故障注入、accept 可见 |
| 参数配置 | `config.defaults.default_params()`、Scenario.build_params | 有 14 个设备参数块 | 每个字段有明确标签/单位/默认值；无范围声明时不伪造范围 |
| 仿真构建 | `sim.build_sim` | 构建 14 LE 并校验 ICD | 非法参数/未知场景在启动前返回可读错误 |
| 运行控制 | `sim.run`、`Scheduler.run` | 同步执行 | Worker 隔离；状态转换可查询；停止为协作式 |
| 运行进度 | `Scheduler.t`、`t_end`、`n_events` | 可选观测钩子 | 给出仿真时间、进度、事件数和报警增量 |
| 设备监控 | `devices.DEVICE_CLASSES`、设备内部状态、Bus | 14 LE 和信号总线 | 展示有证据的状态；没有映射的设备显示“未观测” |
| 实时曲线 | `Archiver.slow_t/slow_series`、Bus 样本 | 慢变量在内存中采集 | 通过观测 DTO 推送；明确采样频率与单位 |
| 逐滴时间线 | Scheduler 事件、`ctx.state["pulses"]` | 已增加逐宏步事件增量观察 | 展示事件时间、类型、序号和 DROP_ID；脉冲物理结果与事件阶段关联 |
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


## 本轮新增验证

- CI 已通过工作台基础专项测试。
- 新增通过工作台应用服务执行 SCN-001/SCN-002 的集成回归：调用原生场景 acceptance，并验证 HDF5 文件生成。
- 新增 Scheduler 事件增量快照测试，验证事件时间、序号、类型和 DROP_ID 可传递至工作台。
- SCN-003～012 仍缺少故障效果 acceptance；仅能作为已登记的故障注入场景运行，不能宣称已完成故障诊断/效果验收。


## 实时模式与设备可视化验收

| 项目 | 验收要求 |
|---|---|
| 运行模式切换 | 快速/实时 1× 两种模式可选，API 和 HDF5 metadata 记录模式 |
| 实时节拍 | 仿真 0.06 s 在 1× 模式下至少消耗约 0.06 s 墙钟时间；快速模式不增加等待 |
| 设备图示 | LE-01～LE-14 均有独立图标、名称和功能说明 |
| 设备观测 | 采样值、单位和质量标志来自总线；无数据时显示未观测 |
| 工艺动画 | 实时运行期间液滴、激光、等离子体、收集器与真空流线动画启用 |
| 事件联动 | drop.spawn / laser.prepulse / laser.mainpulse 事件高亮对应工艺阶段 |
| 停止行为 | 外部停止请求在下一个宏步开始前生效；不声称硬实时中断 |
| 模型边界 | SVG 为 L1 工艺示意，不宣称 CAD 几何、光学追迹或真实设备数字孪生 |


## HDF5 历史与回放验收

| 项目 | 验收要求 |
|---|---|
| 历史枚举 | 仅列出有效 run_id 目录中存在的 result.h5 |
| 运行元数据 | 显示场景、执行模式、仿真时长、事件数和采样数 |
| 时间轴 | 游标限制在 0～归档仿真结束时刻 |
| 事件回放 | 仅显示时间戳不晚于游标的事件，保留序号与 DROP_ID |
| 信号回放 | 从 HDF5 慢变量数组定位最近已采样点，保留原单位/时间 |
| 逐滴与报警 | 按游标过滤已生成液滴和报警记录 |
| 物理账本 | 读取能量/质量平衡数据及名称 |
| 只读安全 | 不接受任意文件路径，拒绝路径穿越和非法 run_id |
| 真实性 | 不重新仿真、不插值制造不存在的采样数据 |


## 故障注入可视化验收

| 项目 | 验收要求 |
|---|---|
| 场景故障计划 | 从原生 Scenario.faults 展示 LE、fault code、起止时间和参数 |
| 注入窗口状态 | 根据 Scheduler 仿真时间显示等待/窗口内/已结束 |
| 设备联动 | 故障目标 LE 的设备卡片和整机示意热点同步标记 |
| 语义边界 | “注入窗口内”只表示调度注入时段，不代表故障效果 PASS |
| 场景完整性 | SCN-003～012 每项至少含一个合法故障定义，LE、code、时间窗齐全 |
