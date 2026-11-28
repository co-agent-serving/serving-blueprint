# vLLM-Ascend 低分诊断与性能基线

先完成本轮改动相关的定向状态检查和短中英文生成，随后采集性能基线并优化；每轮不强制60题。性能达到 `TASK_INPUT.performance` 目标后，再用AISBench评测 `TASK_INPUT.accuracy.dataset_config` 的冻结60题，通过后才进入完整split终验。两次精度评测的输出上限读取 `accuracy.max_out_len`，门槛读取 `accuracy.score_threshold_percent`；样本和评分合同保持冻结。vLLM-Ascend用于同样本范围的低分诊断及性能基线，不作为必须逐张量对齐的整网golden。Torch CPU小算子/单层对比仅按需诊断；旧对照、成绩和失败证据保留，未跑数据集的性能候选不宣称最终质量通过。


generate和upgrade采用同一合同。upgrade原始服务的历史成绩和诊断性能不能代替当前权重、环境栈、入口及负载下的重新测量。基线版本以manifest配对提交及实际包为准；输入指定 `performance.baseline_version` 时三者必须匹配，不自动换版本。

## 低分时的同样本范围对照

1. 先确保 PyPTO 的 AISBench 运行有效：服务真实使用目标权重和 PyPTO NPU 入口，当前阶段的样本范围（预检为冻结60题，终验为完整split）、样本数、请求错误、答案提取与summary总分都可核对。无有效分数时先修复服务或评测配置并按原冻结口径重跑，不能将基础设施故障当作模型低分。
2. 当有效总分低于 `TASK_INPUT.accuracy.score_threshold_percent` 时，使用相同模型 revision、数据集及split和完全相同的样本ID集合、AISBench数据集配置、prompt/chat template、few-shot、greedy 采样、输出 token 上限、答案提取器和评分器运行 vLLM-Ascend。PyPTO 与 vLLM-Ascend 都由用户的 `deployment.pypto_env_script` 激活同一个模型运行环境；AISBench 仅作为独立 HTTP 客户端。按现场规定分别分配设备，保存服务命令、环境与权重身份、逐题预测和成绩。
3. 逐题对比双方的正确/错误集合和原始生成文本，区分模型实现偏差、模板/截断/采样/停止规则差异以及答案提取误差。根据错题症状检查权重映射、模板/停止规则、状态续接和真实NPU执行；需要时选用Torch CPU小算子/单层、FP32/FP64数学参考或vLLM-Ascend logits、hidden及逻辑状态探针定向诊断，不预设工具顺序。保留旧参考/阈值与失败证据，不要求浮点张量逐项相等，也不将CPU特有分块舍入作为生产计算目标。
4. PyPTO 低于 `TASK_INPUT.accuracy.score_threshold_percent` 时，无论 vLLM-Ascend 得分高低，精度门槛都保持未通过；如果两者都低，优先核对数据集配置、模型能力、上下文长度、prompt 与答案提取。保存原因分析和重新评测命令。

## 服务性能基线与优化门禁

候选评估前冻结各负载点用于判定的统计量（如 mean/p50/p95）、聚合方式、预热和重复次数、实际输入/输出 token 计数，以及双方prefix cache开启、公共前缀预热和实际命中状态；分别比较每个必需指标，不能用全局平均掩盖失败负载点。吞吐容量用闭环并发扫点；绝对延迟 SLO 若需开放到达负载，先明确速率和测量窗口。

在线测量必须读取本仓 `validation/performance/README.md`、`diagnostics/serving-benchmark.md` 和 `scenarios/serving-optimization/workflow.md`，使用相同版本 `vllm bench serve` 客户端和冻结请求集分别访问两个服务。客户端版本和引擎参考 commit 须可核对，更新前检查兼容性。prompt长度计入真实chat模板，固定tokenizer/thinking、采样、MTP方法/候选数、容量、前缀预热与清理方式；基线保留正常生产优化并记录graph/async等开关，不能用关闭MTP或降低负载的版本替代。

