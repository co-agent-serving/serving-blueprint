# Model Specific

本目录保存模型架构和模型执行知识。内容回答模型结构如何影响权重、状态、batch、cache、sampling、并行和 kernel 合同。

## 当前主题

- `attention-execution.md` 保存 attention、head sharing、mask、KV 和执行布局。
- `moe-execution.md` 保存 MoE routing、expert placement、dispatch/combine 和负载平衡。
- `quantization.md` 保存 dtype、packing、scale、checkpoint 和硬件支持边界。
- `speculative-length.md` 保存 draft、verify、接受/拒绝、状态回滚和 speculative positions。
- `context-policy.md` 保存上下文长度、位置编码、page table 和 cache policy。
- `layer-batching.md` 保存按层 active row、权重复用和 prefill/decode batch。
- `device-sampling.md` 保存设备采样、logits ABI 和最小 Host 回传。
- `adapters.md` 保存模型 adapter、权重和 runner ABI。

## 使用规则

先确认目标 checkpoint、模型 family、权重布局、dtype、并行拓扑和实际 runtime 能力，再选择模型方法。模型名称相同、权重版本不同或 execution mode 不同的结果不能直接合并。

模型方法必须回到服务级请求、状态、准确率和性能合同。模型级局部收益不能直接写成 TTFT/TPOT 收益。
