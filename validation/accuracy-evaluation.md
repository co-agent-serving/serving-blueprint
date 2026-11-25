---
id: "val-accuracy-evaluation"
kind: "validation"
status: "complete"
evidence_level: "experiment-derived"
reviewed_on: "2026-11-25"
related: ["diag-accuracy-state", "wf-pypto-optimization", "val-serving-e2e"]
tags: ["accuracy", "numerical", "state", "distributed", "real-text", "w8a8"]
---

# 模型精度与状态验收

本规则把一次模型优化或迁移拆成可独立判定的阶段。它来自 DeepSeek
V4.1 Flash A3 W8A8 的真实实验记录，适用于需要区分 kernel 数值、状态、
分布式通信、真实权重运行和文本质量的 PyPTO 模型。内容完整不等于某个
候选已经通过所有阶段。

## 合同和阶段

先冻结 checkpoint、weights、source、runtime、tokenizer、config、设备拓扑、
sampling、EOS、模板、请求矩阵和输出预算。按以下顺序执行：源码/ABI 身份、
CPU reference、单 operator 设备正确性、状态多调用、TP/DP/EP 分布式组件、
真实权重 prefill/decode、最后才是数据集和文本质量评测。

正确性必须先于性能结论。输入、reference、容差、答案提取器或统计口径
不能为了候选通过而修改。编译成功、进程退出 0 或自然 EOS 都不能替代
数值门。

## 短生成

短生成只是 smoke test。记录 prompt ID、渲染后的 bytes、generated IDs/text、
finish reason、EOS、usage、语言、state continuation、batch、chunk、prefix、
speculative 行为和 DP votes。没有原模型 reference 时，短文本不能证明
coherence、factuality 或 token parity。

## 数据集和 prompt

冻结 dataset version、split、sample IDs、template、few-shot、thinking mode、
sampling、EOS、max output、分母、scorer、answer extractor 和阈值。保存 raw
prediction、gold/pred pair、per-question 结果、summary、错误和截断信息。

对于 completion/chat 混用的模型，plain 和 shipped chat encoder 是两个不同
合同，必须分别记录 token IDs。多 prompt 诊断至少包含：事实问答的 plain/chat
pair、简单算术、中英文事实问答和中英文续写；允许自然 EOS，不能 teacher-force
或强制 EOS，也不能只挑旧的三 token smoke case。

## 数值门

| 层 | 必查内容 | 通过条件 |
| --- | --- | --- |
| Source/ABI | source、generated artifact、weight/config/tokenizer、dtype/layout、offset/scale/NZ、参数方向 | 精确 manifest/hash；新制品重新判断复用资格 |
| CPU reference | 独立 Torch/host oracle，固定输入，finite extrema、signed zero、NaN/Inf（若合同允许）、index/count | actual/reference 分离，reference 不能由候选输出生成 |
| Operator native | 原始 golden、原始 comparator、误差分布、device callable | 原 `atol`/`rtol`/error-ratio 全部通过；不能只看 exit 0 |
| W8A8 | INT8 packing、per-channel FP32 scale、offset、NZ、quant/dequant cast | dtype、rounding、op order 与 reference 一致；禁止双舍入 |
| State | cache/page/slot、prefill→decode、returned state、A→B→A、poison 前一 case | 每个 case 独立初始状态和 capsule，hash 前后稳定 |

`error_distribution` 只用于观察 rel-L2、cosine、percentile 和阈值分布，
不能单独作为通过门。误差出现后，按依赖顺序 dump 少量 intermediate，定位
第一个 divergence，再修改一个变量重跑。

## 状态和分布式组件

状态验证至少包含 unconditioned per-call、original staged 和 independent
multi-call oracle 三组（适用时）。每次调用保存 initial/actual/reference
capsule、persistent state hash、selection、top-k、pool/count，并确保后一个
callback 不覆盖前一个 capsule。

MoE/TP/DP 组件必须额外检查：

- exact INT32 route/count matrix，包括 zero-active 和高编号 local experts；
- actual/reference payload 独立存储，hash 在保存后和复查后不变；
- inactive output exact zero、idle rank 的 remote service、source/receive totals；
- TP group isolation、DP votes 和 score-tail，而非只测 identity reduction；
- 每个 case `RunResult.passed=True`、正常 image/lock/queue/owner cleanup。

## 已知精度缺口

