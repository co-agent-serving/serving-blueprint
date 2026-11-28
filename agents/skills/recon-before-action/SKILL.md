---
name: recon-before-action
description: 在修改 serving、runtime 或 kernel 前先核对输入、源码、版本、设备、状态和入口。
---

# 先做现场审计

读取 `TASK_INPUT`、根 `workflow.md`、当前场景 workflow 和 Workspace `TASKS.md`。记录模型、权重、tokenizer、runtime、源码、设备、拓扑、请求、状态和证据目录。先确认真实入口和版本，再执行任何构建或性能命令。
