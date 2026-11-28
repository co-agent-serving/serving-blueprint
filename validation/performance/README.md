# 性能验证

读取 `TASK_INPUT.workload` 和 `TASK_INPUT.performance`。固定请求矩阵、采样、prefix cache、warmup、重复次数、统计量、P/D 模式和资源分母。逐点检查 TTFT/TPOT，不能使用吞吐覆盖失败指标。

Serving Benchmark 的阶段资料位于 [`serving-benchmark/`](serving-benchmark/README.md)，包括合同预检、固定长度场景、AIPerf、AgentX 轨迹和结果分析。
