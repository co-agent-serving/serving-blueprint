---
name: pypto-profile
description: 发现 PyPTO 执行面，采集 duration-free 控制流、kernel-shape duration、memory 和 traffic evidence，并生成可审计 manifest。用于 PyPTO 算子 profiling 和负载矩阵采集。
---

# PyPTO Profile

本 skill 实现主流程阶段 1 和 2。采集单位是 outlined simpler child/kernel dispatch，不是 ACLNN、DSL statement、整个 request wall time或 physical SPMD block。

## 阶段 0：离线 Capture Preflight

首次NPU启动前，从adapter metadata、scheduler分支、compiled/generated inventory和topology contract生成完整的 `scheduler feature x top-level program x nested task slot x logical rank` inventory。为每个cell声明触发workload、用途和独立重复次数，然后运行：

```bash
python scripts/prepare_capture_matrix.py \
  --inventory /path/to/capture-inventory.json \
  --output /path/to/capture-matrix.json
```

只有输出`ready_for_collection=true`才进入设备采集。capture matrix记录logical ranks和placement约束，不固定diagnostic physical ordinals。structural run应从当前空闲设备中选择满足同一world size/backend/placement的设备组并记录映射；一个设备组被外部进程占用时选择其他兼容组，不终止外部进程也不无限绑定等待。formal accuracy仍使用workload contract指定的physical topology。

若nested slot只能在首次JIT后发现，允许一次覆盖全部已知surface的bounded discovery；该run产出的artifact继续用于结构证据，不作为可丢弃的试跑。

## 阶段 1：执行面发现

1. 固定 model/checkpoint/runtime/toolchain/topology identity。
2. 通过 adapter 静态枚举 serving program、phase、lifecycle、scheduler feature、tensor role、control output、collective和nested task slot。
3. 按已批准capture manifest运行一次all-surface native discovery，获取每个 rank 的 compiled child、task/dependency、kernel identity、resource shape 和实际 feature。
4. 每个dispatch返回后立即snapshot DFX和nested sidecar；禁止进程结束时只复制最后一次被覆盖的目录。
5. 导出 duration-free control manifest；duration profile 必须与它分离。
6. 对 compiled but unexecuted child 运行静态 reachability audit。

shared `pypto-serving`使用 `run_serving_profile.py`；standalone runner通过 `PYPTO_MODEL_ADAPTER_PATH`使用 `run_standalone_workload.py`。通用launcher不按模型名分支。执行前先按 `../references/workload-intake.md` 将用户给出的并发、input/output token长度、arrival和topology物化为exact workload contract；不得用launcher默认值覆盖用户请求。

profile默认保留latency exporter必需的raw `chip_swimlane_records.json`，但跳过耗时且不参与fit/plan的`merged_swimlane_*.json`可视化转换。只有用户明确要求查看merged timeline时才向 `run_serving_profile.py` 传 `--generate-merged-swimlane`；不得为了算子duration采集自动开启。

## 阶段 2：矩阵与 duration

先按 `../references/profile-matrix-design.md` 生成 shape suite，再逐 cell 采集。每个 baseline cell至少三个独立 clean native workload；一次 dispatch 中多个 layer/task 不能增加 workload count。

采集输出分为：

- `profile_manifest.json`：control DAG、feature、kernel identity、provenance，无性能预测；
- `kernel_profile.json`：原始 scalar kernel duration observations；
- `coverage.json`：compiled、executed、modeled/preserved/missing 对照；
- `collection_run.json`：环境、lease、rank、ordinal、source hash 和完整性。

性能 operator identity 固定为：

```text
(kernel_name, ordered_input_shapes)
```

`ordered_input_shapes` 只取按参数 index排序的 INPUT/INOUT shape。普通 kernel每个 identity只有一个 scalar distribution。若 adapter的 `kernel_latency_context()` 为特定 value-dependent kernel返回 logical-work context，exporter在同一个 operator identity下记录 exact context point；context不允许使用 caller、program、rank、task/site或调用位置，也不得从请求标签猜测。

## 通信

profile/export 必须把 collective child 分类为：

- data work：remote load/store、reduce、all-to-all dispatch/combine，可采 duration；
- control primitive：wait/ready/notify/release/credit/barrier，保留语义但排除动态等待 duration；
- opaque：无法拆分 data 与 wait，strict coverage 失败。

rank-specific control output 可以影响功能分派，不能影响 scalar duration。

## Memory

memory evidence 独立于 kernel profile。使用 `run_memory_evidence.py` 采集 exact operation point 和 lifecycle：weight、KV、scratch、communication window、ring、staging、cache/COW、materialization。每个 operation point同样要求独立 workload 和 runtime identity；未测外推拒绝。

## Traffic

traffic 工具只定义最终请求数据集，不参与 duration fit：

```bash
python scripts/compile_traffic_contract.py --manifest workload.json --output contract.json
python scripts/materialize_standalone_traffic.py \
  --contract contract.json --case CASE --requests-output requests.json \
  --prompt-token-id TOKEN_ID --model MODEL_ID
```

contract 固定 seed、arrival、shape、completion 和 topology。ragged input/output、wave exit churn、fixed-QPS、Poisson、burst 和 trace replay都应先物化为 deterministic requests。

## Fail-closed 条件

- rank/lease/DFX sidecar 不完整，或capture matrix尚未ready；
- hook-ready握手不存在、hook安装异常后主程序仍继续、同一runner class被重复包装；
- dispatch ordinal非原子、重复，或DFX在下一dispatch前未持久化；
- duration 与 dispatch identity 无法关联；
- kernel input 参数顺序未知；
- control primitive wall time 混入 performance sample；
- workload_id 重复冒充独立采集；
- feature/control ABI或 value-dependent latency context依赖猜测；
- compiled child 无 modeled/preserved/unreachable 分类；
- topology 或 environment identity 漂移；
- artifact 空间不足。

## 主要脚本

- `prepare_capture_matrix.py`：设备启动前展开并校验完整capture surface；
- `pypto-common/dispatch_capture.py`：adapter复用的hook幂等、原子ordinal和即时snapshot helper；
- `install_serving_profile_hook.py`：shared runner hook；
- `run_serving_profile.py`：shared serving capture；
- `run_standalone_workload.py`：standalone capture/workload；
- `export_runtime_profile.py`：导出 normalized/separated manifests；
- `migrate_scalar_kernel_profile.py`：旧 observation 匿名迁移到 scalar contract；
- `build_traffic_evidence.py`：聚合独立 native traffic evidence；
- `unattended_dynamic_discovery.py`：dynamic traffic discovery；
- `run_memory_evidence.py`：memory operation/lifecycle evidence。

迁移只允许保留真实 scalar duration 与非控制 provenance；不得恢复 block identity 或把旧 task/site 变成性能 key。
