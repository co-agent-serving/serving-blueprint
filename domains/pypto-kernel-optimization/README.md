# PyPTO Kernel Optimization

本目录保存 PyPTO DSL、编译器和设备算子的优化方法。它从 operator 合同出发，覆盖 shape/layout、任务粒度、Cube/Vector 映射、流水、buffer、归约、通信、数值等价和 serving 复验。

## Agent 使用顺序

```text
服务 trace 和 device evidence 指向 operator
→ 冻结 callable/shape/layout/state 合同
→ 正确稳定的 baseline
→ 选择一个 kernel 机制
→ 编译和生成物检查
→ 受影响 correctness/state/resource 回归
→ clean operator A/B
→ 回到完整 serving 合同
```

## 知识分区

- `compilation/` 保存 compile cache、model compilation、region boundary 和 shape buckets。
- `kernels/` 保存 task granularity、operator dispatch、layout、pipeline、fusion、reduction、buffer、scratch、native primitive 和 numerical equivalence。
- `parallel-comm/` 保存通信重叠、expert placement 和 parallel topology。

## 进入条件

只有 serving trace 和 device evidence 都指向 operator，才进入本目录。需要记录真实 callable、有效工作、padding、active rows、state、设备、toolchain、warmup、rounds、计时边界和统计量。

局部 task duration、单次计时、compile-only、simulator 或 PMU 结果只能作为机制证据。正式决定使用完整 serving 请求合同和关闭诊断插桩的 baseline/candidate 测量。

## 关联目录

- `../serving-system-design/` 保存服务级测量和调度合同。
- `../pypto-serving-design/` 保存 runtime、状态和 runner ABI。
- `../model-specific/` 保存模型结构和模型执行约束。
- `../../implementations/pypto/` 保存 PyPTO API 和实现入口。
