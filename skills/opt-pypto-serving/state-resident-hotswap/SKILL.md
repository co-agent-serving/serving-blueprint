# PyPTO Serving 状态常驻热重载与分层验证技能

## 适用场景与前置条件

- 在多轮迭代 Serving 控制逻辑（调度器、TaskArgs 缓存、`decode_dispatch.py`）或单个 PyPTO `@pl.jit` 算子/程序（如 `zero_state`、`drafter_mtp3_fwd`、`model_host`）时启用，避免每轮修改都支付全量冷编译（`133–462 s`）和 27B 级权重/KV 常驻重载（`~101–115 s`）。
- 要求模型权重量化/分片与 HBM 状态布局不变；若改动权重分片格式、`StackedDeviceTensor` shape 或 KV/GDN 常驻池尺寸，必须回退到完整进程重启。

## 需要观察的事实

- PyPTO 磁盘 JIT 缓存（`PYPTO_CACHE=1` + `PYPTO_CACHE_DIR`）将 `pypto/jit/_build_identity.py` 中的当前工作目录 `cwd` 纳入构建身份哈希：跨轮切换临时工作目录会引发静默全量重编（实测 `Qwen3-14B` 退化为 `12` 条目而非 `6` 条目）。
- `simpler.worker.Worker`（`level >= 3`）原生支持 `init()` 后的动态 `register(ChipCallable)`（`_CTRL_REGISTER`）与 `unregister(handle)`（`_CTRL_UNREGISTER`）。

## 机制与候选动作

1. **固定 `cwd` 与 `PYPTO_CACHE=1` 归一化**：所有基准和热重载轮次锁定同一构建目录 `cwd` 与 `PYPTO_CACHE_DIR`，显式 `unset PYPTO_PROG_BUILD_DIR`，消除 `_startup_identity` 缓存抖动。
2. **Level-1 逻辑热重载**：通过 `importlib.reload` 更新控制平面模块（如 `models.a3.decode_dispatch` / `serving.schedule`），清空并重绑 `DecodeTaskArgsCache`，保持权重、`DistributedWorker` 和已编译算子常驻 HBM（`~1.7–4.6 ms`）。
3. **Level-2 单程序动态重编与热替换**：仅重编目标算子对应的单个 `DistributedCompiledProgram`，通过 `DistributedWorker.register_program(..., reuse_base_tensors_from=old_prog)` 动态下发新 `.so` 到 live L3 子进程，校验后调用 `unregister_program(old_prog)` 释放旧持久化 `CommDomain` 与 AICPU `orch_so_table_` 槽位；失败则调用 `rollback_swap` 无缝回退。
4. **宿主机图缓存失效（HBG / ACLGraph / DecodeTaskArgsCache）**：每次 Level-2 替换必须同步清空 L3 host 侧已缓存的 `TaskArgs` 与 HBG host-built graph 映射。
5. **双模生命周期与零信任门禁**：有调度器环境使用 `task-submit --device auto`，无调度器服务器使用每卡 `flock` + Lease/Idle TTL + `setsid`/`PR_SET_PDEATHSIG`/`killpg(SIGKILL)` + HBM/KV 熔断器；每次验证强制校验 Role Write ACL、AST 执行探针与可调用 SHA-256 摘要变化。

## 反例、代价与风险

- 若新增算子引入了新的 pre-fork `FORK_SHM` 中间张量（`_alloc_intermediates` key/shape 与原程序不一致），post-`init` 注册无法由 forked 子进程映射，必须拒绝并重建 Worker。
- 未及时调用 `unregister_program` 会在长轮次后触及 AICPU `MAX_REGISTERED_CALLABLE_IDS` 上限或累积持久化 `CommDomain` HBM。

## 正确性与性能验证

- 每次热替换后必须在相同 prompt 集上验证 greedy token `100%` 精确一致、`committed_device_memory(rank)` 净增量为 `0`、且 Level-1 AST 命中次数 > `0` / Level-2 `CallableHandle.digest` 已更新。
- 通过 `scripts/evidence.py:validate_device_receipt` 生成带芯片型号、CANN 版本、PyPTO commit 和原始日志关联的 `device-verified` 凭据。

## 采用、拒绝或回滚条件

- **采用**：精确输出匹配、HBM 净增量 = `0`、执行探针/摘要变更均验证通过，且端到端指标优于基线。
- **拒绝 / 自动回滚**：任意 rank 出现 HBM 泄漏、`kv_leaked_blocks > 0`、`terminal_device_error`、token 不一致或摘要未变化（疑为未命中新代码）。

## 来源与证据范围

- 基于 `a3-686`（Ascend A3 TP1/TP2, CANN `9.0.0`, PyPTO `4cfbeb15` + `1bd7f2383`）实测：`Qwen3.8-27B` `a2a3` TP2 Level-1 reload `4.564 ms`，Level-2 `zero_state_host` 端到端 `3.879 s`，Level-2 `drafter_mtp3_host` 端到端 `80.585 s`（vs 冷重启 `463.785 s`），详情见 [Qwen3.8-27B TP2 热重载反馈记录](../../../feedback/qwen38-27b-a2a3-tp2-hotswap-attempt.md)。
