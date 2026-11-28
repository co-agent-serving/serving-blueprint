#!/usr/bin/env python3
"""Validate required external model, runtime, device, and serving inputs."""

import argparse
import json
from pathlib import Path


def load(path):
    try:
        import yaml
    except ImportError as exc:
        raise SystemExit("需要 PyYAML 才能读取 serving_spec.yaml") from exc
    with Path(path).open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input")
    args = parser.parse_args()
    data = load(args.input)
    required = [
        ("task.mode", data.get("task", {}).get("mode")),
        ("model.model_root", data.get("model", {}).get("model_root")),
        ("deployment.pypto_env_script", data.get("deployment", {}).get("pypto_env_script")),
        ("deployment.device_assignment", data.get("deployment", {}).get("device_assignment")),
        ("workload.performance_cases", data.get("workload", {}).get("performance_cases")),
    ]
    missing = [name for name, value in required if value in (None, "", [])]
    if missing:
        raise SystemExit("缺少输入字段: " + ", ".join(missing))
    if data["task"]["mode"] not in {"generate", "upgrade"}:
        raise SystemExit("task.mode 必须是 generate 或 upgrade")
    model_root = Path(data["model"]["model_root"])
    env_script = Path(data["deployment"]["pypto_env_script"])
    result = {
        "task_mode": data["task"]["mode"],
        "model_root": str(model_root),
        "model_root_exists": model_root.is_dir(),
        "pypto_env_script": str(env_script),
        "pypto_env_script_exists": env_script.is_file(),
        "device_assignment": data["deployment"]["device_assignment"],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["model_root_exists"] or not result["pypto_env_script_exists"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
