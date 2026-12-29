# v10 Per-Edge Boundary Insertion

本 reference定义当前 runtime-local causal replay。新实验只使用 `per_edge_boundary_insertion`；旧 service-frontier、virtual-release-work和phase-mixed plan仅用于读取历史诊断，不作为新建 plan候选。

## 版本合同

- plan strategy：`native_control_flow_tp_task_causal_replay`
- horizon policy：prefill/decode均为 `runtime_local`
- scheduler clock：`per_edge_boundary_insertion`
- horizon source：`paired_tp2_runtime_edge_boundary_insertion_clock`
- metadata magic：`0x5059545E`
- terminal result magic：`0x5059544F43545738`

sleep metadata writer、timewarp hook、plan builder、AICPU/AICore/host runtime、terminal reader和显式 magic tests必须一起变更。任一字段不匹配都拒绝启动或拒绝结果，不能降级到其他 clock。

## Causal State

每个 task至少维护：

- dependency-ready frontier：所有 producer edge到达后的最大值；
- task-final completion frontier：所有真实 subtasks `causal_finish_ticks` 的最大值；
- 每条 producer-consumer edge frontier；
- 每个 physical core virtual-free frontier；
- scheduler thread service frontier；
- virtual-finish retirement order。

`TaskDescriptor::causal_ready_ticks`只保存 dependency fan-in frontier。dispatch finish写对应 core frontier，不能污染 dependency-ready，否则多-block task的后续 publish会反向推迟已发布 block。

## 边界插入

### Completion

只有 task所有 subtasks完成后才计算 task-final completion floor：

```text
task_completion = max(subtask causal_finish_ticks)
```

不能使用最后一个被物理线程观察到的 subtask，因为 physical completion order不等于虚拟完成顺序。

### Resolve/Release

`SchedulerState::on_task_complete()` 遍历 producer fanout。对每个 consumer edge，在发布该 edge readiness、递减fanin或唤醒consumer之前：

1. 从 producer task-final completion开始；
2. 插入对应 resolve/release scheduler service；
3. CAS-max写入该 edge frontier；
4. consumer readiness使用所有已到达 edge frontier的最大值。

resolve不能在 fanout walk之后补做，否则另一 scheduler thread可能用旧ready值启动consumer。deferred completion和async-wait drain必须调用同一 in-walk edge callback。

### Dispatch

每个真实 subtask/core publish都在 doorbell/register write前插入 dispatch service：

```text
dispatch_start = max(edge_ready, dependency_ready, core_free, thread_frontier)
dispatch_finish = dispatch_start + dispatch_service
core_free[core] = dispatch_finish
```

不能按 task只收费一次。多-block task的每次真实publish都有dispatch，但只更新目标core frontier。

### Retirement

physical thread观察到completion后，把事件按 virtual finish加入retirement。只有最早可退休事件才能传播虚拟依赖。保留这一机制可避免物理竞态改变模拟结果。

## TP 语义

- 保留 native TP window/signal/epoch/credit/ACK/FIN和rank fan-in拓扑。
- `tp_wait` 是零时长 rendezvous，只合并 frontier。
- publish/reduce等data work按kernel模型计时；preserved control service由runtime metadata携带时只能计一次。
- rank只决定placement和control output，不进入scalar duration identity。
- paired rank结果以同一dispatch identity聚合，缺rank、重复rank或identity漂移均fail closed。

## Clock 与 Host Boundary

runtime causal ticks只描述worker/device causal horizon。TimeKeeper在worker step外冻结/推进共享virtual offset，但基础设施timeout、socket polling、设备lease等待始终使用real monotonic time。

验收必须同时记录：

```text
run_batch entry
  -> host preparation
  -> worker_call begin
  -> runtime causal horizon
  -> worker_call end
  -> result handling
run_batch exit
  -> token commit
  -> true outer between-step
next run_batch entry
```

不能把 `TPOT - inner horizon` 全部称为between-step，也不能直接冻结这段混合时间。只有对齐时间戳证明为simulator-only coordination后，才可调整virtual clock boundary。

## Plan 命令

```bash
python pypto-timewarp/scripts/build_timewarp_plan.py \
  --execution-model /path/to/execution_model.json \
  --tp-task-causal-replay \
  --causal-horizon-policy runtime_local \
  --causal-scheduler-clock per_edge_boundary_insertion \
  --output /path/to/timewarp/simulation_plan.json
```

生成后检查shared execution model hash绑定、四个版本字段和`native_wall_timing_used=false`。当前TP task runtime replay保持diagnostic eligibility；完成目标topology独立`native-A -> timewarp -> native-B` bracket并形成项目验收后，外层acceptance report才能授予evidence资格，不能手改plan布尔值。

## Runtime Source

`runtime/pypto-runtime-v10.patch` 和 `runtime/pypto-python-v10.patch` 是相对 reference中声明 base revision的可审查实现快照。应用后必须：

1. 记录父 PyPTO和nested runtime HEAD；
2. hash nested HEAD、tracked diff和允许的untracked test；
3. 构建独立 runtime lib目录；
4. 运行 C++ terminal、retirement、virtual-order、fanin/edge测试；
5. 运行 sleep metadata和timewarp plan/hook magic tests；
6. 将 binary SHA256写入 runtime identity和bundle。

patch不等于对任意新runtime版本的兼容声明。base revision不匹配时先port并重新审计 ABI，禁止 `--3way` 静默接受冲突结果。

## Structural 与 Accuracy Gate

非目标空闲设备可验证：rank配对、event/jump、pending=0、overrun=0、modeled subtask coverage、terminal magic、lease清洁。它只能产生 `STRUCTURAL_ONLY` 结论。

正式精度必须在用户合同指定physical topology上，用相邻native bracket和相同计时边界执行。不得把其他device pair的timing直接作为accuracy evidence。
