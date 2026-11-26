---
id: "val-accuracy-evaluation"
kind: "validation"
status: "complete"
evidence_level: "source-reviewed"
reviewed_on: "2026-11-26"
related: ["diag-accuracy-state", "diag-serving-benchmark", "wf-pypto-optimization", "val-serving-e2e"]
tags: ["accuracy", "numerical", "state", "distributed", "dataset", "serving"]
---

# 模型到 Serving 的分层精度验收

本规则适用于模型接入、迁移、量化和优化。按任务选择适用层，明确未覆盖项，
不预设模型结构、量化格式、设备或并行拓扑。内容完整不代表候选已通过验收。

## 合同和层级

事前冻结 source、编译制品、工具链/runtime、checkpoint/weights、config、
tokenizer/processor、模板、拓扑、输入、状态、reference 和阈值。
对 baseline/candidate 使用同一合同；reference、输入、容差、答案提取器和
评分口径不能为了候选通过而改变。

| 层级 | 必查内容 | 通过条件与边界 |
| --- | --- | --- |
| 身份与接口 | 制品/hash、参数方向、shape/dtype/layout、有效长度、权重映射 | 候选身份与接口合同匹配；编译成功不证明数值正确 |
| 算子数值 | 独立 reference、真实设备 callable、误差分布、边界输入 | 每个输出满足事前比较器；不能只看进程 exit 0 |
| 层与模型组合 | 真实权重、中间激活、层边界、完整 prefill/decode logits | 逐级定位首个差异；局部通过不替代完整组合验证 |
| 状态与分布式 | 多调用续接、cache/page/slot、状态隔离、路由和归约 | 指定状态及 rank/group 合同通过；不适用机制明确标注 |
| 真实模型生成 | 完整输入处理、sampling、EOS、逐步 token 与返回状态 | 多请求 smoke 和有界 reference 对照通过；短生成不等于数据集准确率 |
| Serving 端到端数据集分数 | 实际部署入口、完整请求/响应链、固定数据集和评分器 | 分数、分母、完成率和错误/截断均满足合同；离线模型分数不能替代 |

通常先验证较低层再扩大范围；任务可调整阶段顺序，但须事前记录。
正确性和服务质量门禁未通过，不能仅凭性能收益采用候选。

## 数值与 reference

- 同时检查原模型数学语义和设备仿真 golden。kernel 与 golden 可能共享
  同一遗漏，二者一致不能单独证明原模型等价。用独立实现、解析输入或
  更高精度 probe 复核关键边界；高精度结果也不自动替代原模型的舍入语义。
- 冻结运算顺序、累加 dtype、公共 cast/rounding 边界、饱和和特殊值策略。
  按实际格式检查 quant/dequant、scale/offset、分组、packing、转置和 layout；
  不擅自增删中间舍入或改变归约顺序。
- 按输出选择原 `atol`、`rtol`、error-ratio 或 exact comparator。记录
  absolute/relative error、rel-L2、cosine、percentile 和异常点比例；误差分布
  是诊断，不能替代通过门。整数 metadata、索引和未修改区域按合同精确比较。
- 覆盖 zero/one/max active extent、tail、非零 offset、量化 tie、有限极值，
  以及合同允许的 signed zero、NaN/Inf、subnormal。检查 actual/reference 的
  shape、dtype、finite 策略和独立存储，避免比较器隐式 cast 隐藏差异。
- 除固定 seed 的合成输入外，使用真实权重和代表性激活分布。发现差异时
  按依赖顺序抓取少量 intermediate，保存首个差异及其输入，不从最终文本
  直接猜测原因。修改 golden 必须有独立语义依据并重验受影响层。

## 状态和分布式验证

每个 case 保存 pristine initial、actual、reference 和 metadata；reference
独立推进其历史状态，不能把候选前一步的输出当作唯一 oracle。单调用、分阶段
和独立多调用 reference 各说明覆盖范围，不能相互冒充。

验证 prefill→decode、chunk continuation、不同 active extent、page/slot 边界、
A→B→A、污染前一请求状态后重放，以及取消、失败和资源回收后的 slot reuse。
区分预期修改与必须保留的区域。每次调用立即保存独立 capsule，后续 callback
不能覆盖或别名引用旧证据；保存前后复查 hash，值指纹不等于完整存储字节证明。

适用时检查 TP group isolation、DP replica 一致性、EP expert ownership、
zero-active rank 的对端服务、exact route/count、mask 和 reduction tail。
相同输入下副本一致只是分布式内部一致性，不能替代独立正确性 reference。
同时检查真实设备执行、每个输出 gate、状态提交、owner/free 和正常清理。

## 真实生成与诊断 prompt

使用 checkpoint 配套的输入处理和模板，记录渲染 bytes、prompt IDs、输入长度、
生成 IDs/text、finish reason、EOS/stop、usage、实际调用数和逐步状态。
plain completion、chat、多模态输入和 thinking mode 各自绑定合同；仅比较任务
适用的格式，不要求所有模型支持同一组 prompt。

