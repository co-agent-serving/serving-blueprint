# 参考资料

根目录 `workflow.md` 负责 Task 路由和必要约束。详细方法按任务阶段按需读取。

- `serving-optimization-catalog.md` 汇总服务系统设计、环境栈、benchmark、AISBench、端到端 profiling、状态、缓存、调度、通信和权重方法。
- `kernel-optimization-catalog.md` 汇总 25 个 PyPTO kernel 优化机制及其适用条件、证据和验证要求。
- `measurement-and-profiling.md` 汇总 baseline、计时边界、trace、PMU、simulator、样本和候选决策合同。
- `validation/performance/serving-benchmark/` 按阶段保存 AIPerf/AgentX、固定长度场景、轨迹回放和结果分析资料。
- `engines/` 保存 vLLM、vLLM-Ascend、SGLang、TensorRT-LLM 和 pypto-serving 的固定源码参考。

通用服务知识仍按 `scenarios/`、`diagnostics/`、`domains/`、`implementations/`、各场景 `workflow.md` 和 `validation/` 维护。参考目录负责跨目录路由和 PyPTO 专项方法，避免在场景文件中复制同一套流程。
