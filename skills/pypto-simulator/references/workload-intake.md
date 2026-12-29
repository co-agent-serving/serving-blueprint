# Workload Intake

在 profile 前把自然语言请求转换为明确 workload contract。不要先运行默认 benchmark 再反推用户意图。

## 字段

```json
{
  "model": {"id": "...", "checkpoint": "..."},
  "topology": {"tp": 2, "dp": 1, "ep": 1, "physical_devices": [0, 1]},
  "requests": {
    "concurrency": 2,
    "input_tokens": {"kind": "exact", "values": [16384, 16384]},
    "output_tokens": {"kind": "exact", "values": [2, 2]},
    "arrival": {"kind": "wave", "offsets_ms": [0, 0]},
    "measured_requests": 2
  },
  "scheduler": {},
  "acceptance": {"metrics": ["ttft_ms", "tpot_ms", "e2el_ms"], "max_error_pct": 5.0}
}
```

长度可为 exact list、closed range、离散 distribution 或 trace。最终 profile 和 traffic必须物化为 exact token IDs/lengths和arrival offsets。

## 抽取规则

- “并发 8”映射为同时 outstanding request上限，不自动等同 `batch=8`；实际 batch由 scheduler evidence记录。
- “输入 16k”需要确认是 token；若来自 prompt文本则用目标 tokenizer计算 exact token count。
- “输出 128”默认是最大生成 token，仅当接口语义明确时使用；记录 exact completion token count用于验收。
- “TP2”描述 logical topology；physical devices从用户或 lease发现，不固定为任意 ordinal。
- 未指定 arrival时，先问用户是 simultaneous wave、fixed QPS、Poisson还是trace；单请求可使用 serial。
- 未指定 request count时，profiling baseline按每 cell至少三个独立 workload生成；traffic count由分位稳定性目标决定。
- 用户要求长上下文时，读取 serving scheduler的 chunk/page limits，不能把总 prompt作为单个 kernel shape。

## 自动发现优先级

1. 用户显式值；
2. workload/request manifest；
3. serving CLI/config；
4. adapter `simulation_metadata()`；
5. scheduler/runtime只读 introspection；
6. 询问用户。

任何会改变 support domain、物理 topology、采样语义或 formal evidence资格的缺失值都不能猜测。

## Matrix Projection

请求合同用于生成控制和 shape matrix，不直接成为 latency key：

- prompt length投影到 prefill chunk/tail、position/page和collective message shape；
- output length投影到 decode step positions、exit churn和terminal lifecycle；
- concurrency投影到 admission、active batch、packed rows和ragged waves；
- sampling/cache/speculation投影到不同 control family；
- kernel duration仍只使用 `(kernel_name, ordered_input_shapes)`，显式 value-dependent kernel再 exact匹配 adapter latency context。

train、cell holdout、shape holdout和最终 traffic在执行采集前分割。最终 traffic不得参与 duration fit。

在首次native collection前，还必须把scheduler实际会产生的step sequence物化为capture workload coverage：每个feature variant对应哪些top-level program、nested task slot和rank。优先把可在同一请求序列触发的variant合并成一个all-surface structural workload，减少server/JIT startup；性能置信度所需的独立重复仍单独计数，不能与重复discovery混淆。
