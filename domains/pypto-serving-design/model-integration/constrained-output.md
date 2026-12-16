# 约束输出（PyPTO 落地）

成熟度：`outline`。证据为源码审阅，未做设备验证。通用判据与不变量见 [约束输出](../../serving-system-design/architecture/constrained-output.md)，本条目只记录 PyPTO 侧的边界、现状和验证要求。

## 现状矩阵

源码审阅范围：pypto-serving `main` = `23f69c6`，pypto-lib `e8c4273b8`。

| 执行器 | `constraint_mode` | 掩码应用位置 | 现状 |
| --- | --- | --- | --- |
| V4 DSpark | `device` | kernel，`grammar_mask` 进入 task args | 已实现，可作为模板 |
| V4（非 DSpark） | `none` | — | 未支持 |
| V4.1 A5，`K = 0` | `host` | host 采样 | 已实现 |
| V4.1 A5，`K > 0` | `none` | — | 请求被拒绝；#468 计划 device |
| V4.1 A3 | `none` | — | `main` 上被拒绝；PR #470 提供 host 实现（OPEN） |
| Qwen3-14B、GLM5.3 | `none` | — | 未支持 |

能力声明集中在 `pypto_serving/serving/sampling/capabilities.py`，取值来自执行器类与 `num_speculative_tokens`；请求侧拒绝在 `pypto_serving/serving/server/server.py`，batch 级门控在 `pypto_serving/serving/server/serving_worker.py` 的 `_allow_device_sampled_ids`。

kernel 侧现状：`e8c4273b8` 中只有 `models/deepseek_v4_flash_dspark/` 与 `models/deepseek_v4_flash_lowlat/` 带 `grammar_mask`；`models/deepseek_v4_1_flash/`（A5）与 `models/deepseek_v4_1_flash_w8a8/`（A3）没有掩码输入。

## mask ABI 要确认的内容

| 项 | 要确认的内容 |
| --- | --- |
| 形状与 dtype | 每个 rank、每个 logit 行、每行掩码字数；V4 DSpark 使用 `[N_RANKS, MAX_LOGIT_ROWS, GREEDY_GRID_ROWS, GRAMMAR_SEGMENT_WORDS]` 的 int16 |
| 启用标志 | 每行是否启用；未启用行的填充值（V4 DSpark 填 -1） |
| 传输预算 | 每步 host 到 device 的掩码大小，以及是否需要常驻缓冲 |
| 投机路径 | `K > 0` 时每个候选行一份掩码，并在首个违规行截断（`valid_draft_counts`） |
| 生命周期 | 与 [TaskArgs 与缓冲](../runtime/task-args-and-buffers.md) 的所有权和复用边界 |

## device 层的落地要点

- host 算掩码，staging 到 task args，kernel 在采样前应用；host 不再参与该步的采样决策。
- V4 DSpark 的可参考入口：`_prepare_default_grammar_args`、`_grammar_dispatch_args`、`_apply_stop_token_mask`、`_stage_prefill_grammar`、`_stage_decode_grammar`、`_copy_grammar_mask_rows`。
- prefill 的首 token 同样要满足约束，需要明确它走 host 掩码还是 kernel 掩码。
- 投机路径必须按候选行下发掩码，并在首个违规行截断，否则被拒绝的候选会推进约束状态。

## host 层的落地要点

- host 回退必须按请求分派。当前 `_allow_device_sampled_ids` 在 `constraint_mode != "device"` 且 batch 内任一请求带约束状态时，对整批返回 `False`；A3 的 fallback 还会排空在途 decode。两者都是 batch 级降级。
- host 层同时承担输出后校验与明确拒绝，不把欠约束的输出直接交付。
- 不支持的组合在流式响应开始前拒绝，报错点名约束类型和配置。

## 验证与证据要求

- device 与 host 两条路径对同一 schema 和 seed 逐 token 一致。
- 混跑不降级：不排空在途 decode，不禁用邻居请求的 device 采样，并给出相对同形状非约束基线的 TPOT 差。
- 投机截断：首个违规行之后的候选一律不接受，约束状态不前进。
- 证据必须绑定模型、权重、runtime、rank 拓扑、K 和 batch 形状；设计假设与设备结果分开记录。

## 采用、拒绝与回滚条件

- 采用：一致性测试通过，混跑无降级，掩码传输预算可接受。
- 回滚：保留 host 层作为回退路径，device 层可按执行器关闭。

## 来源与证据范围

- pypto-serving issue #473（合同）、#468（A5 device 实现）、#330（API 层跟踪）、PR #470（A3 host 实现，OPEN）。
- 源码审阅范围：pypto-serving `main` = `23f69c6`，pypto-lib `e8c4273b8`。
- 本条目没有设备验证结果。
