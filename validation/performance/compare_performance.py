#!/usr/bin/env python3
"""Compare matching baseline and candidate latency cases."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("baseline")
    parser.add_argument("candidate")
    args = parser.parse_args()
    baseline = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
    candidate = json.loads(Path(args.candidate).read_text(encoding="utf-8"))
    left = {case["id"]: case for case in baseline["cases"]}
    right = {case["id"]: case for case in candidate["cases"]}
    if set(left) != set(right):
        raise SystemExit("baseline 和 candidate 的 case 集合不一致")
    cases = []
    for case_id in sorted(left):
        cases.append({
            "id": case_id,
            "ttft_ratio": right[case_id]["ttft"] / left[case_id]["ttft"],
            "tpot_ratio": right[case_id]["tpot"] / left[case_id]["tpot"],
        })
    print(json.dumps({"cases": cases}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
