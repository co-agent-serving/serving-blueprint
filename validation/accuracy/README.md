# 准确率验证

读取 `TASK_INPUT.accuracy` 的数据集、split、max output、并发和门槛。保留完整 split 的逐题结果、有效分母、错误、截断、summary 和最终制品身份。性能达标后直接运行完整 split。

按 AISBench 输出生成 JSON，填写任务的 `dataset_config`、`split`、实际 `dataset_revision`、从完整 split 枚举得到的 `expected_samples`、逐题评分记录得到的 `scored_samples`、`request_errors` 和数值型 `accuracy_score_percent`。使用最终候选的 `identity`，保留数据集样本清单、预测和评分日志供复核。[AISBench 操作步骤](../../skills/opt-pypto-serving/ais-bench-eval/SKILL.md) · [制品身份](../delivery/README.md)

~~~bash
python -m validation.accuracy.run_accuracy \
  --summary "$EVIDENCE_DIR/accuracy.json" --spec "$TASK_INPUT"
~~~
