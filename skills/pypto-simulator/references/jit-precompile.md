# JIT Precompile

预编译的目标是把 admitted control families 对应的 PyPTO/PTOAS/generated runtime artifacts填入持久 cache，使后续 sleep/timewarp直接命中。它不产生性能 evidence，也不能替代 native profile。

## 前置条件

- source、checkpoint、runtime、toolchain、CANN和topology identity已冻结；
- shared strict execution model已生成，所请求的sleep/timewarp plan已从它独立派生；
- 模型 adapter能为每个 admitted control family生成 compile/warmup request；
- cache目录位于 workspace中，不复用身份未知的全局 cache。

## 执行

对模型矩阵的所有 program/feature family运行模型特定 precompile command：

```bash
python scripts/precompile_jit.py \
  --cache-dir /path/to/workspace/runtime-cache \
  --manifest /path/to/workspace/jit-precompile.json \
  --runtime-identity /path/to/runtime-identity.json \
  --require-glob 'jit/artifacts/**/generated/artifact_manifest.json' \
  --cwd /path/to/serving \
  --env PYPTO_MODEL_ADAPTER_PATH=/path/to/adapter.py \
  -- /path/to/runtime-python model_precompile.py --matrix /path/to/matrix.json
```

wrapper设置`PYPTO_CACHE=1`和`PYPTO_CACHE_DIR`，执行command，hash cache中每个文件并生成`pypto_jit_precompile_manifest`。manifest只记录override变量名，不记录可能包含凭据的值。模型command负责真正触发JIT；wrapper不猜模型入口。PTOAS是编译器子进程，不得继承serving、profiling、admission、step-timing、sleep或timewarp hook。

## 完整性

manifest至少证明：

- command成功且cache非空；
- required globs全部命中；
- artifact相对路径、大小和SHA256已记录；
- runtime identity文件已hash绑定；
- matrix中的每个 admitted program/control family有对应 compile audit；
- timewarp runtime libraries与plan要求的 metadata/result magic一致。

如果 cache artifact manifest自身记录 source/runtime/toolchain identity，必须逐项与 workflow inspect输出比较。仅目录存在或一次请求成功不代表预编译完整。

## 使用

bundle runtime配置显式设置 `pypto_cache_dir`、`python`、`ptoas_root`、`pypto_lib`、`pypto_serving` 和 v10 `runtime_lib_dir`。launcher不提供开发者路径默认值。迁移到其他机器时可复制cache，但启动前必须重验所有 artifact hash和环境 identity；不匹配则重新编译。

## 禁止项

- 不把首次运行的 JIT wall time纳入 kernel duration或 E2E精度；
- 不在 train/holdout/native/simulator legs间切换不同 cache identity；
- 不把 cache hit伪装成 source compatibility；
- 不发布 cache binary而不同时发布其 manifest、base source revision和toolchain identity。
