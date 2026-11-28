# 模型生成工作流

1. 核对 `TASK_INPUT` 中的模型目录、权重分片、tokenizer、拓扑和服务合同。
2. 从 `references/engines/` 分析 vLLM、vLLM-Ascend、SGLang、TensorRT-LLM 和 pypto-serving 的模型入口、权重加载、状态和 sampling 路径。
3. 根据 checkpoint 选择 Embedding、Attention、FFN 和 Draft 文档，填写逐层组件、权重形状、每请求状态与恢复边界。有投机路径时补充验证及提交规则。[模型架构索引](../../domains/model-specific/README.md)
4. 用逐层组件表和状态表形成模型 ABI，记录权重布局、执行入口、动态 B/R、rank 映射和实际支持的执行能力。[PyPTO 执行设计](../../domains/pypto-serving-design/README.md)
5. 实现最小可运行网络与 correctness harness。以真实权重和目标 runtime 编译模型，接入 ModelRunner 和 DistributedWorker，验证同步前向、短生成、状态续接和错误清理，记录设备执行证据。
6. 用[通用推理服务设计](../../domains/serving-system-design/README.md)接入 HTTP/SSE、batch、cache 和输入指定功能，验证普通与流式请求。需要设备异步下发时，沿用已验证 ABI，实现延迟绑定、有界在途执行和结果回收，并提交与同步路径的输出及状态对照。
7. 按 [validation](../../validation/README.md) 保存正确性和执行证据。建立 PyPTO 和 vLLM-Ascend baseline。
8. 转入 `scenarios/serving-optimization/workflow.md`。
