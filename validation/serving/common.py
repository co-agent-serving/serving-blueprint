"""Shared helpers for generated-serving validation."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def load_yaml(path: Path) -> dict[str, Any]:
    try:
        import yaml
    except ImportError as exc:
        raise RuntimeError("PyYAML is required for serving validation") from exc
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected mapping in {path}")
    return value


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected object in {path}")
    return value


def result(check_id: str, feature: str, status: str, *, expected=None, observed=None,
           evidence=None, error=None) -> dict[str, Any]:
    item = {
        "id": check_id,
        "feature": feature,
        "status": status,
        "expected": {} if expected is None else expected,
        "observed": {} if observed is None else observed,
        "evidence": [str(path) for path in (evidence or [])],
    }
    if error:
        item["error"] = str(error)
    return item


def feature_set(spec: dict[str, Any]) -> tuple[set[str], set[str], set[str]]:
    features = spec.get("features") or {}
    if not isinstance(features, dict):
        raise ValueError("features must be a mapping")
    return (
        set(features.get("required") or []),
        set(features.get("optional") or []),
        set(features.get("disabled") or []),
    )


def metric_names(prometheus_text: str) -> set[str]:
    names: set[str] = set()
    for line in prometheus_text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.match(r"([a-zA-Z_:][a-zA-Z0-9_:]*)", line)
        if match:
            names.add(match.group(1))
    return names


def trace_events(path: Path) -> list[dict[str, Any]]:
    trace = load_json(path)
    events = trace.get("traceEvents")
    if not isinstance(events, list):
        raise ValueError("trace must contain traceEvents")
    return [event for event in events if isinstance(event, dict)]
