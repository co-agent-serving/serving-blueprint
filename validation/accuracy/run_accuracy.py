#!/usr/bin/env python3
"""Validate an accuracy summary against the frozen input threshold."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary", required=True)
    parser.add_argument("--threshold", required=True, type=float)
    args = parser.parse_args()
    summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
    score = float(summary["accuracy_score_percent"])
    result = {"score_percent": score, "threshold_percent": args.threshold, "passed": score >= args.threshold}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["passed"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
