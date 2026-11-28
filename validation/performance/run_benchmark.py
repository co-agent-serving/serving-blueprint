#!/usr/bin/env python3
"""Validate a completed benchmark summary against the requested latency bound."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("summary")
    parser.add_argument("--max-slowdown", required=True, type=float)
    args = parser.parse_args()
    summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
    cases = summary.get("cases", [])
    if not cases:
        raise SystemExit("benchmark summary 缺少 cases")
    failures = []
    for case in cases:
        for metric in ("ttft", "tpot"):
            ratio = case[metric]["candidate"] / case[metric]["baseline"]
            case[metric]["ratio"] = ratio
            if ratio > args.max_slowdown:
                failures.append({"case": case.get("id"), "metric": metric, "ratio": ratio})
    result = {"max_slowdown": args.max_slowdown, "failures": failures, "passed": not failures, "cases": cases}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if failures:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
