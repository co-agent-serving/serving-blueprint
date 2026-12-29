# Timewarp Protocol

## 两层时钟

1. runtime-local causal ticks：a2a3 scheduler内部的worker/device horizon，v10按edge/core/thread frontier计算。
2. process virtual clock：`CLOCK_MONOTONIC + non_decreasing_global_offset`，由TimeKeeper单writer推进，供request token timestamps使用。

mmap clock使用seqlock保护 `{sequence, offset_ns}`。不得monkeypatch Python全局clock；timeout、socket poll、device preflight和lease等待使用真实monotonic time。

## Step 生命周期

step key为adapter定义的replica/rank-aware identity。标准顺序：

1. `begin_step(key, defer_clock=True)` 在worker调用前冻结可观察virtual offset；
2. native serving执行真实distributed program和a2a3 control flow；
3. zero-delay replacement为每个modeled subtask写入v10 metadata；
4. runtime按per-edge boundary计算paired-rank causal horizon并发布terminal result；
5. adapter收集所有required rank结果，检查dispatch identity、magic、modeled/total subtask；
6. `complete_step`向TimeKeeper提交runtime horizon；
7. seal后推进virtual offset并恢复clock；
8. output expected/delivered gate保证token timestamp不越过未完成前驱；
9. terminal/release/error结束时pending graph/step/output必须为零。

physical worker完成只表示runtime result可读取，不能替代virtual retirement和edge release。

## Runtime Edge Walk

producer完成后，在同一次fanout walk内、consumer readiness publication前生成edge service frontier。普通completion和deferred async-wait completion使用同一callback。consumer fan-in取所有edge frontier最大值；sibling edge独立，不能共享一个task级resolve时间。

每个subtask doorbell前插入dispatch service并更新目标core frontier。task completion取全部subtask causal finish最大值。详见 `v10-edge-boundary.md`。

## TP Pairing

每个logical rank保留原生window/signal/credit和任务DAG。TimeKeeper/adapter只合并runtime发布的paired horizon，不重建TP协议。缺rank、重复terminal、dispatch identity不一致、terminal magic错误或modeled count不足均fatal。

## Host Timing Trace

adapter对native和timewarp写相同事件：

```text
run_batch_entry
worker_call_begin
worker_call_end
run_batch_exit
token_commit
next_run_batch_entry
```

由此分解inner worker/device、run_batch内host、outer between-step和simulator-only coordination。runtime causal horizon必须在边界instrumentation变化前后保持一致；否则先排查hook对控制流的扰动。

## Fatal 条件

- socket/clock缺失、重复begin/seal、sealed后追加事件；
- plan clock/horizon source与metadata magic不匹配；
- terminal magic `0x5059544F43545738` 不匹配；
- zero/非法modeled duration、tick overflow、缺predecessor或fanin edge；
- unknown graph/feature、unmodeled child、opaque collective；
- paired rank缺失或dispatch identity漂移；
- pending step/output、deadline overrun或空telemetry；
- runtime source/binary/cache identity漂移。

RPC错误不得降级为wall sleep、静态graph replay或独立进程clock。