选择可检查的事实、算术、语言续写和状态场景，检查正常停止、长输出、重复和
截断。自由生成按原 sampling/EOS/预算运行；teacher-forced 固定前缀仅用于
数值定位，明确标为诊断，不能充作自由生成或数据集评测结果。输出貌似合理、
自然 EOS 或 CLI0 都只是 smoke 事实，不能推出原模型 parity 或数据集分数。

## Serving 端到端数据集评分

### 固定评测合同

冻结数据集名称/version/split、sample IDs 与顺序、gold labels、few-shot、模板、
输入预处理、thinking、sampling/seed、EOS/stop/max output，以及 evaluator、
answer extractor/normalization、scorer 版本、指标、聚合权重和通过阈值。
如使用 judge，还要绑定 judge 模型/版本、提示词、参数、重复次数和评分记录。

指定绝对质量目标和允许的 baseline 分数退化量；指标方向、随机性处理及重复
统计事前确定。固定子集用于快速回归，通过后执行合同要求的完整数据集。
子集分数不能作为完整数据集结论，baseline 不可比时明确限制。

### 通过真实服务路径发请求

从评测客户端调用待交付服务的实际 API，覆盖输入模板/processor、tokenization、
调度/batching、模型执行、状态/cache、sampling、detokenization、响应组装和
客户端答案提取。不要绕过服务端直接调用离线模型后宣称 serving 精度通过。

绑定服务 source/镜像、启动配置、模型路由、量化、拓扑、API schema、实际输入
编码和 response schema。记录客户端 concurrency、到达模式、服务端有效 batch、
prefix/cache policy、chunk/mixed prefill-decode 和资源限制；这些行为按交付合同
覆盖。普通响应与 streaming/SSE 适用时分别验证，流式评分使用正确重组后的
完整响应，并检查终止标记、usage、丢片、重复片和请求间串扰。

将 sample ID、request ID、服务制品和最终 response/score 关联；记录重试及
重试前失败，不能只保存最后成功的请求。若依赖外部系统或工具调用，冻结其
可复现输入/结果或注明不确定性，避免把环境变化误判为模型退化。

### 分数、分母和失败

同时报告任务总样本数、发起/完成/可评分样本数、正确数或得分总和、完成率，
以及 HTTP 错误、拒绝、取消、超时、解析失败、空答案、截断和重试计数。
重叠错误类别注明口径，不能简单相加当作样本总数。

主指标采用数据集/任务事前规定的分母、失败赋分和聚合规则。不得悄悄丢弃
失败样本或只报成功请求的准确率；成功子集分数可作辅助指标，但须标明分母。
未完成全量、gold/response 缺失或评分器失败时保留 incomplete 状态。

保存 raw request/response、generated IDs（可获取时）、gold/pred pair、逐题
score、finish reason/错误/截断、evaluator 日志和 summary，使汇总分数可从
逐题结果重算。敏感输入按数据策略脱敏或受控保存，不把密钥写入证据。

端到端通过要求：同一部署制品满足绝对分数和允许退化量、覆盖与完成率、
错误和截断门限，以及状态/服务正确性合同。分数通过不能掩盖状态污染或
请求错配，局部数值通过也不能替代端到端分数。性能与资源按
[Serving 端到端验收](serving-e2e.md) 单独报告。

## 候选身份、诊断和结论

source、runtime、weights、config、tokenizer/processor、模板或 verifier/scorer
改变后重新判断证据复用资格，记录复用依据和未覆盖项。修复后重跑受影响的
数值、状态、短生成和 serving 数据集阶段；旧制品成绩不能代替新部署评测。

数据集退化时先按 sample/request ID 比较输入编码、完成/截断和答案提取，
再用同输入离线对照区分 serving 路径与模型差异；随后沿依赖定位首个数值或
状态 divergence。固定前缀的 logits/top-k/margin 和相关 cache rows 可用于
定位，不能替代完整服务重验。不能未经反例验证就归咎量化、某个模块或 runtime。

报告分别列出各层 pass/fail/unassessed/not-applicable、比较器和 reference
身份、误差指标、状态/分布式证据、数据集 baseline/candidate 分数与差值、
完成率、失败/截断及资源清理。失败保留原始证据；缺少 reference、采集不完整
或覆盖不足标记 inconclusive/unfinished。数值、数据集、服务、资源和性能
各自判定，再按完整任务合同决定 adopted/rejected/rolled-back，不能互相顶替。

## 相关资料

- [正确性与状态诊断](../diagnostics/accuracy-state.md)
- [数值等价与精度缩减](../domains/09-kernels/numerical-equivalence.md)
- [PyPTO 优化验收](pypto-optimization.md)
- [Serving 端到端验收](serving-e2e.md)
