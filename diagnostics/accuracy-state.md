---
id: "diag-accuracy-state"
kind: "diagnostic"
status: "complete"
evidence_level: "source-reviewed"
related: ["scn-serving-optimization", "dom-state", "wf-baseline-acceptance"]
tags: ["accuracy", "state", "rollback", "sampling", "cache"]
---

# Serving 正确性与状态诊断

## 检查范围

确认 checkpoint、config、tokenizer、runtime、topology、实际 PyPTO 执行、batch、mixed P/D、chunk continuation、position/mask、page/refcount、prefix、取消、slot reuse、普通/SSE、usage、EOS、sampling 和 speculative state。

## 诊断方法

短生成只作为 smoke test。出现乱码、低分、batch 差异或状态失败时，选择独立 CPU probe、FP32/FP64 数学控制、同题 reference 或 bounded tensor/state probe，定位 mapping、transpose、state、shape arithmetic、precision 和模型限制。

数值 oracle、容差、数据集、template、输出预算和答案提取器属于任务合同。不能从候选输出生成 golden，也不能为了性能修改门槛。

## 定位首个数值差异

1. 固定输入、权重、dtype、布局和初始状态，在最小可复现的入口对齐 reference 与候选的语义阶段。沿数据流探测中间量，定位首个出现 NaN、Inf 或超出该阶段比较判据的张量。记录首个异常节点、位置、输入范围、shape、dtype 和比较方式。若 reference 也在该节点失稳，保留原样本并核查 reference。
2. 先根据首差异检查动态范围和传播路径。两边都有限时，检查 BF16 cast 与舍入点、归约与累加顺序、KV 的实际有效长度与 padding，以及量化 scale、分片和布局。用同输入的 FP32/FP64 数学 probe 隔离公式或舍入的影响。
3. 在首差异处验证修复，沿用任务冻结的 golden 和比较器。若 `exp(x)` 在 softplus 中溢出，可验证数学等价的 `max(x, 0) + log1p(exp(-abs(x)))`，并确认目标 dtype 和 API 支持。涉及路由时复查 Top-K ID、路由权重和 combine，涉及 KV 或跨轮复用时复查有效长度与状态。记录真实设备上覆盖的用例和仍待验证的层级。更多排查模式见 [NPU 数值稳定性](https://gitcode.com/cici_daisy/goal-plus-playground/blob/1e65f02533edd4de4e06919e55d144785fd04261/scenarios/model-to-pypto/asserts/.agents/skills/npu-numerical-stability/SKILL.md)。
