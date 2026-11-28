# 参考引擎源码

本目录保存 serving 生成、迁移和性能分析所需的固定源码参考。每个目录是 Git submodule，父仓库通过 `.gitmodules` 和 gitlink 固定版本。

| 引擎 | 用途 |
| --- | --- |
| `vllm/` | 通用 serving、调度、KV cache、sampling 和 benchmark 参考 |
| `vllm-ascend/` | Ascend 后端和 vLLM-Ascend 对照参考 |
| `sglang/` | Radix cache、runtime、调度和结构化输出参考 |
| `TensorRT-LLM/` | TensorRT-LLM runtime、模型和性能实现参考 |
| `pypto-serving/` | PyPTO Serving 模型、runtime、状态和服务入口参考 |

初始化所需源码：

```bash
git submodule update --init --checkout references/engines
```

参考源码只用于分析、迁移和对照。最终服务包不把这些目录作为运行时依赖打入交付物。
