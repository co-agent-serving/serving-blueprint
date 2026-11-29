# Serving Blueprint 主工作流

本文件是 Serving Blueprint Task 的唯一 Agent 路由入口。Agent 先读取 `.agents/task/serving_spec.yaml`、`.agents/task/goal.md`、本文件和 Workspace 根规则，再按当前任务选择场景工作流。Blueprint 作为普通 Module 位于 `modules/serving-blueprint/`，不安装为 `.agents/skills/serving-blueprint`。

## 输入和外部环境

用户必须通过 `TASK_INPUT` 提供完整的 serving spec。模型权重、tokenizer、PyPTO 运行环境、Simpler、PTOAS、pto-isa、设备分配和输出目录都由输入 YAML 指定，仓库不保存这些实体资源。

```bash
export TASK_INPUT="$PWD/.gp/task-input.yaml"
```

开始执行前核对模型目录、权重分片、tokenizer、环境激活脚本、实际 PyPTO/Simpler/PTOAS/ISA、vLLM-Ascend、设备拓扑和授权分配。保留版本和路径摘要到包外 evidence。

## 场景选择

| 目标 | 工作流 |
| --- | --- |
| 生成新的 PyPTO 服务 | `scenarios/model-generation/workflow.md` |
| 从已有后端迁移 | `scenarios/backend-migration/workflow.md` |
| 启动和检查已有服务 | `scenarios/existing-deployment/workflow.md` |
| 优化已有 PyPTO Serving | `scenarios/serving-optimization/workflow.md` |
| 诊断启动、精度、性能或资源问题 | `scenarios/runtime-diagnosis/workflow.md` |
| 升级 PyPTO、CANN、Torch 或硬件环境 | `scenarios/compatibility-upgrade/workflow.md` |
| 对比 vLLM-Ascend、SGLang 或 TensorRT-LLM | `scenarios/reference-comparison/workflow.md` |
| 交付和回归 | `scenarios/delivery-regression/workflow.md` |

当前 Task 的 `task.mode` 决定生成或升级入口。性能优化统一进入 serving-optimization 工作流。

## 阶段顺序

```text
输入预检
→ 选择 generate 或 upgrade
→ 模型和服务审计
→ 初步正确性
→ serving 特性和服务合同验证
→ PyPTO 服务 baseline
→ vLLM-Ascend 对照
→ 请求到设备的 profiling
→ Serving/Host 候选
→ 模型/Kernel 候选
→ 同合同 clean A/B
→ 性能达标后的准确率评测
→ 独立部署和资源回收
→ 交付报告、反馈和经验沉淀
```

每个阶段将命令、退出状态、源码和环境身份、设备、证据路径、失败项和未完成项追加到 `TASKS.md` 与包外 evidence。

## 知识读取顺序

1. 读取当前场景的 `workflow.md`。
2. 从 `diagnostics/` 选择对应症状的诊断。
3. 从 `domains/serving-system-design/`、`domains/pypto-serving-design/` 或 `domains/model-specific/` 选择设计方法。执行 PyPTO 环境准备、测评或 profiling 时，按需读取 `skills/opt-pypto-serving/SKILL.md`。定位到设备算子后，读取 `skills/opt-pypto-kernel/SKILL.md`。
4. 读取 `implementations/` 中与真实 runtime 和模型结构匹配的实现说明。
5. 读取 `references/engines/` 中对应引擎的源码地图和固定版本源码。
6. 使用 `validation/serving/` 完成生成服务的 manifest、CLI、生命周期、API、metrics 和 serving 特性检查，再使用 validation/ 的其他脚本和合同完成正确性、性能、profiling 和交付检查。

只读取当前阶段和直接依赖，避免一次性加载所有方法。

## 生成和升级入口

### generate

分析外部模型目录和权重，读取 vLLM、vLLM-Ascend、SGLang、TensorRT-LLM 与 pypto-serving 参考源码，形成模型结构、权重布局、状态、执行 batch 和接口合同。先实现可验证的最小路径，再扩展到输入指定的服务特性。

### upgrade

先复现 `modules/existing-serving` 中的原始服务，核对 API、普通/流式输出、状态、批处理、缓存、停止和资源回收。保留原始服务作为只读 baseline，在候选编辑面实施升级。

## 候选循环

每轮只改变一个相互独立的机制。

```text
写出可证伪假设
→ 记录预期节省和代价
→ 隔离候选编辑面
→ 编译和受影响的 correctness/state 检查
→ 关闭诊断插桩
→ 同一请求、状态、设备和统计合同 A/B
→ 采用、拒绝、回滚或标记未决
```

候选不得修改输入、reference、容差、指标定义或验收门槛。局部 kernel 加速必须回到完整 serving 请求合同重新测量。

## 完成条件

只有以下证据绑定到同一最终制品时才可完成任务：

- 外部模型、权重、tokenizer、源码、runtime 和设备身份完整
- 普通和流式请求、状态、EOS、取消、错误和资源回收通过
- 输入要求的 pure prefill、pure decode、mixed batch 或 separate P/D 入口通过
- PyPTO 与 vLLM-Ascend 的性能合同通过
- 冻结 60 题预检和完整数据集评测达到输入门槛
- 生成服务的 serving_manifest.yaml 与输入 required features 对齐，CLI、生命周期、API、metrics 和 serving 特性检查通过
- 独立目录部署、启动、请求、停止和清理通过
- `evidence/final/summary.json` 完整
- 中文离线 HTML 报告已生成并可复算
- feedback 已记录，具有复用价值的经验已进入 experiments

缺少任一门禁时保留真实状态和恢复动作，不写成完成。
