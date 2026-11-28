# PyPTO Serving Design

本目录抽象 pypto-serving 仓的服务架构和运行时设计。它关注 PyPTO Serving 中 Engine、Scheduler、Worker、Runner、状态、请求生命周期、分布式拓扑和 runtime dispatch 之间的责任边界。

## Agent 使用顺序

```text
服务合同
→ 模型入口和状态 ABI
→ scheduler/worker/runner 所有权
→ runtime dispatch 与 completion fence
→ 状态和分布式生命周期
→ 服务级 correctness、capacity 和 clean benchmark
```

## 知识分区

- `runtime/` 保存异步 dispatch、in-flight、CPU affinity、dependency scope 和 runtime capacity。
- `state/` 保存 paged KV、prefix state、stable slots 和 tiered state。
- `distributed/` 保存 P/D balance、state affinity、fault recovery 和 autoscaling。
- `sessions/` 保存会话 fork、job critical path 和 wait retention。

## 必须核对的实现事实

- model contract 到 runner/kernel 参数的 lowering
- request ID、logical row、physical slot 和 generation 的映射
- state owner、提交、回滚、取消、复用、reclaim 和失败清理
- prepare、bind、submit、wait、result、sampling 和 reclaim 的边界
- rank、device、HCCL/通信域和 P/D handoff
- compile/cache 注册和动态 B/R 复用

目录中的设计抽象不证明目标 runtime 已提供对应能力。具体 API、源码版本和实际设备行为必须通过 `references/engines/pypto-serving`、输入指定 runtime 和 validation evidence 核对。
