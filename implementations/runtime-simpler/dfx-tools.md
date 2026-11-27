---
id: "impl-dfx"
kind: "implementation"
status: "linked"
evidence_level: "source-reviewed"
reviewed_on: "2026-11-05"
owner_role: "serving-optimization-maintainers"
related: ["diag-decode-idle", "diag-device-path"]
sources: []
tags: ["runtime-simpler"]
---

# Runtime DFX 与 bind 分解

## 已有机制与实施边界

优先复用 strace_timing、critical_path、deps_viewer、scope_stats 和 hbg-bind-phases，按假设选择最小扰动工具。命令与输出约束读固定版本技能，不重写热路径日志。

## 使用与缺口

先读取关联来源匹配版本；未给出完整接线和运行验证的内容保持 linked。改变数据生命周期、ABI 或同步需独立回归。

## 芯片泳道与依赖图

需要区分计算、依赖等待和调度空隙时，从真实任务入口选取少量代表性层或轮次。记录输入、有效工作量、采集窗口、runtime 版本和实际 rank。优先同次采集泳道与依赖图。

支持对应参数的 runner 可用 `--enable-chip-swimlane 1 --enable-dep-gen`。手写 runner 在调用配置中设置 `enable_chip_swimlane=1`、`enable_dep_gen=True` 和本次运行的 `output_prefix`。Level 1 的 AICore 任务起止时间已足够分析关键路径。Level 2 增加 AICPU 派发与完成时间，Level 3 增加调度阶段，Level 4 增加编排阶段。

每个 rank 将 `chip_swimlane_records.json`（旧版为 `l2_perf_records.json`）、`deps.json` 和 `name_map*.json` 保存在同一目录。分开采集时，确认两次的 rank、执行分支和任务拓扑一致后再配对。拓扑变化后重新采集。打开 info 日志，确认启用的每个记录池和依赖图均报告 `counts match`，且所有丢弃和溢出计数为零。具体配置与版本差异见 [PyPTO DFX 采集说明](https://github.com/hw-native-sys/pypto-skills/blob/8eb595b47707fa6791b695ce7b21fb3c6117dff3/plugins/pypto-user/lib/dfx/capture.md)。

## 关键路径与依赖审计

用产出记录的 Simpler 版本分析。将 `RUN_DIR` 设为本次采集根目录，将 `DEPS_JSON` 设为要单独审计的 rank 依赖图。

```bash
python -m simpler_setup.tools.critical_path "$RUN_DIR"
python -m simpler_setup.tools.deps_viewer "$DEPS_JSON" --edge-mode reduced
python -m simpler_setup.tools.deps_viewer "$DEPS_JSON" --edge-mode reduced_dataflow
```

逐 rank 检查报告覆盖、kernel 名称和 `tiling check`，确认 Observed 路径的 compute + stall 精确覆盖该采集窗口的 makespan。Static CPM 是按任务耗时加权、假设核资源无限时的依赖下界。Observed 路径从实际最后结束的任务回溯，可用 `data-wait` 追查上游生产者，用 `core-wait` 检查核占用，用 `front-gap` 检查首个任务前的派发空隙。若 runner 只记录首轮，报告需标明首轮的预热开销。用关闭诊断开关后的原 benchmark 复测延迟。字段口径见 [关键路径分析](https://github.com/hw-native-sys/pypto-skills/blob/8eb595b47707fa6791b695ce7b21fb3c6117dff3/plugins/pypto-user/skills/critical-path-analysis/SKILL.md)。

仅审计依赖图时，使用 `deps.json` 即可。对照两个模式并检查 stderr 的环路警告。`reduced` 做结构约简并保护 `creator` 生命周期边，零移除仍可能有被保留的冗余边。`reduced_dataflow` 只在字节级数据流证明同一复用代内的生命周期仍有保障时考虑约简 `creator` 边。将报告中的边作为候选，核对实际 tensor 区间和复用边界，再回归同步与状态。约简条件见 [依赖冗余审计](https://github.com/hw-native-sys/pypto-skills/blob/8eb595b47707fa6791b695ce7b21fb3c6117dff3/plugins/pypto-user/skills/dependency-redundancy/SKILL.md)。

## 与服务端到端诊断的关系

端到端 profiling skill 负责请求关联、采集适配与证据合同；本页来源中的 DFX 工具提供 runtime/device 层片段。核对当前安装版本的时钟、单次执行/状态副作用、跨进程输出与清理，不把 host STRACE 当设备执行时间。跨域缺校准时保留分离视图。
