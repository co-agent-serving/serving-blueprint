# Profile 矩阵设计

## 目标

用尽可能少的 native profile 覆盖所有会改变 compiled child、kernel name、ordered input shapes 或控制流的坐标。请求长度只是生成这些坐标的手段，不是 scalar duration key。

## 1. 首次设备启动前编译执行面

先从 serving scheduler、runner注册、adapter metadata、compiled/generated source 和 topology contract 静态生成：

```text
scheduler feature x top-level program x nested task slot x logical rank
```

为每个cell指定能触发它的exact workload，以及structural/performance用途和独立重复次数。运行：

```bash
python pypto-profile/scripts/prepare_capture_matrix.py \
  --inventory /path/to/capture-inventory.json \
  --output /path/to/capture-matrix.json
```

`ready_for_collection=false`时禁止开始昂贵native collection。空feature、未知nested slot、缺rank、workload selector未命中和baseline重复不足都必须在此阶段暴露。

## 2. 一次性结构发现

若nested compiled artifact只有JIT后才存在，允许一次bounded discovery。该run必须用一个确定性workload suite覆盖capture manifest中的全部已知scheduler feature、top-level program和rank，而不是先采主program再逐个发现辅助program。每次dispatch返回后、下一次dispatch可能覆盖DFX目录前，立即保存：

- feature、program、ordinal、PID和logical rank；
- 当前DFX output；
- nested `kernel_config`、dispatch sidecar和generated identity；
- top-level与nested task slot关系。

adapter使用`pypto-common/dispatch_capture.py`原子分配ordinal、按patched runner class声明hook幂等，并在同一program的dispatch/snapshot临界区内持久化。进程结束时再复制“当前DFX目录”不构成完整证据。

发现后重新编译capture matrix。对 control-flow fingerprint 相同、kernel-shape set 相同的请求去重；不同 fingerprint 必须保留为独立 family。未覆盖项进入最小补采，不再执行无边界discovery。

## 3. 从边界生成矩阵

通用边界包括：

| 维度 | 必测点 |
| --- | --- |
| batch/packed rows | 1、bucket 两侧、最大 admitted batch、ragged active rows |
| prefill | chunk 首点、整 chunk、chunk tail、tile/page 边界两侧 |
| decode | KV page 边界两侧、短/中/长 position、退出后的 active batch |
| dtype/quant | 每个会改变 kernel 的 variant |
| TP/EP | 每个 topology、message-shape 边界、rank placement |
| cache/lifecycle | miss、hit、COW、restore、evict、preempt/cancel 可达分支 |
| sampling/speculation | greedy/stochastic、draft/verify/reject 的不同 program |

MoE 还必须覆盖：

- routing top-k 和 expert group；
- uniform、single-hot、Zipf/skew 和 adversarial hot-expert token 分布；
- local/remote expert occupancy；
- expert capacity boundary、padding/drop；
- all-to-all dispatch/combine message shapes；
- expert parallel topology 与跨节点 placement。

这些坐标用于产生 kernel shapes 和控制流。最终 duration lookup 仍只能使用 `kernel_name + ordered_input_shapes`。

## 4. 采集计划

- 每个 baseline kernel-shape cell 至少三个独立 clean workload。
- 同一 native dispatch 中的 layer/task 重复只能增加 sample count，不能增加 workload count。
- train 与 holdout 在采集前划分；holdout 不得参与 estimator 或 override 选择。
- level-4 kernel timing 与 duration-free control manifest 分离保存。
- 每个 rank 保留 provenance，但 rank 不进入 duration identity。
- temperature、clock、CANN、PyPTO、PTOAS、generated source hash 和 physical topology 写入 environment identity。

## 5. 覆盖判定

矩阵完成需要同时满足：

1. 每个 admitted control-flow family 有 duration-free manifest；
2. 每个可达 data/compute child 的所有 kernel-shape signature 有 baseline model；
3. 每个 compiled child 被 modeled、preserved control 或静态证明不可达；
4. opaque collective 若不能拆分 data work 与 dynamic wait，strict plan fail closed；
5. memory、control output 和 communication lifecycle 有独立 contract；
6. holdout 和请求数据集未进入 fit。

## 6. 最小补采

coverage miss 不应触发整矩阵重采。输出缺口列表：

```json
{
  "control_families": [],
  "missing_kernel_shapes": [],
  "missing_workload_repeats": [],
  "missing_collective_shapes": [],
  "missing_memory_points": [],
  "unsupported_extrapolations": []
}
```

按缺口合成最小 workload set，再重复 discovery -> kernel profile -> holdout。不得用相邻请求长度或 E2E residual 替代缺失 cell。
