# 约束输出

成熟度：`outline`。证据为源码审阅与设计假设，未做设备验证。本条目描述候选空间和验证方法，不把任何机制设为所有模型的默认配置。

## 约束输出要解决什么

采样器把模型分数变成已选择 token，约束输出在此基础上再限制"哪些 token 可以被选中"。它与 temperature、top-k 的区别有三点：约束由请求携带、跨步带状态、并且必须与实际被接受的 token 保持一致。采样顺序、stop 分层和 detokenize 边界见 [采样、输出和 detokenize](sampler.md)。

## 约束分类

分层判据取决于约束本身能否化为"每步每行一个词表掩码"，而不是取决于模型。

| 约束类型 | 可化为每行词表掩码 | 需要 host 控制流或额外状态 | 典型层 |
| --- | --- | --- | --- |
| 语法（JSON Schema、regex、CFG、EBNF、structural tag） | 是 | 否 | device |
| 单词 stop、EOS 禁止、`min_tokens` | 是 | 否 | device |
| 禁用 token、`bad_words` | 是 | 否 | device |
| `logit_bias`、允许 token 白名单（枚举、标签集） | 是 | 否 | device |
| 多 token stop 序列 | 否（需要跨 token 或文本前瞻） | 是 | host |
| repetition / frequency / presence penalty | 否（需要 token 历史） | 是 | host，除非 kernel 持有计数 |
| token 预算、thinking 预算 | 否（计数并中途切换约束） | 是 | host |
| token healing、jump-forward | 否（tokenizer 边界、强制接受多 token） | 是 | host |
| 输出后 schema 校验、修复、拒绝 | 不适用 | 是 | host，生成之后 |

语法引擎之间的差异在于"怎么算掩码"（XGrammar 预计算压缩 FSM，llguidance 逐 token 解析，Outlines 做 FSM 转移，llama.cpp 用 GBNF），但它们都输出每行掩码。因此**引擎选择与 device/host 分层无关**。

## 统一抽象

一个约束 = 每步每行一个词表掩码，加上可选的每行标量（启用标志、剩余预算等）。

- host 负责**算**掩码：单一真源、引擎无关、可以在 CPU 上独立测试。
- 掩码的**应用**有两条路径：device（图内，采样前）或 host（回退）。

## 分层判据

1. 能化为单步每行掩码的约束，才进入 device 候选。
2. 需要跨 token 前瞻、计数、历史或 tokenizer 边界的约束，留在 host。
3. 能力按（约束类型 × 执行器 × K）声明，不按模型声明。不支持的组合在流式响应开始前拒绝，报错点名约束类型和配置。
4. 分派按请求，不按 batch。一个带约束的请求不应让同 batch 的其他请求失去 device 采样，也不应排空在途 decode。

## 状态与不变量

约束状态属于生成状态，随请求释放，不应泄漏到复用同一 slot 的下一个请求。

1. 约束状态只按实际被接受的 token 推进；规划必须可回滚。
2. 投机步的掩码行数为 `1 + 候选数`，并在首个违规行处截断，被拒绝的候选不得推进状态。
3. 允许集合为空时不得让整个 decode step 失败：要么回退 host 层，要么只失败该请求。
4. 引擎对不支持的关键字会欠约束（XGrammar 倾向放过，llguidance 倾向拒绝编译）。约束解码只保证语法，不保证语义，因此输出后按原始 schema 校验并给出明确拒绝路径，属于合同的一部分。
5. device 与 host 两条路径对同一 schema 和 seed 必须产生相同的 token 序列。这是保持两层可互换的一致性测试。

## 正常、取消与失败

- 不支持的组合在流式响应头发出之前拒绝。
- 允许集合为空按上面的不变量 3 处理，不静默产出非法 token。
- 取消、失败和超时都要释放约束状态与相关缓冲。

## 成本

- host 算掩码的 CPU 时间；按 schema 编译的一次性开销；掩码的 host 到 device 传输。
- 最大的性能风险是混跑降级：batch 级 fallback 会让非约束请求一起走同步路径。

## 验证

- 一致性：同一 schema 与 seed 在 device 与 host 两条路径上逐 token 一致。
- 混跑：1 个约束请求加 N 个非约束请求，不排空在途 decode，不禁用邻居的 device 采样，并报告相对同形状非约束基线的 TPOT 差。
- 边界：空允许集合、投机截断、跨步状态累积、流式与非流式的最终 token 序列一致。
- 引擎：记录每个引擎对不支持关键字的行为，并在输出后校验器里兜住。

## 违反不变量的现象

| 现象 | 可能的违反点 |
| --- | --- |
| 结构合法但字段值不合法 | 缺少输出后校验，或引擎欠约束未被记录 |
| 投机路径出现非法 token | 首个违规行未截断，或状态按被拒绝的候选推进 |
| 混跑吞吐明显下降 | 分派是 batch 级 |
| 报错只说"需要 K0" | 能力按模型声明，而不是按约束类型声明 |

## 来源与证据范围

- pypto-serving issue #473（统一抽象与两层合同）、#468（A5 device 实现）、#330（API 层跟踪）、PR #470（A3 host 实现，OPEN）。
- 源码审阅范围：pypto-serving `main` = `23f69c6`，pypto-lib `e8c4273b8`。
- 本条目没有设备验证结果。PyPTO 侧的落地边界见 [约束输出（PyPTO 落地）](../../pypto-serving-design/model-integration/constrained-output.md)。
