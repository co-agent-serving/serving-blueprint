---
name: pypto-emulate
description: 从已验证的 control/profile/memory/latency artifacts生成无mode语义的strict execution model，再独立materialize sleep plan并执行请求级精度验收。用于构建PyPTO sleep replacement和E2E validation。
---

# PyPTO Emulate

本skill实现共享execution model和sleep分支。backend复用真实serving、scheduler、PyPTO orchestration、a2a3 dependency/synchronization和request lifecycle；只替换有模型的device data/compute child。

## Execution Model

```bash
python scripts/build_simulation_plan.py \
  --profile-manifest /path/to/profile_manifest.json \
  --model-manifest /path/to/kernel_model_manifest.json \
  --output /path/to/execution-model \
  --strict
```

新workflow消费输出的`execution_model.json`。它没有`execution_mode`，是sleep和timewarp共同的不可变建模输入。`simulation_plan.json`仅为schema-v2兼容输出。

builder 对每个 compiled callable 决定：

- `simulate`：所有可达 kernel shape 均有已验证 scalar duration；
- `preserve`：真实 control/synchronization primitive；
- `missing_model`：必须建模但无 coverage；
- `unreachable`：有 hash-bound 静态证明。

plan 只能从 `model-validation.strict_ready=true` 和匹配 runtime identity 生成。一个 callable 内的 kernel/subslot/physical resource按真实依赖聚合，但 duration lookup 仍是 shape-only scalar。不能按 rank/caller/site 选择时长。

## Sleep

sleep plan从shared execution model独立materialize：

```bash
python scripts/build_sleep_plan.py \
  --execution-model /path/to/execution_model.json \
  --output /path/to/sleep-plan.json
```

sleep使用真实a2a3和CCEC replacement child，保留TaskId、TensorMap、RAW/WAW、fanin/fanout、window、ACK/FIN和control output。replacement kernel只实现modeled causal delay及合法control provider；weight/KV virtualization必须保留logical extent、allocation order和admission。

```bash
python scripts/run_sleep_a2a3_impl.py \
  --plan /path/to/sleep-plan.json \
  --audit /path/to/run/audit.jsonl \
  --memory-profile /path/to/memory_profile.json \
  --memory-audit /path/to/run/memory-audit.jsonl \
  -- <serving command>
```

## Timewarp v10

用 `../pypto-timewarp/scripts/build_timewarp_plan.py --execution-model ...` 从同一shared execution model独立生成runtime-local replay。timewarp不读取sleep plan、sleep run或sleep acceptance。新workflow只生成：

```text
--tp-task-causal-replay
--causal-horizon-policy runtime_local
--causal-scheduler-clock per_edge_boundary_insertion
```

v10保留native control flow，在task-final completion、每条producer-consumer edge resolve/release和每个真实core dispatch边界插入service，由consumer frontier自然决定掩盖。不得使用native wall、graph deadline、step wall、E2E residual、duration scale、人工补时或静态graph替代runtime horizon。详见 `../pypto-timewarp/references/v10-edge-boundary.md`。

## JIT Precompile

shared execution model冻结后、任一mode traffic acceptance前，模型adapter必须遍历所有admitted control family触发JIT，并使用 `../scripts/precompile_jit.py`生成hash inventory。每个独立bracket使用同一cache identity；首次编译wall time不得进入metric。

## Traffic acceptance

1. 冻结 model/plan 后编译 independent traffic contract。
2. adapter 将 materialized requests 投影为 exact traffic feature manifest，并用 `audit_traffic_plan_coverage.py` 运行 coverage preflight。
3. 对每个请求的mode在同一physical topology上独立执行`native-A -> mode -> native-B`；sleep与timewarp不互为前置。
4. 校验 lease、rank、exact completion、token count、finish reason、pending step/output 和 deadline。
5. 比较每个 case 及 mean/p50/p95/p99 的 TTFT/TPOT/E2EL。

所有绝对相对误差必须 `<=5%`；`output_tokens=1` 不计算 TPOT。完整 workload 和结论规则见 `../references/traffic-validation.md`。

formal traffic validation由schema-v3 workflow中所选mode的`<mode>-validation` stage调用model adapter、
`run_standalone_workload.py`和metric comparator；它必须依赖成功的`precompile` stage，不允许用模型特有launcher作为通用入口。

## Fail Closed

以下任一情况不得启动或不得计入验收：

- model holdout 未通过；
- reachable compiled child/shape 缺失；
- mixed/ragged feature 无对应 control family；
- collective data/control 无法拆分；
- memory point 或 runtime identity 不匹配；
- control-output ABI 冲突；
- static reachability/source hash 漂移；
- external NPU process、lease change 或 rank count 异常；
- incomplete request、pending step/output、deadline overrun；
- 请求数据集参与过 duration fit。

具体采集和验证结果存放在 repository 外；本 skill 只保留 planner、launcher、validator 和合同。
