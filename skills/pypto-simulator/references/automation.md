# Automation Workflow

`scripts/pypto_simulator.py` is the portable user entry. It executes a model-provided schema-v3 workflow, resumes hash-matching stages, assembles a mode-specific strict bundle, and launches sleep/timewarp without model-name branches. Schema-v2 remains read-only legacy compatibility.

## Generate

```bash
python scripts/pypto_simulator.py generate \
  --workflow /path/to/workflow.json \
  --output /path/to/workspace \
  --resume
```

`--workflow` is an explicit JSON file, not a model spec. Each stage contains `name`, argv-array `command`, optional `cwd`/`env`, relative `outputs`, and `depends_on`. Commands are never shell strings.

## Required DAG

Schema-v3 declares a unique non-empty `modes` array. Common stages run once; selected mode branches are independent:

```text
inspect -> matrix -> profile -> export -> fit -> model-validation
inspect -> memory
profile -> reachability

model-validation + memory + reachability
  -> execution-model
  -> precompile

execution-model -> sleep-plan -> sleep-validation       (mode=sleep)
execution-model -> timewarp-plan -> timewarp-validation (mode=timewarp)
selected validation(s) -> acceptance
```

Each `<mode>-validation` must transitively depend on `precompile`, so first-JIT work cannot contaminate metrics. The timewarp branch must not depend on `sleep-plan`, `sleep-validation` or sleep acceptance.

## Stage Outputs

| Stage | Required content |
| --- | --- |
| inspect | source/checkpoint/runtime/toolchain/topology/program identity |
| matrix | 首次设备启动前通过校验的capture manifest：scheduler features、top-level programs、nested task slots、logical ranks、触发workload和独立重复计划 |
| profile | clean native dispatch inventory |
| export | duration-free control manifests and scalar kernel profiles |
| fit | kernel model manifest |
| model-validation | independent coverage/error/critical-path report |
| memory | exact operation/lifecycle/footprint model |
| reachability | compiled child modeled/preserved/unreachable audit |
| execution-model | mode-neutral strict task/kernel/control/memory model |
| sleep-plan | sleep policy hash-bound to the shared execution model |
| timewarp-plan | v10 edge-aware plan hash-bound to the shared execution model |
| precompile | JIT cache inventory bound to runtime identity |
| sleep-validation | adjacent native-A/sleep/native-B per-case metrics |
| timewarp-validation | adjacent native-A/timewarp/native-B per-case metrics |
| acceptance | selected-mode threshold, lease, completion, lifecycle and eligibility verdict |

`matrix` stage必须运行`pypto-profile/scripts/prepare_capture_matrix.py`或等价的schema validator，并产出`ready_for_collection=true`。如果generated nested inventory只能由JIT产生，允许一次bounded discovery；它必须覆盖所有静态已知surface、逐dispatch snapshot，并作为正式结构证据继续使用。不得用多个trial-and-error server startup代替matrix stage。

workflow和adapter还必须从workload/runtime contracts生成可直接执行的argv-array launcher，显式传入adapter、runtime、cache、plan、traffic和physical placement；不得要求agent参考旧workspace shell脚本才能启动。structural launcher接受运行时选择的兼容空闲设备组，formal launcher从acceptance contract固定目标topology。

Each stage output is hashed in `workflow_state.json`. A stage can resume only when command digest, dependencies and all output hashes still match. A changed upstream stage invalidates downstream stages.

## Workflow Shape

Minimal skeleton:

```json
{
  "schema_version": 3,
  "modes": ["timewarp"],
  "stages": [
    {
      "name": "inspect",
      "command": ["python", "model_tools.py", "inspect", "--output", "artifacts/inspect.json"],
      "outputs": ["artifacts/inspect.json"]
    }
  ],
  "bundle": {
    "execution_model": "artifacts/execution-model.json",
    "timewarp_plan": "artifacts/timewarp/simulation_plan.json",
    "memory_profile": "artifacts/memory.json",
    "adapter": "model/model_adapter.py",
    "acceptance": "artifacts/acceptance.json",
    "jit_manifest": "artifacts/jit-precompile.json",
    "traffic_contract": "artifacts/traffic-contract.json",
    "traffic_evidence": "artifacts/traffic-evidence.json",
    "serving_command": ["python", "run_workload.py"],
    "serving_cwd": ".",
    "serving_env": {},
    "runtime": {
      "python": "/path/to/runtime-python",
      "ptoas_root": "/path/to/ptoas",
      "pypto_lib": "/path/to/pypto",
      "pypto_cache_dir": "/path/to/workspace/runtime-cache",
      "pypto_serving": "/path/to/serving",
      "runtime_lib_dir": "/path/to/v10-runtime/lib"
    }
  }
}
```

The example paths are placeholders resolved by the model workflow. Published skill files must not contain a developer's absolute path.

## Bundle and Launch

Manual bundle assembly:

```bash
python scripts/pypto_simulator.py bundle \
  --execution-model /path/to/execution-model.json \
  --timewarp-plan /path/to/timewarp-plan.json \
  --memory-profile /path/to/memory.json \
  --adapter /path/to/adapter.py \
  --acceptance /path/to/acceptance.json \
  --jit-manifest /path/to/jit-precompile.json \
  --serving-command-json '["python","run_workload.py"]' \
  --runtime-json '{"pypto_cache_dir":"/path/to/cache"}' \
  --output /path/to/bundle
```

Launch revalidates bundle artifact hashes before executing:

```bash
python scripts/pypto_simulator.py launch \
  --bundle /path/to/simulation_bundle.json \
  --mode timewarp --output /path/to/run
```

A request goes through the adapter support-domain gate before HTTP:

```bash
python scripts/pypto_simulator.py request \
  --bundle /path/to/simulation_bundle.json \
  --base-url http://127.0.0.1:8000 \
  --payload-json '{"prompt":"...","max_tokens":2}'
```

## Formal Traffic

For every case, materialize deterministic requests and execute an adjacent bracket for each selected mode: `native-A -> sleep -> native-B` or `native-A -> timewarp -> native-B`. Verify empty-device preflight, PID/ranks, lease, exact token/finish completion, timing boundaries and pending/deadline state. A contaminated leg invalidates only that mode's bracket; another topology, old leg or the other mode cannot fill the gap.

## Local Results and Prune

Workflow workspaces and heavy artifacts live outside the repository. The skill contains schemas, scripts, references, fixtures and source patches only.

```bash
python scripts/pypto_simulator.py prune --root /path/to/workspace
python scripts/pypto_simulator.py prune --root /path/to/workspace --apply --report /path/to/prune.json
```

Prune only removes derived visualization files when complete raw evidence coexists. It never deletes runtime cache, user artifacts or external process state.
