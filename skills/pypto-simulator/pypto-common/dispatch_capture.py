"""Concurrency-safe primitives for adapter-owned structural captures."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any, Mapping


_INSTALL_LOCK = threading.Lock()


def claim_class_hook(owner: type[Any], marker: str) -> bool:
    """Claim a hook on its patched class, surviving duplicate module loads."""
    if not marker.startswith("_pypto_"):
        raise ValueError("hook marker must start with _pypto_")
    with _INSTALL_LOCK:
        if bool(getattr(owner, marker, False)):
            return False
        setattr(owner, marker, True)
        return True


class DispatchCaptureSession:
    """Allocate ordinals and persist overwrite-prone DFX after each dispatch."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.snapshot_root = self.root / "dispatch-snapshots"
        self.snapshot_root.mkdir(parents=True, exist_ok=True)
        self._state_lock = threading.Lock()
        self._program_locks: dict[str, threading.Lock] = {}
        self._ordinals: dict[str, int] = {}

    def program_lock(self, program: str) -> threading.Lock:
        """Return the lock adapters must hold through dispatch and snapshot."""
        with self._state_lock:
            return self._program_locks.setdefault(program, threading.Lock())

    def next_ordinal(self, program: str) -> int:
        with self._state_lock:
            ordinal = self._ordinals.get(program, 0) + 1
            self._ordinals[program] = ordinal
            return ordinal

    @staticmethod
    def _component(value: str) -> str:
        cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._")
        if not cleaned:
            raise ValueError(f"invalid empty capture path component from {value!r}")
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]
        return f"{cleaned}-{digest}"

    def snapshot(
        self,
        *,
        program: str,
        ordinal: int,
        sources: Mapping[str, Path],
        metadata: Mapping[str, Any] | None = None,
    ) -> Path:
        """Copy one dispatch while the caller still holds program_lock(program)."""
        if ordinal < 1:
            raise ValueError("dispatch ordinal must be positive")
        if not sources:
            raise ValueError("snapshot sources must not be empty")
        destination = (
            self.snapshot_root
            / f"{self._component(program)}-{ordinal:06d}"
            / f"pid-{os.getpid()}"
        )
        if destination.exists():
            raise FileExistsError(f"dispatch snapshot already exists: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(prefix=".snapshot-", dir=destination.parent))
        try:
            copied: dict[str, str] = {}
            for label, raw_source in sorted(sources.items()):
                source = raw_source.resolve()
                if not source.exists():
                    raise FileNotFoundError(f"snapshot source does not exist: {source}")
                target = temporary / self._component(label)
                if source.is_dir():
                    shutil.copytree(source, target)
                else:
                    shutil.copy2(source, target)
                copied[label] = str(source)
            record = {
                "schema_version": 1,
                "program": program,
                "ordinal": ordinal,
                "pid": os.getpid(),
                "sources": copied,
                "metadata": dict(metadata or {}),
            }
            (temporary / "snapshot.json").write_text(
                json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
            temporary.rename(destination)
        except BaseException:
            shutil.rmtree(temporary, ignore_errors=True)
            raise
        with self._state_lock:
            with (self.root / "snapshot.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, sort_keys=True) + "\n")
        return destination
