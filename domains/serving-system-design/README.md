# Serving System Design

本目录保存 LLM 推理服务的通用系统设计方法。它描述服务合同、请求生命周期、API、调度、内存、缓存、测量和交付边界，适用于不同 serving engine 和硬件平台。

## Agent 使用顺序

```text
冻结服务合同
→ 识别请求/调度/资源症状
→ 选择本目录对应机制
→ 读取 pypto-serving-design 的实现边界
→ 用 validation/performance 做同合同测量
```

## 知识分区

- `measurement/` 保存测量合同、关键路径、成本下界和 profiling 证据。
- `api-output/` 保存 HTTP/SSE、增量输出、tokenization、结构化输出、响应缓存和 backpressure。
- `scheduling/` 保存 continuous batching、prefill budget、admission 和 deadline fairness。
- `memory/` 保存 buffer lifetime、memory pooling、硬件容量、metadata 和传输重叠。
- `delivery/` 保存 artifact identity、平台健康、warmup/cache 和 weight loading。

## 设计合同

每个服务设计必须明确模型、权重、tokenizer、请求 API、普通/流式输出、sampling、EOS、停止、取消、并发、到达率、prefix reuse、chunk、拓扑和资源预算。

execution batch、HTTP 并发、在途请求、verification 行、DP replica 和编译 bucket 分别记录。Host 时间、whole-graph device 时间、kernel/PMU 时间和理论估算分别标注。

## 关联目录

- `../pypto-serving-design/` 负责 PyPTO Serving runtime、状态和分布式实现边界。
- `../model-specific/` 负责模型结构、attention、MoE、量化和 speculative execution。
- `../pypto-kernel-optimization/` 负责 PyPTO DSL 和算子优化。
- `../../diagnostics/` 负责把现象转成可证伪的瓶颈假设。
- `../../validation/performance/` 负责性能合同和 benchmark 方法。
