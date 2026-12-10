# Manifest 契约

所有 manifest 使用共享 validator `pypto-common/pypto_contract.py`。模型字段通过 metadata/adapter extension 表达；通用 schema不按模型名分支。

## Control Profile

`profile_manifest.json` 描述一个 duration-free graph/control family：

```json
{
  "schema_version": 1,
  "producer": "pypto-profile",
  "model": {"family": "example", "model_id": "example-1"},
  "topology": {"tp": 1, "dp": 1, "ep": 1, "ranks": [0]},
  "source": {"kind": "npu_dispatch", "workload_id": "owner:run:dispatch:digest"},
  "runtime_identity": {},
  "tasks": []
}
```

每个 task 表示 stable graph node，至少包含 `task_id`、`task_name`、`phase`、`kind`、`resource_shape`、`block_num`、`dependencies`、`callable_identity`、`kernel_invocations`、`tensor_roles`、`features` 和可选 `outputs`。

control manifest保留 program/rank/site 用于 DAG 和 placement；它们不是性能 identity。

## Kernel Profile

`kernel_profile.json` 只保存真实 hardware scalar observations。每条 observation至少包含：

```json
{
  "kernel_name": "kernel",
  "ordered_input_shapes": [[1, 128], [128, 128]],
  "duration_us": 12.5,
  "workload_id": "independent-dispatch-id",
  "provenance": {}
}
```

ordered shapes按 argument index取 INPUT/INOUT。output shape、block num/index、rank、caller、program、task/site、请求标签和调用位置不得进入signature。普通 kernel每个 operator cell复用同一 scalar distribution。

value-dependent kernel可由 adapter返回可重复计算的 `latency_context`，例如有序的 per-slot token count和position。kernel profile仍使用同一个 shape-only signature，但每个 exact context point单独保存 duration samples和独立 workload count。context必须来自 runtime input/control values，不能来自 native wall、E2E residual或调用位置。

communication data kernel允许进入；dynamic synchronization/control wait必须排除。旧 block observations只能匿名迁移 duration，不能恢复 block identity。

## Kernel Model

`kernel_model_manifest.json` 按 shape-only operator signature聚合。普通 group保存 raw sample/workload count、mean/median/rms/quantile/min/max和confidence；value-dependent group在 `duration_conditioning.method=exact_adapter_latency_context_v1` 下保存多个 exact point。context miss、混合 conditioned/unconditioned evidence和context外推全部拒绝。默认 shape exact-only；未显式验证的 interpolation/extrapolation拒绝。

`model-validation.json` 单独绑定 train/holdout/model digest，并报告 coverage、per-cell、duration-weighted和critical-path metrics。只有它通过后 `strict_ready=true`。

## Memory Profile

memory profile与 kernel profile分离，按 operation point保存 exact bytes/duration、allocation domains、lifecycle、workload count和 runtime identity。至少区分 weight、KV、state、scratch、communication/window、ring、staging、cache/COW和native margin。

logical ledger与 simulator physical ledger不得重复计数。unknown operation、identity drift和未测外推拒绝。

## Shared Execution Model

`execution_model.json`使用`artifact_kind=pypto_strict_execution_model`，包含task decision、kernel models、callable aggregation、control output、memory/topology contract和source digests，但不包含`execution_mode`。它由通过holdout的model validation、strict memory和reachability共同生成，是sleep与timewarp唯一共享的plan上游。

每个mode plan必须保存`source_execution_model.sha256`且`execution_model_required=true`。mode plan不能引用另一mode的plan、运行结果或acceptance。

## Simulation Plan

plan对每个 compiled callable分类：

- `simulate`：可达 kernel shape全覆盖；
- `preserve`：原生 control/synchronization；
- `missing_model`：必须模拟但无 evidence；
- `unreachable`：有 source-hash-bound proof。

plan记录 task decision、callable aggregation、control output和source digests。device delay只携带 scalar duration；禁止 block vector、rank/site estimator和task-token rotation。

`strict_ready=true` 要求无 missing/illegal extrapolation/identity drift/control conflict；`runtime_stub_ready=true` 还要求所有 compiled child和 control output都有运行时映射。

## Timewarp Plan v10

v10 timewarp plan直接从shared execution model派生，保持kernel models、task decisions、control outputs和source digests不变，不读取sleep plan或sleep运行结果，并声明runtime-local edge replay合同：

```text
execution_strategy = native_control_flow_tp_task_causal_replay
causal_horizon_policy = {prefill: runtime_local, decode: runtime_local}
causal_scheduler_clock = per_edge_boundary_insertion
causal_horizon_source = paired_tp2_runtime_edge_boundary_insertion_clock
native_wall_timing_used = false
```

runtime在task-final completion、每条fanout edge resolve/release和每个真实core dispatch边界推进frontier；不是用native wall或Python静态graph duration替代runtime scheduler。plan必须hash绑定v10 metadata magic `0x5059545E`、terminal magic `0x5059544F43545738` 和runtime binaries。缺predecessor/fanout、cycle、resource/core、rank edge、callable model或magic不匹配时拒绝生成/启动。

## Traffic Contract

traffic contract固定：

- seed和 case ID；
- input/output token length或 exact token IDs；
- arrival process和 planned timestamps；
- concurrency/admission/topology；
- exact completion和metric rules。

materialized requests与 fit evidence分离。coverage preflight必须证明每个 request/step命中 control、kernel、memory和collective domain。

## Bundle

bundle只引用hash-bound runtime identity、adapter、model validation、memory profile、shared execution model、所选mode plan、JIT precompile inventory、该mode traffic acceptance和launcher contract。schema-v3按`modes`只打包请求的sleep/timewarp分支；timewarp-only bundle不得要求sleep artifact，acceptance report的`modes`集合必须与bundle完全一致。`jit_manifest`必须ready且非空并写入bundle；任一digest不匹配不得启动。schema-v2 bundle仅作legacy读取兼容。

具体模型采集结果、误差和artifact路径不进入 schema 文档或 skill。
