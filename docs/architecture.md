# 架构说明

Blueprint 是一个以根 `workflow.md` 为入口的 Task 和知识仓库。它由场景、诊断、优化领域、实现指导、场景工作流、验证规则、反馈记录、案例和可复现脚本组成。它们共同描述 PyPTO Serving 与 PyPTO kernel 任务从问题理解到结果沉淀的知识链路。

workflow.md
  → scenario
  → diagnostics
  → domains
  → implementations
  → scenario workflows
  → validation
  → feedback / experiments
  → validation/scripts / evidence

其中根 `workflow.md` 负责 Agent 路由和渐进式阅读，references、domains、diagnostics 和各场景 workflow 保存按需加载的详细内容，validation/scripts 提供证据处理工具。

```text
scenario
  → diagnostics
  → domains
  → implementations
  → scenario workflows
  → validation
  → feedback / experiments
```

各层职责：

- `workflow.md` 从任务目标选择入口并规定证据合同。
- `scenarios` 从任务目标选择入口。
- `diagnostics` 将现象转换为可验证的瓶颈假设。
- `domains` 提供候选优化机制和适用条件。
- `implementations` 说明候选机制在具体技术栈中的落地方式。
- 各场景 `workflow.md` 组织分析、修改和回归步骤。
- `validation` 定义正确性、性能和交付证据。
- `feedback` 记录单次尝试。
- `experiments` 保存经过整理、可供复用的案例。
- `references` 汇总 PyPTO serving、kernel、profiling 和测量方法。
- `validation/scripts` 提供 trace 合并、分析、渲染和结果比较工具。

模型和执行环境通过任务的 Module 和执行器关联。Blueprint 作为普通 Module 使用时，完整仓库内容进入 `modules/serving-blueprint`，运行环境、模型权重和设备作业仍由输入 YAML 和任务执行器提供。

Serving 性能测评的详细工具和阶段方法放在 `validation/performance/serving-benchmark/`，诊断、工作流、验证和反馈分别保留各自职责。场景入口根据用户输入选择阶段，只加载当前阶段及直接依赖，避免把工具参数、指标口径和全部优化卡一次性注入 Agent 上下文。
