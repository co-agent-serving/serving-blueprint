# 优化领域

本目录只保留四个知识域。Agent 先从场景 workflow 选择知识域，再读取其中的主题文件和关联 validation。

- `serving-system-design/` 保存 LLM 推理系统的通用设计方法，包括测量、API、调度、内存和交付。
- `pypto-serving-design/` 保存 pypto-serving 的 Engine、Scheduler、Worker、Runner、状态和分布式设计抽象。
- `model-specific/` 保存 attention、MoE、量化、speculative、上下文和模型执行知识。
- `pypto-kernel-optimization/` 保存 PyPTO DSL、编译、算子、设备资源和通信优化方法。

每个知识条目说明适用条件、前置观测、候选动作、代价、反例、正确性验证、性能验证和证据范围。内容完整度与设备验证状态分别记录。