DeepSeek V4.1 A3 实验发现 HC post 的原始 BF16 rounding boundary 缺失：原始
A3 kernel 对 FP32 accumulation 使用 `CAST_RINT` 写回 BF16，原始 reference 使用
`y.to(x.dtype)`；当前 kernel 和 golden 都保留 FP32。独立 CPU probe 显示
20,480 个值中有 15,360 个不同，最大绝对差 `0.00390625`，将当前结果按
BF16 round 后可复现原始结果。

这条记录状态是 `KNOWN_PRECISION_GAP`。kernel 和 golden 一致不能证明原模型
等价；必须先做 original-spec differential，再谈 parity。当前证据没有证明
该缺口就是重复文本的根因，不能直接归因。

证据：[HC 逻辑审查报告](https://github.com/hw-native-sys/pypto-lib/blob/exp/dsv41-flash-w8a8-a3-results/experiments/dsv41-flash-w8a8-a3/logs/repetition_logic_review_1794069747/REPORT.md)
和 [HC boundary probe](https://github.com/hw-native-sys/pypto-lib/blob/exp/dsv41-flash-w8a8-a3-results/experiments/dsv41-flash-w8a8-a3/logs/repetition_logic_review_1794069747/hc_boundary_result.json)。

## 真实运行和文本结论

真实权重运行要记录 source reads、canonical upload、borrowed views、decode
static reuse、cache `InOut`、runtime artifact、DP/TP history、EOS 和 cleanup。
CLI0/EOS 只能形成 bounded real-text 事实。完整 transport/telemetry、PSS、
原模型数值 parity、文本质量和 general-shape serving 必须分别判定。

实验中的 TP8/EP16/DP2 真实运行生成了 `Once upon a time, there was...` 并
自然 EOS；独立审计为 4363 项通过、5 项严格 telemetry 未满足，bounded facts
通过但 whole case 仍为 `NOT_ACCEPTED`。这个结果不能替代 primary TP4/DP4/EP16
多 prompt 评测。

## 诊断顺序和报告

出现乱码、短 EOS、重复或 prompt 无关时，依次检查：模板/tokenizer/IDs →
embedding/LM head/first-token top-two → RoPE/mask/attention/cache → HC boundary
和 RMSNorm/router → W8A8 dequant → MoE route/return → TP/DP reduction → state
reuse。必须保存第一个 divergence 的 intermediate、global top-two/margin 和
相关 cache rows，不能只保存最终文本。

报告至少包含候选身份、topology、prompt/IDs/template、reference policy、
thresholds、input/output metadata、per-case IDs/text/EOS/calls、error metrics、
DP/TP votes、runtime artifact hashes、cleanup/queue facts、时间戳和明确的
`unassessed` 字段。推荐状态：`PASS_NUMERICAL`、`PASS_STATEFUL`、
`PASS_DISTRIBUTED`、`PASS_REAL_BOUNDED`、`UNASSESSED_QUALITY`、
`KNOWN_PRECISION_GAP`、`NOT_ACCEPTED_TRANSPORT`。

## 来源

- [Serving accuracy-state diagnostic](https://github.com/co-agent-serving/serving-blueprint/blob/main/diagnostics/accuracy-state.md)
- [Serving accuracy-evaluation format](https://github.com/co-agent-serving/serving-blueprint/blob/main/validation/accuracy-evaluation.md)
- [PyPTO optimization validation](https://github.com/co-agent-serving/serving-blueprint/blob/main/validation/pypto-optimization.md)
- [PyPTO-Lib precision tuning](https://github.com/hw-native-sys/pypto-lib/blob/main/docs/debug-and-tune/precision-tuning.md)

先完成编译/加载、状态检查、普通和流式短生成，再执行任务指定的性能阶段。性能通过后按合同执行固定子集和完整数据集。其他任务可以选择不同顺序，但必须在任务输入中冻结。

## 短生成

记录 prompt ID、generated ID/text、finish reason、EOS、usage、语言可读性、state continuation、batch、chunk、prefix 和 speculative 行为。短生成是 smoke test，不能替代完整准确率。

## 数据集

冻结数据集版本、split、sample IDs、template、few-shot、thinking mode、sampling、EOS、max output、完成数、分母、评分器和阈值。保留 raw prediction、gold/prediction pair、per-question result、summary、错误和截断。

## 状态和候选身份

候选 source、runtime、weight、config、tokenizer 或 verifier 改变后复用权限重新判断。精度修复要重跑受影响的 state、短生成和性能。旧 artifact score 不能替代新制品的评测。
