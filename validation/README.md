# 验证

本目录提供 serving spec、推理服务特性、正确性、性能、profiling 和交付检查。真实模型、权重、runtime 和设备通过 `TASK_INPUT` 或命令行参数传入。

## 验证顺序

```text
spec 和外部资源预检
→ smoke correctness
→ 状态和请求生命周期
→ serving 特性验证
→ baseline/对照
→ profiling 结构检查
→ clean performance
→ accuracy
→ 独立部署
```

诊断插桩不能用于正式性能成绩。所有正式结论绑定同一最终制品和输入合同。

## 目录

- `serving/` 验证交付包的 manifest、启动参数、服务生命周期、HTTP/SSE、`/metrics` 和 serving 行为。CLI 检查覆盖调度参数与 spec 中配置的 TP、DP、EP 并行度。命令入口、参数映射和报告用法见 [Serving 特性验证](serving/README.md)。
- `accuracy/` 保存准确率执行和比较入口。
- `performance/` 保存 benchmark 合同和 vLLM-Ascend 对照说明。
- `profiling/` 保存 trace 结构检查入口。
- `scripts/` 保存 spec 预检和证据处理工具。
- Blueprint 自身的合同和结构自测从仓库根目录运行 `python -m unittest discover -s tests -v`。
