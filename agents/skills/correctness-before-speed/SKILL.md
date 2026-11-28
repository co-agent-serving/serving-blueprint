---
name: correctness-before-speed
description: 候选先经过受影响的正确性、状态、边界和资源检查，再测性能。
---

# 正确性先于速度

覆盖改动影响的 shape、tail、offset、重复调用、状态续接、EOS、取消、错误、fallback、prefix、mixed 和 speculative 行为。候选不得修改 reference、输入、容差或验收门槛。
