# Qwen3.8-27B (a2a3 TP2) 状态常驻 Level-1 / Level-2 热重载设备验证记录

## 基本信息

- `attempt_id`：`a3-686-qwen38-tp2-level2-hotswap-20261217`
- `date`：`2026-12-17`
- `scenario`：[Serving 优化工作流](../scenarios/serving-optimization/workflow.md)
- `skill`：[状态常驻热重载与分层验证](../skills/opt-pypto-serving/state-resident-hotswap/SKILL.md)
- `status`：`adopted`
- `receipt`：[qwen38-27b-a2a3-tp2-level2-hotswap.json](receipts/qwen38-27b-a2a3-tp2-level2-hotswap.json)

## 身份

- 模型与权重：`/data/models/Qwen3.8-27B`（TP2 on Ascend A3 physical `1,2`）
- 服务源码：`co-agent-serving/Qwen3.8-27B` 分支 `a2a3`（基线 `a5264e4` + `feat/a2a3-level2-hotswap` PR 分支）
- PyPTO / Simpler / CANN：PyPTO `4cfbeb15` + `DistributedWorker.register_program` PR 补丁（复用 `simpler` 原生 `_CTRL_REGISTER/_CTRL_UNREGISTER`），Simpler `459ce7c2f`，CANN `9.0.0`，PTOAS `0.80`

## 观察与动作

1. **基线**：固定 `cwd` + `PYPTO_CACHE=1` 下，Qwen3.8-27B `a2a3` TP2 完整温重启需 `115.074 s`（冷 JIT 重启 `461.561 s`），主耗时来自每轮 30.30 GiB/卡（`32,535,501,900 B`）权重 HBM 上传与分布式算子重编。
2. **Level-1 控制逻辑热重载**：修改 `models/a3/decode_dispatch.py` 并注入执行计数探针，调用 `Qwen38HotSwapManager.reload_logic_modules()` 重绑 `DecodeTaskArgsCache`。
3. **Level-2 单程序在线重编与动态下发**：
   - `zero_state_host`：修改内核 `name_hint`，仅单算子重编并通过 `DistributedWorker.register_program` 动态注入运行中的 TP2 L3 Worker。
   - `drafter_mtp3_host`：修改分布式 MTP3 speculative draft 内核（含 `CommDomain` 与 pre-fork `FORK_SHM` `reuse_base_tensors_from`），动态注册、提交验证、并 `unregister_program` 回收旧槽位与持久化 `CommDomain`。

## 实测结果（`device-verified`）

| 场景 | 重编/重载 | 注册 | 3-prompt 验证 | 总耗时 | 对比冷重启 (`463.785s`) | 对比温重启 (`117.283s`) | 输出一致 & HBM 增量 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Level-1 (`decode_dispatch.py`) | `4.564 ms` | — | `1.542 s` | **`1.547 s`** | `299.8×` | `75.8×` | `36` 次 witness 命中，精确匹配，`0 B` |
| Level-2A (`zero_state_host`) | `0.596 s` | `1.7489 s` | `1.535 s` | **`3.879 s`** | **`119.6×`** | **`30.2×`** | SHA-256 变更，精确匹配，`0 B` |
| Level-2B (`drafter_mtp3_host`) | `45.819 s` | `33.0603 s` | `1.705 s` | **`80.585 s`** | **`5.76×`** | **`1.46×`** | SHA-256 变更，精确匹配，`0 B` |

## 结论与边界

- Level-1 与 Level-2 单程序在线替换在不重载 27B 权重的前提下均达到 `100%` greedy 输出一致和双卡 `0 B` HBM 净泄漏；`unregister_program` 双向回收（Swap-2 恢复基线）实测成功。
- 约束：若修改新增了 pre-fork `_alloc_intermediates` `FORK_SHM` 张量结构，必须报错回退到 Worker 重建。
