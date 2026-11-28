# Serving System Design

本领域描述模型服务的接口、状态、调度、缓存、采样、拓扑和交付合同。它帮助 Agent 从服务症状选择候选机制，并绑定到可验证的请求、状态和资源证据。

## 先冻结的事实

- 模型、权重、tokenizer、runtime、设备和拓扑
- 普通/流式 API、sampling、EOS、停止、取消和错误
- execution batch、HTTP 并发、在途请求和有效 batch
- unified 或 separate P/D 模式
- KV、prefix、递归、卷积和 speculative state 的所有权与生命周期
- TTFT、TPOT、ITL、吞吐、goodput、容量和资源目标

## 主要卡片

- `../../domains/03-scheduling/continuous-batching.md`
- `../../domains/03-scheduling/prefill-budget.md`
- `../../domains/04-runtime/host-device-overlap.md`
- `../../domains/06-state/paged-kv.md`
- `../../domains/06-state/prefix-state-budget.md`
- `../../domains/07-model-execution/device-sampling.md`
- `../../domains/11-distributed/pd-balance.md`
- `../../diagnostics/pypto-serving-profiling.md`
- `../../diagnostics/state-maintenance.md`

## 验证

服务候选必须回到原始请求合同，覆盖状态、边界、资源、错误和正式 clean benchmark。理论缓存命中、单次计时和 Host wait 不能替代完整服务证据。
