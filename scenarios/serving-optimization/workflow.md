# Serving 优化工作流

## 入口

已有 PyPTO Serving 需要改善 TTFT、TPOT、ITL、吞吐、goodput、容量、稳定性或资源成本时进入本流程。

## 阶段

1. 读取 `TASK_INPUT`、源码、权重、runtime、拓扑、请求和验收合同。
2. 建立通过正确性门禁的原始服务 baseline。
3. 使用 vLLM-Ascend 或任务指定实现建立匹配对照。
4. 运行 validation/serving/ 的静态和运行时检查，确认候选服务仍支持输入要求的 API、CLI、metrics、生命周期和 serving 特性。
5. 读取 Serving Profile 设计、diagnostics/pypto-serving-profiling.md、diagnostics/e2e-trace.md 和当前症状对应的诊断。
6. 按固定 warmup 启动 bounded profile window，生成 serving trace 和每个实际 rank 的 Simpler Host STRACE。
7. 检查 trace 完整性，关联请求、batch、invocation、rank、device 和 task，形成一个可证伪的瓶颈假设。
8. 从通用 serving 设计或 PyPTO kernel 优化技能中选择一个与瓶颈匹配的机制。
9. 在隔离编辑面实施一个候选。
10. 运行受影响的 correctness、state、capacity、failure regression 和 validation/serving/ 特性回归。
11. 关闭诊断插桩，在原请求合同上做 clean A/B。
12. 接受、拒绝、回滚或记录未决状态。

## Serving 与 Kernel 交接

Serving trace 和设备证据都指向算子时，进入 [PyPTO Kernel 优化技能](../../skills/opt-pypto-kernel/SKILL.md)。局部 kernel 收益必须回到完整 serving 请求合同测量。

## 性能测评

需要正式 serving benchmark 时，依次完成合同和 P/D 预检、固定长度开发验证、AgentX 或任务指定轨迹、结果分析、候选优化、轨迹复测和端到端验收。正式 benchmark 关闭诊断插桩。

## 证据

每次尝试记录 Blueprint commit、Task input hash、源码和 runtime 身份、假设、profile 窗口、代码修改、正确性、性能、资源和决定。证据不足时使用 `inconclusive` 或 `unfinished`。