性能矩阵完全按TASK_INPUT展开三列表或逐行performance_cases，不增加其他长度、并发或缓存状态测试点。正式测试使用stream=true及performance_sampling_index对应采样；每点按输入重复，latency_statistics每项取各轮测量值中位数后逐点比较。只测prefix cache开启场景，`workload.prefix_cache_enabled` 必须为true；公共前缀长度读取 `workload.shared_prefix_tokens`，固定公共前缀和不同尾部，双方等价预热后统计。不得添加cold扫描、关闭缓存或复用完整答案。缓存开启不保证每个请求命中，须报告实际命中率与复用token。capacity_cases单独验证长度/容量，不扩成性能矩阵。

固定长度性能负载可使用双方支持的ignore_eos选项；生产与精度评测仍须遵守EOS。若接口/客户端不支持，先冻结等价且可执行的方法，不以短输出掩盖长输出性能。SSE事件可能含多个MTP token，须核对最终token计数；使用同一客户端计算定义并披露成块输出对测量的影响，不能对候选另用有利公式。

流式客户端的 TTFT 从请求发出计至首个实际生成 token/有效内容到达，忽略仅含 role、空 delta、心跳、usage 或终止标记的事件。TPOT 按冻结口径使用首个到最后一个生成 token 的时间差除以实际生成 token 数减一；不足两个 token 时无有效 TPOT。仅有文本片段的 SSE 不代表每个事件恰好一个 token，须保存原始事件及可核对的 token 数；ITL 与 TPOT 分开报告。普通非流式 HTTP 响应无法直接提供客户端 TTFT/TPOT，须对相同负载增加流式测量或提供双方可比的 token 时间证据，不能用完整响应时间、服务端排队时间或 role 事件冒充。

1. 定向状态与短中文/英文生成通过后，使用同一模型 revision、权重、拓扑、采样、停止规则、预热、并发、缓存策略和请求矩阵启动 vLLM-Ascend。本步骤只采服务性能，不要求60题证书；60题和完整split均留至性能达标后。保存服务命令、环境、设备、逐请求时间戳、首token时间、token数、错误、资源和原始日志。
2. 计算并冻结 vLLM-Ascend 的 TTFT、TPOT/ITL、端到端 p50/p95/p99、输出 token/s、成功率和缓存命中率。`TASK_INPUT.performance.required_metrics` 必须包含 TTFT 和 TPOT；性能基线必须有足够样本，不能只用单次请求。
3. 对 PyPTO 做优化。host 侧可参考 `pypto-serving` 的异步调度、流水、continuous batching 和 KV/cache 实现；模型算子侧可使用 `pypto-lib` 相关 skill 及已有模型的融合、布局和 kernel 优化方法。每轮优化都用同一 workload 重测并保留前后数据。
4. 每个必需TTFT/TPOT指标须满足 `PyPTO latency <= TASK_INPUT.performance.max_slowdown * vLLM-Ascend latency`；吞吐只作对照，不替代延迟门禁。未达标继续优化，不默认跑60题或完整split；必要状态和短生成仍需通过，不能用错误输出的速度选优。
5. 性能达标后，在同一制品上先执行冻结60题，再执行AISBench完整split，两轮成绩均须达到输入精度门槛。若精度失败修复了生产路径，先重验受影响状态/短生成和性能，性能达标后再执行60题及完整split。性能阶段不要求每个新候选先重跑60题，旧版本精度也不能证明新版本通过。

模型执行 batch 的正确性与实际执行证据另按 `workflow.md` 的“模型执行多 batch 硬门禁”逐入口、逐 `model.execution_batch_sizes` 档位验收。服务基线仍按相同外部请求矩阵和资源比较，不把 HTTP 并发、DP 总容量或静态 bucket 当作有效模型 batch；报告两边实际 batching 行为和 prefix cache开启及实际命中状态，不能用较小 batch 的轮转容量测试替代模型执行档位验收。

unified按model_fwd验证纯P/纯D/混合批，separate分别验证两个入口；基线只比较等价外部服务负载，不要求双方内部图完全相同。只有一套授权设备时，两服务和候选正式测量须串行；只停止本任务拥有的竞争进程，不操作其他用户任务。

记录两侧生效的 prefill chunk 阈值、每轮 token 预算和实际有效 chunk；PyPTO 的 `--long-prefill-token-threshold` 必须真实生效。chunk 调整属于内部执行策略，不能更改外部请求长度、并发或输出规则；按冻结合同说明两侧设置与差异。已冻结的输入、采集器或shape/状态验证随候选变化时，先通过公开协议修订并保留旧证据，不在正在计时的服务上修改参数或原地覆写旧基线。
