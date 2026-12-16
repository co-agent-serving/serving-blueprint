---
name: pypto-timewarp
description: 在真实 PyPTO/a2a3 控制流内构建和运行 v10 per-edge boundary causal replay。用于 runtime-local TP timewarp、virtual clock、runtime patch和magic验收。
---

# PyPTO Timewarp v10

本子skill从shared strict execution model独立构建v10 runtime-local timewarp。先读取`references/v10-edge-boundary.md`。Timewarp与sleep共享kernel/memory/control evidence和底层replacement library，但不依赖sleep plan、sleep run或sleep acceptance。

## 前置输入

- `artifact_kind=pypto_strict_execution_model`、`backend=a2a3`、`strict_ready=true`、`runtime_stub_ready=true`的shared execution model；
- 独立holdout通过的scalar kernel-shape model；
- 完整task predecessor、fanin/fanout、resource/core和TP control mapping；
- strict memory profile与匹配的runtime/topology identity；
- 已应用并测试的v10 runtime patch和独立runtime lib目录。

缺任一项停止，不使用native graph wall、step wall或静态graph duration补齐。

## 构建 v10 Plan

```bash
python scripts/build_timewarp_plan.py \
  --execution-model /path/to/execution_model.json \
  --tp-task-causal-replay \
  --causal-horizon-policy runtime_local \
  --causal-scheduler-clock per_edge_boundary_insertion \
  --output /path/to/timewarp-plan/simulation_plan.json
```

构建结果必须hash绑定`source_execution_model`并声明`execution_model_required=true`。`--sleep-plan`只用于读取旧schema-v2 artifact，不得用于新workflow。构建后必须精确检查：

```text
execution_strategy = native_control_flow_tp_task_causal_replay
causal_horizon_source = paired_tp2_runtime_edge_boundary_insertion_clock
causal_scheduler_clock = per_edge_boundary_insertion
native_wall_timing_used = false
replacement_execution = zero_device_delay_with_modeled_causal_frontier
```

旧clock只为历史artifact读取兼容，不用于新workflow。不得用 `--diagnostic-analytical-graph`、graph timing或step timing生成v10。

## 实现语义

- runtime在task-final completion、每条fanout edge resolve/release、每个真实subtask/core dispatch边界插入scheduler service；
- consumer从edge/dependency/core/thread frontier的最大值启动；
- virtual-finish retirement决定依赖传播顺序，physical completion只表示事件已观察；
- `tp_wait`为零时长rendezvous，TP data work只在一个层次计时；
- 空轮询、physical wait和host timeout不进入causal horizon；
- metadata magic `0x5059545E`，terminal magic `0x5059544F43545738`。

详见 `references/v10-edge-boundary.md` 和 `references/protocol.md`。

## Adapter Terminal Bridge

standalone adapter必须在真实worker dispatch返回后增量读取本次新增的runtime terminal records，并执行以下操作：

1. 校验terminal magic、dispatch identity和每个合同logical rank恰好一条record；
2. 要求每条`modeled_subtasks == total_subtasks`，任何固定缺口也fail closed；
3. 对同一dispatch按runtime协议聚合rank horizon，并调用传入adapter的`client.graph(...)`；
4. 维护文件offset与锁，禁止重复消费或把相邻dispatch混组；
5. 保留原生step begin/seal/wait和output lifecycle。

terminal result文件存在不代表virtual clock已连接。运行结束`graph_events=0`、record未配对、重复rank、partial modeled coverage均失败。adapter不得根据terminal records重建Python静态task graph或使用native wall。

对于cache/COW/resident/offload等dispatch后host会读取的device state，strict plan还必须提供合法的timing-only readback语义。通过关闭该feature跑通的结果只能是diagnostic，不能替代合同要求的formal run。

## Runtime 构建

从 `runtime/README.md` 读取base revisions并应用两个patch。nested runtime source identity必须同时包含HEAD、tracked diff和允许的untracked test；父仓库dirty gitlink本身不足以标识内容。将构建输出放workspace，不覆盖用户原runtime。

构建后先运行无硬件C++测试，再运行Python plan/hook/sleep metadata tests。错误magic组合必须fail closed。

## 启动

所有环境路径由CLI、bundle runtime或环境显式给出；launcher没有开发者路径默认值：

```bash
python scripts/run_timewarp_simulator.py \
  --plan /path/to/timewarp-plan/simulation_plan.json \
  --memory-profile /path/to/memory-profile.json \
  --runtime-lib-dir /path/to/v10-runtime/lib \
  --pypto-serving /path/to/pypto-serving \
  --pypto-lib /path/to/pypto \
  --ptoas-root /path/to/ptoas \
  --pypto-cache-dir /path/to/precompiled-cache \
  --expected-completed-steps N \
  --telemetry /path/to/run/telemetry.jsonl \
  --trace /path/to/run/trace.jsonl \
  --snapshot /path/to/run/snapshot.json \
  -- /path/to/python model_workload.py
```

`PYPTO_EMPTY_PREFLIGHT_SECONDS=0`可用于受控诊断；formal workflow仍必须记录lease和外部进程状态。不得终止外部NPU进程。

## 运行门禁

run结束至少满足：

- expected scheduler steps精确相等；
- graph events、jumps、jumped ns均为正；
- pending step/output、unknown graph、deadline overrun均为零；
- 所有reachable subtasks modeled，无unmodeled execution；
- 每个paired rank terminal magic和dispatch identity一致；
- 每条terminal的modeled subtask count等于total subtask count；
- terminal dispatch均已通过adapter bridge产生对应TimeKeeper graph event；
- runtime source/binary hash与plan/bundle匹配；
- token count、finish reason和request lifecycle完整。

非目标device pair只做structural validation。accuracy必须在请求合同指定topology执行相邻native bracket。

## Timing Boundary

TimeKeeper冻结的是adapter声明的worker boundary，不自动等于完整 `run_batch`。native和timewarp都记录 `run_batch entry`、`worker begin/end`、`run_batch exit`、`token commit`、`next entry`；比较同名边界。基础设施polling与timeout始终使用real time，不能因virtual clock冻结而死锁。

## 禁止项

- 固定compensation、duration scale/bias、TP补时；
- 把scheduler physical wall写成固定critical-path delay；
- hook和runtime重复计入TP publish/reduce；
- 用physical completion顺序释放虚拟依赖；
- 把inner horizon直接与outer `run_batch` wall比较；
- 修改旧accepted evidence来接纳新的runtime-local结果。
