#!/usr/bin/env python3
"""Materialize a sleep-mode plan from a strict shared execution model."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_sleep_plan(model: dict[str, Any], source: Path | None = None) -> dict[str, Any]:
    if model.get("schema_version") != 1:
        raise ValueError("execution model must use schema_version 1")
    if model.get("artifact_kind") != "pypto_strict_execution_model":
        raise ValueError("sleep plan requires a strict shared execution model")
    if model.get("backend") != "a2a3":
        raise ValueError("sleep plan requires an a2a3 execution model")
    coverage = model.get("coverage")
    if not isinstance(coverage, dict) or coverage.get("strict_ready") is not True:
        raise ValueError("execution model is not strict-ready")
    if coverage.get("fail_closed_callable_ids") or coverage.get("unmodeled_execution"):
        raise ValueError("execution model has unresolved execution coverage")

    plan = dict(model)
    plan.pop("artifact_kind", None)
    plan["execution_mode"] = "sleep"
    plan["execution_model_required"] = True
    if source is not None:
        resolved = source.expanduser().resolve()
        plan["source_execution_model"] = {
            "path": str(resolved),
            "sha256": _sha256(resolved),
        }
    return plan


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execution-model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        model = json.loads(args.execution_model.read_text(encoding="utf-8"))
        if not isinstance(model, dict):
            raise ValueError("execution model root must be an object")
        plan = build_sleep_plan(model, args.execution_model)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
