# 模型生成工作流

1. 核对 `TASK_INPUT` 中的模型目录、权重分片、tokenizer、拓扑和服务合同。
2. 从 `references/engines/` 分析 vLLM、vLLM-Ascend、SGLang、TensorRT-LLM 和 pypto-serving 的模型入口、权重加载、状态和 sampling 路径。
3. 形成模型结构、权重布局、动态 B/R、P/D 模式和状态 ABI 摘要。
4. 先实现最小可运行网络和 correctness harness。
5. 通过短生成、普通请求、流式请求、状态续接和错误清理检查。
6. 接入真实 PyPTO runtime、DistributedWorker、HTTP/SSE、batch、cache 和输入指定功能。
7. 建立 PyPTO 和 vLLM-Ascend baseline。
8. 转入 `scenarios/serving-optimization/workflow.md`。
