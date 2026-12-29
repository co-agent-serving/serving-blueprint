---
name: pypto-simulator
description: 为任意当前或后续新增的 pypto-serving 模型从零构建、扩展或运行 PyPTO simulator。用户提出模型 simulation、sleep/timewarp、算子 profiling、kernel 延迟模型、长上下文/并发负载、JIT 预编译或 simulator 精度验收时使用。自动发现模型 adapter，抽取并发度、输入/输出长度和拓扑，生成 profile、sleep 与 v10 edge-aware timewarp；未知模型按通用特化合同接入并 fail closed。
compatibility: Linux、Python 3.10+、PyPTO a2a3；硬件 profiling 和正式验收需要可独占的 Ascend NPU。
---

# PyPTO Simulator

使用本 skill 时，先读取本文件，再按阶段读取对应子 skill。脚本路径都相对此目录解析。不得依赖聊天历史、本机固定路径或已有实验结果。

## 入口判断

以下请求直接触发本 skill：

- 为任意已有或新接入的 pypto-serving 模型生成、扩展或运行 PyPTO simulation；
- profile PyPTO 算子、拟合 kernel latency、生成 sleep/timewarp；
- 扩展到新的并发、prompt/output 长度、长上下文、TP/DP/EP 或流量；
- 预编译 JIT cache、运行 simulator bundle、比较 TTFT/TPOT/E2EL。

模型特化不是通用逻辑。根据adapter metadata中的model family加载项目提供的外部reference；没有对应reference时立即执行 `references/new-model-onboarding.md`，按 `references/model-specialization.md` 创建新的adapter/reference。未知模型是接入任务，不是拒绝触发skill的理由；通用脚本始终禁止按模型名分支。

## 先建立请求合同

从用户请求和 serving 配置中抽取以下字段，写入 workspace 外的 workload contract：

- model/checkpoint、serving root、PyPTO/runtime/toolchain identity；
- topology：physical devices、TP/DP/EP、rank placement；
- workload：concurrency、batch/admission、input token length、output token length、arrival pattern、request count；
- scheduler：chunk/page/bucket、max model length、max batched tokens、cache/speculation/sampling；
- acceptance：目标指标、误差阈值、正式 physical topology。

用户已给出的值不得覆盖。缺失字段先从启动脚本、config、adapter metadata 和 scheduler 默认值发现；仍无法确定且会改变 support domain 时再询问。不得把“并发度”猜成 batch size，也不得把字符长度当 token 长度。负载解析规则见 `references/workload-intake.md`。

## 从零流程

1. **Inspect**：读取 `pypto-profile/SKILL.md`。确认 source/checkpoint/runtime/toolchain/topology，静态枚举 scheduler feature、top-level program、nested task slot、rank、control ABI、collective和memory lifecycle；不得先启动默认 workload 再逐项发现。
2. **Matrix/Profile**：先用 `pypto-profile/scripts/prepare_capture_matrix.py` 编译完整 capture manifest。只有 `ready_for_collection=true` 才开始昂贵采集。若 generated artifact 只能在首次 JIT 后获得，最多执行一次覆盖全部已知 feature/program/rank 的 bounded discovery，并在每次 dispatch 返回后立即 snapshot；随后按 kernel ordered input shape、chunk/page/tile/bucket 和动态 control family生成 train/holdout 矩阵。每个 baseline cell 至少三个独立 clean workload，输出 duration-free control manifest 与 scalar kernel observations。
3. **Fit/Holdout**：读取 `pypto-latency-model/SKILL.md`。固定 `(kernel_name, ordered_input_shapes)` identity；train 与 holdout 预先隔离，禁止用 E2E residual、wall time、scale 或 bias 回填。
4. **Execution Model**：读取 `pypto-emulate/SKILL.md`。从通过holdout的kernel模型、memory和reachability生成无mode语义的 `execution_model.json`；reachable data/compute child必须modeled，sync/control保留native，unknown/opaque/memory drift fail closed。
5. **Sleep Plan（按需）**：仅在请求sleep时，从shared execution model materialize sleep plan。sleep失败或未运行不影响timewarp分支。
6. **v10 Timewarp Plan（按需）**：读取 `pypto-timewarp/SKILL.md` 和 `pypto-timewarp/references/v10-edge-boundary.md`，直接从shared execution model生成 `runtime_local + per_edge_boundary_insertion` plan；不能依赖sleep plan、sleep run或sleep acceptance，也不能退回静态graph、phase-mixed或固定补偿。
7. **JIT Precompile**：对所有 admitted control family运行模型特定compile/warmup command，并用 `scripts/precompile_jit.py`生成cache inventory。它是两个mode共同前置，不属于任一mode的执行结果。规则见 `references/jit-precompile.md`。
8. **Traffic Validation**：冻结 execution model、mode plan和cache后，每个mode独立执行 adjacent bracket：`native-A -> sleep -> native-B` 或 `native-A -> timewarp -> native-B`。同topology、同请求、同metric boundary；一个mode失败不得阻止另一个mode形成独立诊断。
9. **Bundle**：schema-v3 bundle只包含请求的mode及其plan/acceptance。只有该mode的coverage、holdout、memory、runtime magic、exact completion和acceptance全通过才生成strict bundle。

