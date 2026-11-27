---
id: "impl-pypto-optimization-entry"
kind: "implementation"
status: "complete"
evidence_level: "source-reviewed"
related: ["diag-kernel-bottleneck", "dom-kernels", "wf-pypto-optimization"]
tags: ["pypto", "jit", "compile", "kernel", "serving"]
---

# PyPTO 优化接入

## 接入前

核对当前 PyPTO API、`@pl.jit`/`@pl.program`/host/inline/incore 入口、shape specialization、compile config、target、dtype、layout、device、reference 和 runtime。使用真实任务入口，保留原始输入和状态。

## 接入中

把源码改动限定在任务允许的 Module。检查生成 IR、allocation、copy、event、launch geometry 和实际 runner 路径。涉及 extern、native primitive、resident input、dynamic shape 或 fallback 时，建立能力谓词、ABI、workspace、owner 和完成协议。

## 逐 Pass 检查 IR

需要追查哪个 Pass 首次改变 layout、allocation、copy 或 event 时，用相同编译器、目标和输入特化分别构建 baseline 与 candidate。对支持 `PassDumpLevel.EXPLICIT` 的 JIT 入口，从原有 `RunConfig` 复制诊断配置。`kernel` 和 `sample_args` 沿用真实入口的 JIT 函数与样例实参。

```python
from dataclasses import replace
from pathlib import Path

from pypto.ir import PassDumpLevel

diagnostic_config = replace(existing_config, dump_passes=PassDumpLevel.EXPLICIT)
compiled = kernel.compile(*sample_args, config=diagnostic_config)
dump_dir = Path(compiled.output_dir) / "passes_dump"
```

分别保存两次编译的产物。按 Pass 名对齐 `passes_dump/NN_after_<PassName>.py`，查看目标张量或任务的语义首次在哪里变化，再到同一产物目录核对最终 `.pto`、`.cpp` 与主机编排是否保留该变化。记录首个相关 Pass、生成物中的对应位置和实际运行入口。显式 dump 可展开隐式 tile layout 与分布式 window buffer。参数与产物位置见 [PyPTO 编译接口](https://github.com/hw-native-sys/pypto/blob/be23606f791fa2251d7fccabdb91c75582268fad/docs/zh/user/execution/00-compile.md#pass-dump)。

## 接入后

先跑原始正确性和受影响的边界，再关闭诊断配置做原始计时。编译成功、CPU probe 或 simulator 结果只作为局部证据，最终候选必须通过任务指定的 device/operator/serving 合同。
