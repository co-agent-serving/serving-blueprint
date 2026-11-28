# Serving Blueprint

Serving Blueprint 是面向 PyPTO Serving 生成、迁移、部署、诊断、优化、对比、升级和交付的 Task、知识和证据仓库。

## Agent 入口

根目录 `workflow.md` 是 Task 的唯一路由入口。用户输入模板是 `serving_spec.yaml`，任务目标是 `goal.md`，Infra Playground 的构建合同是 `workspace.yaml` 和 `contract.json`。

构建后的 Workspace 会把本仓作为 `modules/serving-blueprint` 使用。Blueprint 不会安装到 `.agents/skills/`。Agent 从 `.agents/task/workflow.md` 开始，再按工作流读取 `modules/serving-blueprint/` 中的场景、领域、参考和验证资料。

## Task 输入

复制 `serving_spec.yaml` 到 Workspace 外部的任务输入路径，填写真实模型、权重、tokenizer、runtime、设备和交付信息。

```bash
mkdir -p .gp
cp .agents/task/serving_spec.yaml .gp/task-input.yaml
export TASK_INPUT="$PWD/.gp/task-input.yaml"
```

模型权重和运行环境由输入 YAML 指定，保持在仓库和 Workspace 外部。

## 目录

- `workflow.md` 规定主流程和阶段门禁。
- `scenarios/` 按任务目标提供具体 workflow。
- `diagnostics/` 把现象转换为可验证的瓶颈假设。
- `domains/` 保存通用 serving 设计、PyPTO 执行设计和模型架构知识。
- `skills/` 保存 PyPTO serving 与 kernel 优化的操作技能。
- `references/engines/` 保存 vLLM、vLLM-Ascend、SGLang、TensorRT-LLM 和 pypto-serving 的固定源码参考。
- `validation/` 保存输入、正确性、性能、profiling 和交付检查，Serving Benchmark 资料位于 `validation/performance/serving-benchmark/`。
- `feedback/` 保存单次尝试过程。
- `experiments/` 保存经过审阅的可复用经验。

## Infra Playground

在 Infra Playground 根目录使用外部 Task 源构建：

```bash
python3 playground build \
  --task-dir /absolute/path/to/serving-blueprint \
  --name model-to-pypto-serving \
  --setup
```

生成的 Workspace 会提供 `.agents/task/goal.md`、`.agents/task/workflow.md`、`.agents/task/serving_spec.yaml`、`modules/serving-blueprint/` 和声明的运行时 Modules。

## 内容和证据规则

每个方法说明适用条件、输入、动作、代价、验证和证据边界。失败、无收益、不适用和未完成的尝试都可以保存。历史结果不能直接升级为通用结论，设备验证必须绑定实际模型、负载、runtime 和设备。