## v10 不变量

- native serving、scheduler、orchestration、TP 协议、fanin/fanout 和 physical topology不变。
- completion service 在 task-final boundary；resolve service在每条 producer-consumer fanout edge发布 readiness 前；release沿 consumer fan-in传播；dispatch在每个真实 subtask/core doorbell前。
- consumer 从 `max(edge frontier, dependency-ready, core-free, scheduler-thread frontier)` 自然决定暴露时间。
- dependency-ready 与 dispatch-finish分离；后续 block不能反向推迟已发布 block。
- retirement按 virtual finish，不按 physical completion观察顺序。
- `tp_wait` 是零时长 rendezvous；publish/reduce service只计一次。
- 空轮询、physical wait、host timeout不进入 causal horizon。
- metadata/result magic必须与 runtime、hook、plan和测试完全匹配，错误组合 fail closed。
- runtime terminal result必须由adapter在原生worker boundary增量消费，按dispatch identity和合同rank集合聚合后推进TimeKeeper；结果文件存在但`graph_events=0`不是成功。
- 每条terminal的`modeled_subtasks`必须等于`total_subtasks`；固定或稳定的缺口仍是coverage failure。

v10 runtime 是可审计的 runtime-local replay；在目标 topology完成独立精度 bracket 前仍是 diagnostic，不得自动标记 formal accepted。

## 自动化

schema-v3 workflow入口与实现一致；schema-v2只用于读取旧workflow：

```bash
python scripts/pypto_simulator.py generate \
  --workflow /path/to/workflow.json \
  --output /path/to/workspace --resume
```

必需DAG按 `modes`选择独立分支：

```text
inspect -> matrix -> profile -> export -> fit -> model-validation
inspect -> memory
profile -> reachability
model-validation + memory + reachability -> execution-model -> precompile
execution-model -> sleep-plan -> sleep-validation    (modes包含sleep时)
execution-model -> timewarp-plan -> timewarp-validation  (modes包含timewarp时)
selected mode validation(s) -> acceptance
```

`timewarp-plan`和`timewarp-validation`不得以`sleep-plan`、sleep run或sleep acceptance为依赖。

stage必须输出 hash-bound manifest；依赖、source/runtime identity或cache inventory变化时重跑所有下游。完整 schema见 `references/automation.md`。

strict bundle只通过以下入口运行：

```bash
python scripts/pypto_simulator.py launch \
  --bundle /path/to/simulation_bundle.json \
  --mode timewarp --output /path/to/run
```

## 计时与验收

native/timewarp必须记录相同边界：`run_batch entry`、`worker_call begin/end`、`run_batch exit`、`token commit`、`next run_batch entry`。区分 inner worker/device、run_batch内 host preparation/result handling、真正的 outer between-step 和 simulator coordination。不能用 timewarp inner causal horizon直接比较 native outer wall time，也不能把两者差值全部删除为“gap”。

默认项目门禁是每 case 及 mean/p50/p95/p99 的 TTFT/TPOT/E2EL 绝对相对误差 `<=5%`；用户项目可收紧，不能静默放宽。`output_tokens=1` 不计算 TPOT。

## 禁止项

- 不终止、接管或清理外部 NPU 进程；设备不空闲时等待或换 structural topology。
- structural topology结果不能替代目标 topology accuracy evidence。
- 不使用固定 compensation、kernel bias、TP compensation、native graph/step wall或 E2E residual驱动虚拟时间。
- 不把 rank/caller/program/task/site/block index纳入 duration identity。
- 不发布本机路径、采集结果、误差表、设备状态或未绑定 source revision 的 runtime binary。
- 不修改用户指定的 accepted evidence；新实验使用独立 workspace。

## 参考顺序

- 通用架构：`references/architecture.md`
- 请求解析：`references/workload-intake.md`
- 新模型接入：`references/new-model-onboarding.md`
- 模型 adapter合同：`references/model-adapter-contract.md`
- profile matrix：`references/profile-matrix-design.md`
- manifest：`references/manifest-contract.md`
- JIT：`references/jit-precompile.md`
- 自动化：`references/automation.md`

开发回归测试和生成的本地产物不随skill发布。runtime patch、adapter和workflow的实现测试应由源开发仓库与release CI维护；每个实际bundle仍必须完成本文规定的workload-specific验证后才能验收。
