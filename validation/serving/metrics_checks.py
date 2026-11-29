"""Prometheus metrics checks for generated serving systems."""

from __future__ import annotations

import re
from typing import Any

from .common import metric_names, result


_SAMPLE_RE = re.compile(
    r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{[^}]*\})?\s+"
    r"([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)"
)


def _family_base(name: str) -> str:
    name = name.rsplit(":", 1)[-1]
    for suffix in ("_bucket", "_count", "_sum", "_created"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


def _matching_family(names: set[str], aliases: list[str]) -> str | None:
    for name in sorted(names):
        if _family_base(name) in aliases:
            return name
    return None


def metric_samples(text: str) -> dict[str, float]:
    samples: dict[str, float] = {}
    for line in text.splitlines():
        match = _SAMPLE_RE.match(line.strip())
        if not match:
            continue
        name, value = match.groups()
        samples[name] = samples.get(name, 0.0) + float(value)
    return samples


def check_metric_families(
    text: str,
    contract: dict[str, Any],
    *,
    feature: str = "ttft-tpot-observability",
) -> dict[str, Any]:
    names = metric_names(text)
    families = contract.get("metrics") or {}
    missing: dict[str, list[str]] = {}
    matched: dict[str, str] = {}
    for semantic, aliases in families.items():
        candidate = _matching_family(names, aliases)
        if candidate:
            matched[semantic] = candidate
        else:
            missing[semantic] = list(aliases)
    status = "passed" if not missing else "failed"
    return result(
        "metrics.families",
        feature,
        status,
        expected={"semantic_families": sorted(families)},
        observed={"matched": matched, "metric_count": len(names)},
        error=f"missing metric families: {sorted(missing)}" if missing else None,
    )


def check_metric_deltas(before: str, after: str) -> dict[str, Any]:
    before_names = metric_names(before)
    after_names = metric_names(after)
    new_names = sorted(after_names - before_names)
    before_samples = metric_samples(before)
    after_samples = metric_samples(after)
    increased = sorted(
        name for name, value in after_samples.items()
        if value > before_samples.get(name, 0.0)
    )
    return result(
        "metrics.deltas",
        "ttft-tpot-observability",
        "passed" if after_names and increased else "failed",
        expected={"after_request_metrics": True, "counter_or_histogram_increased": True},
        observed={
            "before_count": len(before_names),
            "after_count": len(after_names),
            "new_names": new_names,
            "increased": increased,
        },
        error=(
            "metrics response is empty after request"
            if not after_names
            else "no numeric metric sample increased after request"
            if not increased
            else None
        ),
    )
