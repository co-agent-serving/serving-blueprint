# 外部仓库参考实现

本目录只保存外部仓库的固定源码参考和对应的源码地图。当前参考实现位于 `engines/`，通过 `.gitmodules` 和 gitlink 固定版本。

| 参考仓库 | 用途 |
| --- | --- |
| `engines/vllm/` | 通用 serving、模型执行、调度、KV cache 和 sampling 参考 |
| `engines/vllm-ascend/` | Ascend 后端和 vLLM-Ascend 对照实现 |
| `engines/sglang/` | runtime、Radix cache、调度和结构化输出参考 |
| `engines/TensorRT-LLM/` | TensorRT-LLM runtime、模型和性能实现参考 |
| `engines/pypto-serving/` | PyPTO Serving 模型、runtime、状态和服务入口参考 |

初始化参考仓库：

```bash
git submodule update --init --checkout references/engines
```

方法、诊断、操作流程、性能合同和验证脚本分别位于 `domains/`、`diagnostics/`、`skills/`、`scenarios/` 和 `validation/`。外部源码只用于分析、迁移和对照，最终服务包不把这些仓库作为运行时依赖打入交付物。
