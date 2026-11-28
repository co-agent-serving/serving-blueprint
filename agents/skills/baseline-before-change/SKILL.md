---
name: baseline-before-change
description: 在候选修改前建立可重放且通过正确性门禁的 baseline。
---

# 先建立 baseline

固定输入、状态、cache、设备、runtime、warmup、rounds、计时边界和统计量。保存 reference、raw samples、失败请求和源码身份。baseline 不通过时先修复 baseline，不把候选收益写入结果。
