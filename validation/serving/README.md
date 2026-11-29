# Generated Serving Validation

本目录验证自动生成的推理服务是否完整实现了 TASK_INPUT 要求的 serving 特性。它使用外部生成服务、外部模型、PyPTO runtime 和设备资源，不把这些实体资源写入 Blueprint。

## 验证层次

| 层次 | 内容 | 设备要求 |
| --- | --- | --- |
| static | manifest、启动命令、CLI 参数和 feature mapping | 不需要 |
| runtime | 服务启动、health、models、completion、SSE、metrics 和 shutdown | 需要目标 runtime |
| behavior | chunked prefill、batch、mixed P/D、prefix cache、async 和限制参数 | 需要目标 runtime，部分检查需要 profile trace |

## 入口

生成服务目录需要包含 serving_manifest.yaml。执行：

~~~bash
python -m validation.serving.run_serving_validation \
  --spec "$TASK_INPUT" \
  --service-root "$DELIVERY_DIR" \
  --manifest "$DELIVERY_DIR/serving_manifest.yaml" \
  --output "$EVIDENCE_DIR/serving-validation.json"
~~~

验证结果使用 passed、partial 和 failed。required feature 的静态声明、CLI、运行时或 profile 证据缺失时任务失败。

生成包的 serving_manifest.yaml 至少包含：

~~~yaml
schema: 1
service:
  command: ["./bin/serve"]
  host: 127.0.0.1
  port: 8000
  startup_timeout_seconds: 120
  shutdown_timeout_seconds: 30
  model_name: example-model
  endpoints:
    health: /health
    models: /v1/models
    chat_completions: /v1/chat/completions
    metrics: /metrics
features:
  supported: [http, sse]
~~~

service.command 是可执行的 argv 列表。./ 路径相对于生成服务目录，$ 加 {SERVICE_ROOT} 可用于显式引用该目录。features.supported 必须覆盖输入 YAML 的 required 集合，并且不能包含 disabled 集合。

## 启动参数

验证器检查 `--help` 是否列出 `--long-prefill-token-threshold`、`--max-num-batched-tokens`、`--max-num-seqs` 和 `--max-model-len`。输入 YAML 中配置的部署参数会传给服务。

| 输入字段 | `--help` 中应列出的参数 | 启动 argv 兼容别名 |
| --- | --- | --- |
| `deployment.tp` | `--tensor-parallel-size` | `--tp` |
| `deployment.dp` | `--data-parallel-size` | `--dp` |
| `deployment.ep` | `--expert-parallel-size` | `--ep` |

配置了对应字段时才检查该并行参数，包括并行度为 `1` 的情况。并行度必须是正整数。验证器补齐启动命令中缺少的并行参数，保留值一致的长参数或别名。manifest 与输入 YAML 的值冲突时，报告 `cli.parallel_sizes` 失败并终止验证。

`--static-only` 执行 manifest 和 CLI 检查。完整验证以相同参数启动服务并进行请求探测。实际 rank 拓扑与并行执行还需通过目标环境中的设备证据核对。

## 检查范围

- 服务提供 health、models、completion、chat completion、SSE 和 metrics。
- metrics 返回 request、token、queue、running、TTFT、ITL、TPOT 和 e2e 相关语义。
- chunked prefill、continuous batching、mixed P/D 和 asynchronous scheduling 有行为或 profile 证据。
- prefix cache、KV cache 和 speculative decoding 按 spec 中的 required feature 执行相应检查。
- 服务可以在测试结束后停止并释放进程资源。

正式性能仍由 validation/performance/ 和 clean benchmark 负责。profile trace 只用于验证 serving 行为和形成瓶颈假设。
