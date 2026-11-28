# Serving 优化工作流

## 入口

已有 PyPTO Serving 需要改善 TTFT、TPOT、ITL、吞吐、goodput、容量、稳定性或资源成本时进入本流程。

## 阶段

1. 读取 `TASK_INPUT`、源码、权重、runtime、拓扑、请求和验收合同。
2. 建立通过正确性门禁的原始服务 baseline。
3. 使用 vLLM-Ascend 或任务指定实现建立匹配对照。
4. 读取 `diagnostics/pypto-serving-profiling.md`、`diagnostics/e2e-trace.md` 和当前症状对应的诊断。
5. 将请求、batch、invocation、rank、device 和 task 关联起来。
6. 从 serving system design 或 PyPTO kernel domain 选择一个机制。
7. 在隔离编辑面实施一个候选。
8. 运行受影响的 correctness、state、capacity 和 failure regression。
9. 关闭诊断插桩，在原请求合同上做 clean A/B。
10. 接受、拒绝、回滚或记录未决状态。

## Serving 与 Kernel 交接

只有 serving trace 和 device evidence 都指向 operator，才进入 `domains/pypto-kernel-optimization/`。局部 kernel 收益必须回到完整 serving 请求合同测量。

## 性能测评

需要正式 serving benchmark 时，依次完成合同和 P/D 预检、固定长度开发验证、AgentX 或任务指定轨迹、结果分析、候选优化、轨迹复测和端到端验收。正式 benchmark 关闭诊断插桩。

## 证据

每次尝试记录 Blueprint commit、Task input hash、源码和 runtime 身份、假设、profile 窗口、代码修改、正确性、性能、资源和决定。证据不足时使用 `inconclusive` 或 `unfinished`。
