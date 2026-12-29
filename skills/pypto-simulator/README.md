# PyPTO Simulator Skill

Portable agent skill for building a PyPTO simulator from a user workload: execution discovery, operator profiling, scalar kernel latency modeling, strict sleep replacement, v10 edge-aware timewarp, JIT precompile, and adjacent native/simulator accuracy validation.

The skill is automatically discoverable from `.agents/skills/pypto-simulator/SKILL.md`. Typical triggers include “simulate a pypto-serving model”, “build a simulator for a newly integrated model”, “profile PyPTO kernels”, “build sleep/timewarp”, and “precompile the simulator JIT cache”.

## Maturity

This is an initial preview. It establishes the primary intake, capture, latency-model, sleep, JIT, traffic-validation, and bundle workflow, and fixes the v10 runtime-local per-edge timewarp direction. The Python contract suite passes, but model families, distributed topologies, runtime revisions, cache/state lifecycles, and hardware accuracy brackets have not been validated broadly enough for production claims. Every deployment must remain fail closed and produce workload-specific native/simulator evidence.

## Flow

```text
workload intake
  -> static execution inventory
  -> validated capture matrix (feature x program x nested slot x rank)
  -> one all-surface structural capture
  -> targeted native kernel evidence
  -> independent latency holdout
  -> strict shared execution model
       |-> sleep plan -> native-A / sleep / native-B validation
       `-> v10 per-edge timewarp plan -> native-A / timewarp / native-B validation
  -> shared JIT precompile before either validation branch
  -> mode-specific hash-bound bundle
```

The generic implementation never branches on model names. Model-specific program inventory, control ABI, matrix projection and serving bridge live in an external adapter/reference selected by `PYPTO_MODEL_ADAPTER_PATH`. A model without an existing external reference automatically enters `references/new-model-onboarding.md`; the agent derives its architecture, execution surface, collectives, ABI, memory lifecycle and profile matrix from source/runtime evidence before using the common workflow.

## Layout

```text
pypto-simulator/
|-- SKILL.md                         agent entry and full runbook
|-- scripts/pypto_simulator.py       schema-v3 mode-independent workflow/bundle/launch CLI
|-- scripts/precompile_jit.py        persistent JIT cache inventory
|-- pypto-common/                    contracts, adapter loader and dispatch capture helper
|-- pypto-profile/                   control/kernel/memory/traffic evidence
|-- pypto-latency-model/             scalar fit and holdout
|-- pypto-emulate/                   strict plan, sleep and E2E validation
|-- pypto-timewarp/                  v10 causal runtime and source patches
|-- references/                      portable implementation references
`-- examples/                        generic contract fixtures
```

## Contracts

- Performance key: `(kernel_name, ordered_input_shapes)`.
- Dynamic synchronization waits remain native control, not latency samples.
- v10 timewarp uses `runtime_local + per_edge_boundary_insertion` with metadata magic `0x5059545E` and terminal magic `0x5059544F43545738`.
- Native and timewarp metrics must use aligned `run_batch`, worker and token-commit boundaries.
- Unknown shape/child/collective/memory/runtime identity fails closed.
- Capture begins only after the offline matrix is complete; overwrite-prone DFX is snapshotted after each dispatch.
- Hook installation is class-idempotent and bootstrap failure terminates before serving startup. PTOAS is a compiler subprocess and never inherits serving, profiling, admission, step-timing or timewarp hooks.
- Strict runtime terminal records require complete rank pairing and `modeled_subtasks == total_subtasks`.
- Runtime-local results remain diagnostic until the requested physical topology passes an independent adjacent bracket.

## Validation Boundary

The published skill intentionally excludes development tests and generated local artifacts. Validation belongs to the source-development workflow and release CI; hardware profiles, holdouts, local paths, error tables, and acceptance evidence remain outside the skill. Every deployed bundle must still produce workload-specific evidence before acceptance.
