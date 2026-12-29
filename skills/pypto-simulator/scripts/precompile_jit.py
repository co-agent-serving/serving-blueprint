#!/usr/bin/env python3
"""Populate and inventory a portable PyPTO persistent JIT cache."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class PrecompileError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _inventory(root: Path) -> list[dict[str, Any]]:
    records = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        records.append(
            {
                "path": path.relative_to(root).as_posix(),
                "bytes": path.stat().st_size,
                "sha256": _sha256(path),
            }
        )
    return records


def _parse_assignment(value: str) -> tuple[str, str]:
    key, separator, assignment = value.partition("=")
    if not separator or not key or "\0" in value:
        raise argparse.ArgumentTypeError("environment overrides must use KEY=VALUE")
    return key, assignment


def parse_args() -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--runtime-identity", type=Path)
    parser.add_argument(
        "--require-glob",
        action="append",
        default=[],
        help="cache-relative artifact glob that must match; repeat as needed",
    )
    parser.add_argument(
        "--env",
        action="append",
        default=[],
        type=_parse_assignment,
        metavar="KEY=VALUE",
    )
    parser.add_argument("--cwd", type=Path)
    args, command = parser.parse_known_args()
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        parser.error("a model-specific compile/warmup command is required after --")
    return args, command


def precompile(
    *,
    cache_dir: Path,
    manifest: Path,
    command: list[str],
    cwd: Path | None,
    environment: dict[str, str],
    runtime_identity: Path | None,
    required_globs: list[str],
) -> Path:
    cache_dir = cache_dir.expanduser().resolve()
    manifest = manifest.expanduser().resolve()
    if manifest.exists():
        raise PrecompileError(f"refusing existing manifest: {manifest}")
    if runtime_identity is not None:
        runtime_identity = runtime_identity.expanduser().resolve()
        if not runtime_identity.is_file():
            raise PrecompileError(f"runtime identity does not exist: {runtime_identity}")
    resolved_cwd = cwd.expanduser().resolve() if cwd else Path.cwd().resolve()
    if not resolved_cwd.is_dir():
        raise PrecompileError(f"working directory does not exist: {resolved_cwd}")

    cache_dir.mkdir(parents=True, exist_ok=True)
    before = {record["path"]: record["sha256"] for record in _inventory(cache_dir)}
    child_env = os.environ.copy()
    child_env.update(environment)
    child_env["PYPTO_CACHE"] = "1"
    child_env["PYPTO_CACHE_DIR"] = str(cache_dir)
    started = datetime.now(timezone.utc).isoformat()
    result = subprocess.run(command, cwd=resolved_cwd, env=child_env, check=False)
    ended = datetime.now(timezone.utc).isoformat()
    if result.returncode != 0:
        raise PrecompileError(f"precompile command failed with return code {result.returncode}")

    inventory = _inventory(cache_dir)
    if not inventory:
        raise PrecompileError("precompile command produced an empty JIT cache")
    for pattern in required_globs:
        if not any(path.is_file() for path in cache_dir.glob(pattern)):
            raise PrecompileError(f"required JIT artifact glob did not match a file: {pattern}")
    changed = [
        record["path"]
        for record in inventory
        if before.get(record["path"]) != record["sha256"]
    ]
    identity_record = None
    if runtime_identity is not None:
        identity_record = {
            "path": str(runtime_identity),
            "bytes": runtime_identity.stat().st_size,
            "sha256": _sha256(runtime_identity),
        }
    payload = {
        "schema_version": 1,
        "kind": "pypto_jit_precompile_manifest",
        "status": "ready",
        "started_at": started,
        "ended_at": ended,
        "command": command,
        "cwd": str(resolved_cwd),
        "cache_dir": str(cache_dir),
        "environment_override_keys": sorted(environment),
        "runtime_identity": identity_record,
        "required_globs": required_globs,
        "artifact_count": len(inventory),
        "changed_artifact_count": len(changed),
        "changed_artifacts": changed,
        "artifacts": inventory,
    }
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    args, command = parse_args()
    try:
        output = precompile(
            cache_dir=args.cache_dir,
            manifest=args.manifest,
            command=command,
            cwd=args.cwd,
            environment=dict(args.env),
            runtime_identity=args.runtime_identity,
            required_globs=args.require_glob,
        )
    except (OSError, PrecompileError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
