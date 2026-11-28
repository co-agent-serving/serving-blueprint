# PyPTO Kernel Optimization

本领域描述 PyPTO operator 和 kernel 从合同、profiling、机制选择、实现到 serving 复验的工作流。

## 固定合同

记录真实 callable、输入和状态、shape、layout、dtype、有效工作、reference、comparator、编译器、runtime、设备、warmup、rounds、计时边界和统计量。

## 主要机制

- `../../domains/09-kernels/task-granularity.md`
- `../../domains/09-kernels/operator-dispatch.md`
- `../../domains/09-kernels/physical-layout.md`
- `../../domains/09-kernels/hardware-pipeline.md`
- `../../domains/09-kernels/reduction-decomposition.md`
- `../../domains/09-kernels/early-dispatch.md`
- `../../domains/09-kernels/resident-inputs.md`
- `../../domains/09-kernels/scratch-lifetime.md`
- `../../domains/09-kernels/numerical-equivalence.md`
- `../../domains/10-parallel-comm/comm-overlap.md`

## 循环

```text
冻结 operator 合同
→ 正确稳定的 baseline
→ request 到 device 的 profiling
→ 选择一个机制
→ 隔离候选
→ 原边界 correctness/state/resource
→ 关闭诊断的 clean A/B
→ 回到完整 serving 合同
```

kernel 局部收益不能直接写成 TTFT/TPOT 收益。缺少 device timing、关联字段或完整 case 时保留 unknown 或 inconclusive。
