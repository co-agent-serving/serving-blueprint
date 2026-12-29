#!/usr/bin/env python3
"""Compile and validate the complete capture surface before NPU collection."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any


class CaptureMatrixError(ValueError):
    pass


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _require_list(value: Any, field: str) -> list[Any]:
    if not isinstance(value, list) or not value:
        raise CaptureMatrixError(f"{field} must be a non-empty array")
    return value


def _normalize_ranks(program: dict[str, Any], world_size: int) -> list[int]:
    placement = program.get("placement")
    if not isinstance(placement, dict):
        raise CaptureMatrixError(f"program {program.get('name')!r} has no placement object")
    ranks = sorted({int(rank) for rank in _require_list(placement.get("expected_ranks"), "expected_ranks")})
    if ranks[0] < 0 or ranks[-1] >= world_size:
        raise CaptureMatrixError(
            f"program {program.get('name')!r} has ranks outside world_size={world_size}"
        )
    kind = placement.get("kind")
    if kind not in {"all_ranks", "rank_subset", "leader_only"}:
        raise CaptureMatrixError(f"program {program.get('name')!r} has invalid placement kind {kind!r}")
    if kind == "all_ranks" and ranks != list(range(world_size)):
        raise CaptureMatrixError(f"program {program.get('name')!r} all_ranks placement is incomplete")
    if kind == "leader_only" and len(ranks) != 1:
        raise CaptureMatrixError(f"program {program.get('name')!r} leader_only placement needs one rank")
    return ranks


def _cell_id(cell: dict[str, Any]) -> str:
    digest = hashlib.sha256(_canonical(cell).encode("ascii")).hexdigest()[:16]
    return f"capture-{digest}"


def _build_cells(inventory: dict[str, Any]) -> list[dict[str, Any]]:
    topology = inventory.get("topology")
    if not isinstance(topology, dict) or int(topology.get("world_size", 0)) < 1:
        raise CaptureMatrixError("topology.world_size must be a positive integer")
    world_size = int(topology["world_size"])
    programs = _require_list(inventory.get("programs"), "programs")
    names: set[str] = set()
    cells: list[dict[str, Any]] = []
    for raw_program in programs:
        if not isinstance(raw_program, dict):
            raise CaptureMatrixError("each program must be an object")
        name = str(raw_program.get("name", "")).strip()
        compiled_program = str(raw_program.get("compiled_program", "")).strip()
        if not name or not compiled_program:
            raise CaptureMatrixError("each program needs name and compiled_program")
        if name in names:
            raise CaptureMatrixError(f"duplicate program {name!r}")
        names.add(name)
        ranks = _normalize_ranks(raw_program, world_size)
        feature_variants = _require_list(
            raw_program.get("feature_variants"), f"program {name} feature_variants"
        )
        nested_slots = _require_list(
            raw_program.get("nested_task_slots"), f"program {name} nested_task_slots"
        )
        normalized_features: set[str] = set()
        normalized_slots: set[str] = set()
        for feature in feature_variants:
            if not isinstance(feature, dict):
                raise CaptureMatrixError(f"program {name} feature variants must be objects")
            encoded = _canonical(feature)
            if encoded in normalized_features:
                raise CaptureMatrixError(f"program {name} has duplicate feature variant {feature}")
            normalized_features.add(encoded)
        for raw_slot in nested_slots:
            slot = str(raw_slot).strip()
            if not slot or slot == "*":
                raise CaptureMatrixError(f"program {name} has unresolved nested task slot {raw_slot!r}")
            if slot in normalized_slots:
                raise CaptureMatrixError(f"program {name} has duplicate nested task slot {slot!r}")
            normalized_slots.add(slot)
        performance_required = bool(raw_program.get("performance_required", True))
        for feature in feature_variants:
            for slot in sorted(normalized_slots):
                for rank in ranks:
                    body = {
                        "program": name,
                        "compiled_program": compiled_program,
                        "feature": feature,
                        "nested_task_slot": slot,
                        "logical_rank": rank,
                        "performance_required": performance_required,
                    }
                    cells.append({"cell_id": _cell_id(body), **body})
    return cells


def _selector_matches(selector: dict[str, Any], cell: dict[str, Any]) -> bool:
    program = selector.get("program")
    if program not in {"*", cell["program"]}:
        return False
    feature = selector.get("feature", "*")
    if feature != "*" and feature != cell["feature"]:
        return False
    slots = selector.get("nested_task_slots", "*")
    if slots != "*" and cell["nested_task_slot"] not in slots:
        return False
    ranks = selector.get("logical_ranks", "*")
    if ranks != "*" and cell["logical_rank"] not in [int(rank) for rank in ranks]:
        return False
    return True


def compile_matrix(inventory: dict[str, Any], baseline_repeats: int = 3) -> dict[str, Any]:
    if int(inventory.get("schema_version", 0)) != 1:
        raise CaptureMatrixError("inventory schema_version must be 1")
    if baseline_repeats < 1:
        raise CaptureMatrixError("baseline_repeats must be positive")
    cells = _build_cells(inventory)
    workloads = _require_list(inventory.get("workloads"), "workloads")
    workload_ids: set[str] = set()
    structural: dict[str, list[str]] = {cell["cell_id"]: [] for cell in cells}
    performance: dict[str, int] = {cell["cell_id"]: 0 for cell in cells}
    normalized_workloads: list[dict[str, Any]] = []
    errors: list[str] = []

    for raw_workload in workloads:
        if not isinstance(raw_workload, dict):
            raise CaptureMatrixError("each workload must be an object")
        workload_id = str(raw_workload.get("id", "")).strip()
        if not workload_id or workload_id in workload_ids:
            raise CaptureMatrixError(f"workload id is empty or duplicated: {workload_id!r}")
        workload_ids.add(workload_id)
        repeats = int(raw_workload.get("independent_repeats", 0))
        if repeats < 1:
            raise CaptureMatrixError(f"workload {workload_id!r} needs positive independent_repeats")
        purposes = set(_require_list(raw_workload.get("purposes"), f"workload {workload_id} purposes"))
        if not purposes or not purposes <= {"structural", "performance"}:
            raise CaptureMatrixError(f"workload {workload_id!r} has invalid purposes {sorted(purposes)}")
        selectors = _require_list(raw_workload.get("covers"), f"workload {workload_id} covers")
        matched: set[str] = set()
        for selector in selectors:
            if not isinstance(selector, dict):
                raise CaptureMatrixError(f"workload {workload_id!r} selectors must be objects")
            selector_matches = [cell for cell in cells if _selector_matches(selector, cell)]
            if not selector_matches:
                errors.append(f"workload {workload_id}: selector matches no capture cell: {_canonical(selector)}")
            matched.update(cell["cell_id"] for cell in selector_matches)
        for cell_id in matched:
            if "structural" in purposes:
                structural[cell_id].append(workload_id)
            if "performance" in purposes:
                performance[cell_id] += repeats
        normalized_workloads.append(
            {
                "id": workload_id,
                "purposes": sorted(purposes),
                "independent_repeats": repeats,
                "matched_cell_count": len(matched),
                "covers": selectors,
            }
        )

    missing_structural = sorted(cell_id for cell_id, owners in structural.items() if not owners)
    missing_performance = sorted(
        cell["cell_id"]
        for cell in cells
        if cell["performance_required"] and performance[cell["cell_id"]] < baseline_repeats
    )
    if missing_structural:
        errors.append(f"{len(missing_structural)} cells have no structural workload")
    if missing_performance:
        errors.append(
            f"{len(missing_performance)} performance cells have fewer than {baseline_repeats} independent repeats"
        )

    rows = []
    for cell in cells:
        cell_id = cell["cell_id"]
        rows.append(
            {
                **cell,
                "structural_workloads": sorted(structural[cell_id]),
                "planned_independent_repeats": performance[cell_id],
            }
        )
    source_digest = hashlib.sha256(_canonical(inventory).encode("ascii")).hexdigest()
    return {
        "schema_version": 1,
        "kind": "pypto_capture_matrix",
        "source_inventory_sha256": source_digest,
        "ready_for_collection": not errors,
        "baseline_repeats": baseline_repeats,
        "cell_count": len(rows),
        "program_count": len({cell["program"] for cell in rows}),
        "workloads": normalized_workloads,
        "cells": rows,
        "missing_structural_cell_ids": missing_structural,
        "missing_performance_cell_ids": missing_performance,
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline-repeats", type=int, default=3)
    args = parser.parse_args()
    try:
        inventory = json.loads(args.inventory.read_text(encoding="utf-8"))
        if not isinstance(inventory, dict):
            raise CaptureMatrixError("inventory root must be an object")
        result = compile_matrix(inventory, args.baseline_repeats)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if not result["ready_for_collection"]:
        print("error: capture matrix is incomplete; see output errors", file=sys.stderr)
        return 3
    print(
        f"capture matrix ready: programs={result['program_count']} cells={result['cell_count']}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
