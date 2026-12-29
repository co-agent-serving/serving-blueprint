# New Model Onboarding

当用户要求模拟一个 `references/models/` 中没有现成reference的 pypto-serving模型时，agent必须自动进入本流程。未知模型不是拒绝触发skill的理由，但在执行面和ABI有证据之前不能声称已适配。

## 目标

从模型source、serving配置和实际compiled artifacts生成一个模型特化包，使通用profile、latency、sleep、v10 timewarp和traffic workflow无需模型名分支即可运行。

最小产物：

```text
model-specialization/
|-- model_adapter.py
|-- model-reference.md
|-- profile-matrix.json
|-- workload-contract.json
|-- runtime-identity.json
|-- topology-contract.json
`-- reachability-policy.json
```

文件放在实验workspace；确认portable后，reference可加入 `references/models/`。采集结果、设备路径和accepted状态不加入skill。

## 1. 环境与身份发现

按以下顺序自动发现：

1. 用户指定的model/checkpoint/serving目录；
2. 当前repository和启动脚本中的model、checkpoint、Python、PyPTO、PTOAS、runtime配置；
3. serving import graph和adapter/runner注册表；
4. PyPTO父仓库与nested runtime HEAD、tracked diff和允许的untracked source；
5. CANN、compiler、generated source和physical/logical topology。

写入 `runtime-identity.json`。找不到checkpoint、实际PyPTO checkout或logical rank mapping时询问用户，不能从目录名猜测。

## 2. 判断执行架构

从源码和runtime注册信息分类，不按模型名称分类：

- Dense：attention、MLP、sampling、KV lifecycle；
- MoE：router/top-k、expert placement、dispatch/combine、capacity/drop/padding；
- Hybrid：dense与MoE layer混合、不同layer group或多种attention；
- Speculative/MTP：target、draft、verify、reject/restore；
- Cache/offload：prefix、COW、resident state、weight materialization/offload。

一个模型可以同时命中多个类别。分类结果决定需要枚举的program和matrix维度，不改变通用latency identity。

## 3. 枚举真实执行面并编译 Capture Manifest

首次设备启动前检查serving scheduler、runner注册、adapter metadata、compiled program声明和可用generated host/device source，枚举：

- prefill、decode、mixed、sampling和terminal program；
- initialization、restore、copy、cache、offload等条件program；
- 每个program的logical ranks、physical placement、output owner和nested task slot；
- task predecessor、fanin/fanout、AIC/AIV/MIX resource和callable；
- conditionally compiled但当前未执行的child。

将结果展开为 `scheduler feature x top-level program x nested task slot x logical rank`，并为每个cell绑定exact触发workload。使用`pypto-profile/scripts/prepare_capture_matrix.py`生成`capture-matrix.json`；`ready_for_collection=false`时不得开始昂贵native profile。

对未执行child只能标记为：需要补充触发workload，或提供source-hash-bound unreachable proof。不得因一次运行未观察到就删除。若nested artifact必须经JIT生成，只允许一次覆盖全部已知surface的bounded discovery；每次dispatch结束立即snapshot DFX与sidecar，并把这次run保留为结构证据。

## 4. 拆分通信协议

对TP/DP/EP或跨节点通信逐个callable分类：

- `modeled_data_work`：remote load/store、reduce、all-gather、reduce-scatter、all-to-all dispatch/combine；
- `preserved_control_primitive`：wait、ready、notify、release、credit、barrier、ACK/FIN；
- `opaque_collective`：data work与动态等待无法拆分。

前两类分别进入scalar model和native control flow。第三类strict fail closed，直到runtime暴露可测data child或有独立、可验证的通信operation model。

对于MoE，必须额外确认router output如何决定expert、expert到EP rank/node placement、per-expert token shape、capacity/drop/padding、dispatch/combine消息shape和shared expert路径。

## 5. 提取 Control ABI

从generated producer和host/consumer source同时确认：

- output tensor dtype、shape、field order和padding；
- status/valid/terminal字段；
- rank shard、owner和聚合规则；
- greedy、sampling、router、expert、MTP等控制值的合法范围。

实现timing-only provider时只生成合法控制值，保持active/inactive row及lifecycle。control值可驱动功能分派，但不能直接选择duration。

如果producer和consumer证据不一致，停止适配并报告ABI冲突。

## 6. 实现 Adapter

`model_adapter.py` 至少提供：

- `simulation_metadata()`；
- runtime/checkpoint/toolchain/topology identity；
- scheduler/runtime参数到标准feature的投影；
- program、phase、capture role、compiled program、nested task slot和logical rank识别；
- task/kernel tensor role与collective分类；
- control-output provider；
- memory allocation/materialization/free lifecycle；
- profile、sleep、v10 timewarp和step/token timing hooks；profile hook按runner class幂等、原子分配ordinal并即时snapshot；timewarp hook在native worker返回后消费runtime terminal并推进TimeKeeper；
- request support-domain validator和metric extractor。

普通kernel duration只使用 `(kernel_name, ordered_input_shapes)`。只有源码证明循环工作量依赖输入值的kernel，才实现最小、exact-only `kernel_latency_context()`；不能使用model name、layer number、rank、caller、task/site或请求标签作为context。

先用 `scripts/pypto_simulator.py inspect --adapter ...` 检查metadata。hook缺失或metadata无法描述某个enabled branch时fail closed。

## 7. 从用户负载生成 Matrix

读取 `workload-intake.md`，在任何NPU采集前将用户的concurrency、input/output token长度、arrival、topology和scheduler限制投影为：

- control families；
- kernel ordered-input shape边界；
- chunk/tail、tile/page/bucket边界；
- batch、packed/ragged rows和exit churn；
- collective message shapes；
- MoE routing skew和per-expert occupancy；
- memory operation points和lifecycle；
- train、cell holdout、shape holdout和独立traffic cases。

每个baseline cell至少三个独立clean native workload。请求坐标只用于生成实际shape/control family，不直接进入duration key。先用capture matrix证明全部feature/program/slot/rank有触发workload；重复置信度要求不能用来掩盖因inventory不完整而发生的重复discovery。

## 8. 验证 Runtime v10 可用性

检查新模型实际使用的PyPTO/runtime revision：

- 与bundled patch base完全一致：可在独立worktree应用patch并运行全套测试；
- revision不同：按 `pypto-timewarp/references/v10-edge-boundary.md` 移植，重新审计descriptor/shared-memory ABI、scheduler completion/fanout/dispatch路径和terminal result；
- 非a2a3 backend或无对应edge hook：不能宣称支持v10，先实现backend等价边界。

模型使用不同TP/EP拓扑时，必须测试fan-in maximum、sibling edge独立、pre-readiness callback、virtual retirement、多rank terminal pairing和magic isolation。

## 9. 执行通用 Workflow

adapter和matrix就绪后，回到顶层固定流程：

```text
inspect -> matrix -> profile -> export -> fit -> holdout
        -> memory + reachability
        -> shared execution-model
             |-> sleep-plan -> sleep-validation
             `-> v10 timewarp-plan -> timewarp-validation
        -> shared JIT precompile before either validation
        -> selected mode acceptance -> mode-specific bundle
```

不得为新模型跳过holdout、memory、reachability、JIT或traffic bracket。

## 10. 完成判定

只有以下条件全满足，才能说“该模型已适配”：

- 所有enabled program和reachable child均modeled/preserved；
- collective无opaque gap；
- control ABI和memory lifecycle有source/runtime证据；
- train/holdout隔离且latency validation通过；
- v10 runtime magic、paired rank和edge tests通过；
- JIT cache完整并hash绑定；
- 目标physical topology上的独立traffic bracket通过项目阈值；
- bundle能在support domain外启动前拒绝请求。

在此之前使用“接入中”“structural-only”或“diagnostic”，不能写成formal accepted。

## Agent 输出要求

agent开始新模型接入时，先向用户报告：

1. 已发现和仍缺失的环境/负载字段；
2. 识别出的Dense/MoE/Hybrid/Speculative/Cache能力；
3. program与collective初步inventory；
4. 要创建的adapter/matrix文件；
5. 需要NPU的采集阶段和可先离线完成的阶段；
6. 当前阻塞项及其fail-closed影响。

随后直接创建实现和运行可执行的离线检查；只有缺少会改变support domain的用户信息时才暂停询问。
