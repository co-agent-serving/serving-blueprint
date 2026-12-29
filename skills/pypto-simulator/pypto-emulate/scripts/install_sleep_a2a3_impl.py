#!/usr/bin/env python3
"""Install strict a2a3 CoreCallable replacement with device-side delay kernels."""

from __future__ import annotations

import ctypes
import fcntl
import hashlib
import importlib.util
import json
import math
import os
import re
import struct
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

_HEADER_SIZE = 17568
_CORE_CALLABLE_HEADER_SIZE = 192
_COMMON = Path(__file__).resolve().parents[2] / "pypto-common"
if str(_COMMON) not in sys.path:
    sys.path.insert(0, str(_COMMON))
_SYS_CNT_TICKS_PER_US = 50
_INSTALLED = False
_LOCK = threading.Lock()
_STUB_BINARY_CACHE: dict[str, bytes] = {}
_FEATURE_VARIANTS: dict[int, list[tuple[dict[str, Any], Any]]] = {}
_FEATURE_PROGRAM_KEYS: dict[str, list[str]] = {}
_FEATURE_PROGRAM_VALUES: dict[str, list[dict[str, Any]]] = {}
_FEATURE_PROGRAM_VARIANT_OBJECTS: dict[int, dict[str, Any]] = {}
_RANK_CALLABLE_VARIANTS: dict[int, dict[int, Any]] = {}
_RANK_PHASE_CALLABLE_VARIANTS: dict[int, dict[str, dict[int, Any]]] = {}
_ACTIVE_CAUSAL_PHASE = "prefill"
_PHASE_MIXED_SCHEDULER_CLOCK = "per_thread_phase_mixed_virtual_release"
_PHASE_MIXED_CLOCKS = {
    "prefill": "per_thread_virtual_release_work_frontier",
    "decode": "per_thread_virtual_release_frontier",
}
_RANK_DISPATCH_INSTALLED = False
_ASSEMBLY_CONTEXT = threading.local()
_MEMORY_LOCK = threading.RLock()
_MEMORY_PHASE: str | None = None
_MEMORY_PHASE_BYTES = 0
_EXACT_MEMORY_BASELINES: dict[tuple[int, int], int] = {}
_VMEM_MAGIC = 0x5059544F564D454D
_VMEM_VERSION = 1
_VMEM_IDLE = 0
_VMEM_PENDING = 1
_VMEM_CONSUMED = 2
_VMEM_FAILED = 3
_VMEM_RECORD = struct.Struct("<QQQQQQQqqq32s")
_CAUSAL_METADATA_MAGIC = 0x50595457
_CAUSAL_METADATA_INDEPENDENT_SCHEDULER_CLOCK_MAGIC = 0x50595458
_CAUSAL_METADATA_SCHEDULER_SERVICE_CLOCK_MAGIC = 0x50595459
_CAUSAL_METADATA_CAUSAL_SERVICE_CLOCK_MAGIC = 0x5059545A
_CAUSAL_METADATA_VIRTUAL_RELEASE_CLOCK_MAGIC = 0x5059545B
_CAUSAL_METADATA_VIRTUAL_RELEASE_SELECTIVE_CLOCK_MAGIC = 0x5059545C
_CAUSAL_METADATA_VIRTUAL_RELEASE_WORK_CLOCK_MAGIC = 0x5059545D
_CAUSAL_METADATA_EDGE_BOUNDARY_INSERTION_MAGIC = 0x5059545E
_CAUSAL_METADATA_FIRST_SLOT = 28
_CAUSAL_METADATA_SLOT_COUNT = 4


class NativeDelayHookError(RuntimeError):
    pass


class _RankedCallableHandle:
    def __init__(self, handles: dict[int, Any]) -> None:
        if not handles:
            raise NativeDelayHookError("ranked callable has no handles")
        self.handles = dict(handles)

    def for_worker(self, worker: int | None) -> Any:
        if worker is None:
            raise NativeDelayHookError("ranked callable requires an explicit worker")
        try:
            return self.handles[int(worker)]
        except KeyError as error:
            raise NativeDelayHookError(
                f"ranked callable has no handle for worker {worker}; ranks={sorted(self.handles)}"
            ) from error


class _PhaseRankedCallableHandle:
    def __init__(self, handles: dict[str, dict[int, Any]]) -> None:
        if set(handles) != {"prefill", "decode"}:
            raise NativeDelayHookError(
                f"phase-ranked callable must cover prefill and decode; got {sorted(handles)}"
            )
        self.handles = {
            phase: _RankedCallableHandle(ranked) for phase, ranked in handles.items()
        }

    def for_worker(self, worker: int | None) -> Any:
        phase = _ACTIVE_CAUSAL_PHASE
        if phase not in self.handles:
            raise NativeDelayHookError(
                f"active causal phase {phase!r} has no callable variant; "
                f"phases={sorted(self.handles)}"
            )
        return self.handles[phase].for_worker(worker)


class _MemoryProfile:
    def __init__(self, manifest: dict[str, Any]):
        if manifest.get("schema_version") != 1 or manifest.get("strict_ready") is not True:
            raise NativeDelayHookError("native delay requires a strict-ready schema-v1 memory profile")
        self._models = {str(model["operation"]): model for model in manifest.get("models", [])}
        self.runtime_identity = manifest.get("runtime_identity")
        self.allocation_domains = manifest.get("allocation_domains")
        self.support_domain = manifest.get("support_domain")
        footprint = manifest.get("footprint_model")
        if not isinstance(footprint, dict) or footprint.get("strict_ready") is not True:
            raise NativeDelayHookError("memory profile has no strict exact footprint model")
        self.native_total_bytes = int(footprint["native_total_bytes"])
        self.driver_visible_non_kv_bytes = int(footprint["driver_visible_non_kv_bytes"])
        self.weight_bytes = self._exact_bytes("weight_materialize")
        self.kv_bytes = self._exact_bytes("kv_materialize")

    def _exact_bytes(self, operation: str) -> int:
        model = self._models.get(operation)
        if model is None or model.get("strict_ready") is not True:
            raise NativeDelayHookError(f"memory profile has no strict model for {operation}")
        points = list(model.get("points", []))
        if len(points) != 1:
            raise NativeDelayHookError(f"{operation} requires one exact byte point")
        byte_count = int(points[0]["bytes"])
        if byte_count <= 0:
            raise NativeDelayHookError(f"{operation} has an invalid byte point")
        return byte_count

    def duration_us(self, operation: str, byte_count: int) -> float:
        expected = self._exact_bytes(operation)
        if byte_count != expected:
            raise NativeDelayHookError(
                f"memory operation {operation} has {byte_count} bytes; expected exact {expected}"
            )
        duration = float(self._models[operation]["points"][0]["duration_us"])
        if not math.isfinite(duration) or duration < 0:
            raise NativeDelayHookError(f"memory operation {operation} has invalid duration")
        return duration


class _VirtualMemoryController:
    def __init__(self, control_path: Path, audit_path: Path):
        self._control_path = control_path
        self._audit_path = audit_path
        self._request_id = 0
        self._lock = threading.Lock()

    @staticmethod
    def _decode(raw: bytes) -> dict[str, Any]:
        if len(raw) != _VMEM_RECORD.size:
            raise NativeDelayHookError("virtual-memory control record has the wrong size")
        values = _VMEM_RECORD.unpack(raw)
        operation = values[10].split(b"\0", 1)[0].decode("ascii")
        return {
            "magic": values[0],
            "version": values[1],
            "state": values[2],
            "request_id": values[3],
            "expected_bytes": values[4],
            "virtual_address": values[5],
            "reserved_bytes": values[6],
            "consumer_pid": values[7],
            "forbidden_pid": values[8],
            "error_code": values[9],
            "operation": operation,
        }

    @staticmethod
    def _encode(record: dict[str, Any]) -> bytes:
        operation = str(record["operation"]).encode("ascii")
        if len(operation) >= 32:
            raise NativeDelayHookError("virtual-memory operation name is too long")
        return _VMEM_RECORD.pack(
            _VMEM_MAGIC,
            _VMEM_VERSION,
            int(record["state"]),
            int(record["request_id"]),
            int(record["expected_bytes"]),
            int(record.get("virtual_address", 0)),
            int(record.get("reserved_bytes", 0)),
            int(record.get("consumer_pid", 0)),
            int(record["forbidden_pid"]),
            int(record.get("error_code", 0)),
            operation.ljust(32, b"\0"),
        )

    def _locked_record(self, stream: Any) -> dict[str, Any]:
        stream.seek(0)
        return self._decode(stream.read(_VMEM_RECORD.size))

    def allocate(self, operation: str, byte_count: int, callback: Any) -> Any:
        if byte_count <= 0:
            raise NativeDelayHookError("virtual allocation byte count must be positive")
        with self._lock:
            with self._control_path.open("r+b", buffering=0) as stream:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
                current = self._locked_record(stream)
                if current["magic"] != _VMEM_MAGIC or current["version"] != _VMEM_VERSION:
                    raise NativeDelayHookError("virtual-memory control ABI mismatch")
                if current["state"] == _VMEM_PENDING:
                    raise NativeDelayHookError("a virtual allocation token is already pending")
                self._request_id += 1
                pending = {
                    "state": _VMEM_PENDING,
                    "request_id": self._request_id,
                    "expected_bytes": byte_count,
                    "forbidden_pid": os.getpid(),
                    "operation": operation,
                }
                stream.seek(0)
                stream.write(self._encode(pending))
                stream.flush()
                os.fsync(stream.fileno())
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

            result: Any = None
            callback_error: BaseException | None = None
            try:
                result = callback()
            except BaseException as error:  # noqa: BLE001
                callback_error = error

            with self._control_path.open("r+b", buffering=0) as stream:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
                observed = self._locked_record(stream)
                final_state = observed["state"]
                idle = dict(observed)
                idle["state"] = _VMEM_IDLE
                stream.seek(0)
                stream.write(self._encode(idle))
                stream.flush()
                os.fsync(stream.fileno())
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

            if observed["request_id"] != self._request_id:
                raise NativeDelayHookError("virtual allocation consumed the wrong request ID")
            if observed["operation"] != operation or observed["expected_bytes"] != byte_count:
                raise NativeDelayHookError("virtual allocation consumed the wrong operation or extent")
            if final_state not in {_VMEM_CONSUMED, _VMEM_FAILED}:
                raise NativeDelayHookError(
                    f"virtual allocation token was not consumed for {operation}:{byte_count}"
                ) from callback_error
            if observed["consumer_pid"] <= 0 or observed["consumer_pid"] == os.getpid():
                raise NativeDelayHookError("virtual allocation was not consumed by a chip worker")
            if final_state == _VMEM_FAILED or observed["error_code"] != 0:
                raise NativeDelayHookError(
                    f"virtual allocation failed for {operation}:{byte_count}: "
                    f"error={observed['error_code']} consumer_pid={observed['consumer_pid']}"
                ) from callback_error
            if callback_error is not None:
                raise NativeDelayHookError(
                    f"virtual allocation callback failed after token consumption for {operation}:{byte_count}"
                ) from callback_error
            if int(observed["virtual_address"]) <= 0 or int(observed["reserved_bytes"]) < byte_count:
                raise NativeDelayHookError("virtual allocation returned an invalid reserved range")
            audit = {
                "schema_version": 1,
                "event": "sleep_virtual_allocation",
                "operation": operation,
                "logical_bytes": byte_count,
                "virtual_address": int(observed["virtual_address"]),
                "reserved_address_bytes": int(observed["reserved_bytes"]),
                "consumer_pid": int(observed["consumer_pid"]),
                "physical_backing_bytes": 0,
            }
            line = json.dumps(audit, sort_keys=True, separators=(",", ":")) + "\n"
            with self._audit_path.open("a", encoding="ascii") as stream:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
                stream.write(line)
                stream.flush()
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
            return result


def _load_memory_profile() -> _MemoryProfile:
    raw = os.environ.get("PYPTO_NATIVE_DELAY_MEMORY_PROFILE", "").strip()
    if not raw:
        raise NativeDelayHookError("PYPTO_NATIVE_DELAY_MEMORY_PROFILE is required")
    data = json.loads(Path(raw).read_text(encoding="utf-8"))
    return _MemoryProfile(data)


def _compensate_memory_duration(operation: str, target_us: float, started_at: float) -> None:
    elapsed_us = (time.perf_counter() - started_at) * 1_000_000
    remaining_us = target_us - elapsed_us
    if remaining_us < 0:
        raise NativeDelayHookError(
            f"virtual {operation} backend cost {elapsed_us:.3f} us exceeds modeled {target_us:.3f} us"
        )
    if remaining_us:
        time.sleep(remaining_us / 1_000_000)


def _dtype_itemsize(dtype: Any) -> int:
    itemsize = getattr(dtype, "itemsize", None)
    if itemsize is None:
        raise NativeDelayHookError(f"cannot determine dtype size for {dtype!r}")
    return int(itemsize)


def _shape_nbytes(shape: Any, dtype: Any) -> int:
    elements = math.prod(int(dim) for dim in shape)
    if elements <= 0:
        raise NativeDelayHookError(f"invalid tensor shape {shape!r}")
    return elements * _dtype_itemsize(dtype)


def _exact_memory_info(
    profile: _MemoryProfile,
    *,
    actual_free: int,
    actual_total: int,
    committed: int,
    baseline: int,
    excluded_physical_bytes: int = 0,
) -> tuple[int, int]:
    if actual_total != profile.native_total_bytes:
        raise NativeDelayHookError(
            f"physical NPU total {actual_total} does not match exact profile "
            f"{profile.native_total_bytes}"
        )
    if not 0 <= actual_free <= actual_total:
        raise NativeDelayHookError("physical NPU returned invalid free/total memory")
    if baseline < 0 or baseline > profile.driver_visible_non_kv_bytes:
        raise NativeDelayHookError(
            f"native-delay non-KV baseline {baseline} exceeds exact driver-visible "
            f"footprint {profile.driver_visible_non_kv_bytes}"
        )
    allocation_delta = committed - baseline
    if allocation_delta < 0:
        raise NativeDelayHookError(
            f"native-delay committed memory fell below baseline: {committed} < {baseline}"
        )
    modeled_used = profile.driver_visible_non_kv_bytes + allocation_delta
    physical_used = actual_total - actual_free
    if excluded_physical_bytes < 0 or excluded_physical_bytes > physical_used:
        raise NativeDelayHookError(
            f"invalid excluded simulator physical memory {excluded_physical_bytes}; "
            f"device reports {physical_used} used bytes"
        )
    admission_physical_used = physical_used - excluded_physical_bytes
    logical_used = max(modeled_used, admission_physical_used)
    if logical_used > profile.native_total_bytes:
        raise NativeDelayHookError(
            f"native-delay logical memory {logical_used} exceeds exact total "
            f"{profile.native_total_bytes}"
        )
    return profile.native_total_bytes - logical_used, profile.native_total_bytes


def _install_virtual_model_memory(profile: _MemoryProfile, model: dict[str, Any] | None) -> None:
    from model_adapter import load_bridge_module, load_runner_class
    from pypto.runtime.runtime_base import Worker

    from pypto.runtime import distributed_runner

    control_raw = os.environ.get("PYPTO_NATIVE_DELAY_VMEM_CONTROL", "").strip()
    audit_raw = os.environ.get("PYPTO_NATIVE_DELAY_MEMORY_AUDIT", "").strip()
    if not control_raw or not audit_raw:
        raise NativeDelayHookError("native virtual memory requires control and audit paths")
    controller = _VirtualMemoryController(Path(control_raw), Path(audit_raw))
    original_alloc_tensor = Worker.alloc_tensor
    original_memory_info = distributed_runner.DistributedWorker.device_memory_info

    adapter = load_bridge_module()
    bridge = getattr(adapter, "install_virtual_memory", None) if adapter else None
    if callable(bridge):
        bridge(
            profile=profile,
            model=model,
            controller=controller,
            worker_class=Worker,
            distributed_worker_class=distributed_runner.DistributedWorker,
            original_alloc_tensor=original_alloc_tensor,
            original_memory_info=original_memory_info,
            exact_memory_info=_exact_memory_info,
            shape_nbytes=_shape_nbytes,
            compensate_duration=_compensate_memory_duration,
            memory_audit_path=Path(audit_raw),
        )
        return

    model_runner = load_runner_class(model)
    original_materialize_static = model_runner._materialize_static_tensors
    original_alloc_kv_with_retry = model_runner._alloc_kv_cache_with_retry

    def device_memory_info(worker, worker_id=0):
        actual_free, actual_total = original_memory_info(worker, worker_id)
        committed = int(worker.committed_device_memory(worker_id))
        baseline_key = (id(worker), int(worker_id))
        with _MEMORY_LOCK:
            baseline = _EXACT_MEMORY_BASELINES.setdefault(baseline_key, committed)
        return _exact_memory_info(
            profile,
            actual_free=actual_free,
            actual_total=actual_total,
            committed=committed,
            baseline=baseline,
        )

    def alloc_tensor(self, shape, dtype, *, init=None, worker_id=0):
        global _MEMORY_PHASE_BYTES
        with _MEMORY_LOCK:
            phase = _MEMORY_PHASE
        if phase is None:
            return original_alloc_tensor(self, shape, dtype, init=init, worker_id=worker_id)
        byte_count = _shape_nbytes(shape, dtype)
        if init is not None and int(init.numel()) * int(init.element_size()) != byte_count:
            raise NativeDelayHookError(f"{phase} init bytes do not match logical tensor bytes")
        result = controller.allocate(
            phase,
            byte_count,
            lambda: original_alloc_tensor(self, shape, dtype, init=None, worker_id=worker_id),
        )
        with _MEMORY_LOCK:
            _MEMORY_PHASE_BYTES += byte_count
        return result

    def materialize_static(self):
        global _MEMORY_PHASE, _MEMORY_PHASE_BYTES
        started_at = time.perf_counter()
        with _MEMORY_LOCK:
            if _MEMORY_PHASE is not None:
                raise NativeDelayHookError(f"nested virtual memory phase: {_MEMORY_PHASE}")
            _MEMORY_PHASE = "weight_materialize"
            _MEMORY_PHASE_BYTES = 0
        try:
            result = original_materialize_static(self)
        finally:
            with _MEMORY_LOCK:
                byte_count = _MEMORY_PHASE_BYTES
                _MEMORY_PHASE = None
                _MEMORY_PHASE_BYTES = 0
        target_us = profile.duration_us("weight_materialize", byte_count)
        _compensate_memory_duration("weight_materialize", target_us, started_at)
        return result

    def alloc_kv_tensor(self, shape, dtype):
        global _MEMORY_PHASE, _MEMORY_PHASE_BYTES
        with _MEMORY_LOCK:
            outer_phase = _MEMORY_PHASE
            if outer_phase is None:
                _MEMORY_PHASE = "kv_scratch"
                _MEMORY_PHASE_BYTES = 0
        try:
            return self._shared_l3_worker().alloc_tensor(shape, dtype)
        finally:
            if outer_phase is None:
                with _MEMORY_LOCK:
                    _MEMORY_PHASE = None
                    _MEMORY_PHASE_BYTES = 0

    def alloc_kv_with_retry(self, model_id, config, runtime, num_pages):
        global _MEMORY_PHASE, _MEMORY_PHASE_BYTES
        started_at = time.perf_counter()
        with _MEMORY_LOCK:
            if _MEMORY_PHASE is not None:
                raise NativeDelayHookError(f"nested virtual memory phase: {_MEMORY_PHASE}")
            _MEMORY_PHASE = "kv_materialize"
            _MEMORY_PHASE_BYTES = 0
        try:
            pages = original_alloc_kv_with_retry(self, model_id, config, runtime, num_pages)
        finally:
            with _MEMORY_LOCK:
                byte_count = _MEMORY_PHASE_BYTES
                _MEMORY_PHASE = None
                _MEMORY_PHASE_BYTES = 0
        target_us = profile.duration_us("kv_materialize", byte_count)
        _compensate_memory_duration("kv_materialize", target_us, started_at)
        return pages

    Worker.alloc_tensor = alloc_tensor
    distributed_runner.DistributedWorker.device_memory_info = device_memory_info
    model_runner._materialize_static_tensors = materialize_static
    model_runner._alloc_kv_cache_tensor = alloc_kv_tensor
    model_runner._alloc_kv_cache_with_retry = alloc_kv_with_retry


def _load_plan() -> tuple[dict[str, Any], str]:
    raw = os.environ.get("PYPTO_NATIVE_DELAY_PLAN", "").strip()
    if not raw:
        raise NativeDelayHookError("PYPTO_NATIVE_DELAY_PLAN is required")
    path = Path(raw).resolve()
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("execution_mode") != "sleep" or data.get("backend") != "a2a3":
        raise NativeDelayHookError("native delay requires an a2a3 sleep plan")
    if not data.get("coverage", {}).get("runtime_stub_ready", False):
        raise NativeDelayHookError("native delay plan is not runtime-stub-ready")
    if not data.get("coverage", {}).get("strict_ready", False):
        allowed = os.environ.get("PYPTO_NATIVE_DELAY_ALLOW_NON_STRICT", "") == "1"
        allowed = allowed or os.environ.get("PYPTO_TIMEWARP_STRICT", "1") == "0"
        if not allowed:
            raise NativeDelayHookError("non-strict replacement plan requires an explicit diagnostic opt-in")
    return data, hashlib.sha256(path.read_bytes()).hexdigest()


def _normalize_variant_features(
    program: str, features: dict[str, Any]
) -> dict[str, Any]:
    from model_adapter import load_bridge_module

    adapter = load_bridge_module()
    normalizer = getattr(adapter, "normalize_sleep_features", None) if adapter else None
    return dict(features) if not callable(normalizer) else dict(normalizer(program, features))


def _dispatch_variant_features(
    variants: list[dict[str, Any]], requested: dict[str, int]
) -> tuple[dict[str, Any] | None, str]:
    """Resolve a registered callable inside the measured numeric domain.

    The callable clone is a compiled proxy; task durations are still selected by
    the latency model. Numeric dispatch dimensions may use the nearest measured
    clone only when every requested value is inside the measured range.
    """
    if not variants or not requested:
        return None, "missing"
    usable = [
        features
        for features in variants
        if all(name in features for name in requested)
    ]
    if not usable:
        return None, "missing"
    categorical = [
        name
        for name, value in requested.items()
        if isinstance(value, bool) or not isinstance(value, (int, float))
    ]
    usable = [
        item for item in usable
        if all(item[name] == requested[name] for name in categorical)
    ]
    if not usable:
        return None, "categorical"
    numeric_requested = {
        name: value for name, value in requested.items() if name not in categorical
    }
    exact = [
        item for item in usable
        if all(item[name] == value for name, value in requested.items())
    ]
    if len(exact) == 1:
        return exact[0], "exact"
    if len(exact) > 1:
        return None, "ambiguous"
    for name, value in numeric_requested.items():
        values = [item[name] for item in usable]
        if not all(isinstance(item, (int, float)) and not isinstance(item, bool) for item in values):
            return None, "categorical"
        if value < min(values) or value > max(values):
            return None, "extrapolation"
    if not numeric_requested:
        return None, "ambiguous"
    spans = {
        name: max(max(float(item[name]) for item in usable) - min(float(item[name]) for item in usable), 1.0)
        for name in numeric_requested
    }
    ranked = sorted(
        usable,
        key=lambda item: (
            sum(((float(item[name]) - float(value)) / spans[name]) ** 2 for name, value in numeric_requested.items()),
            _feature_key(item),
        ),
    )
    return ranked[0], "bounded_nearest"


def _feature_key(features: dict[str, Any]) -> str:
    return json.dumps(features, sort_keys=True, separators=(",", ":"))


def _append_json_record(path: Path, record: dict[str, Any]) -> None:
    line = json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"
    with _LOCK, path.open("a", encoding="ascii") as stream:
        stream.write(line)


def _install_feature_dispatch(
    models: dict[str, dict[int, dict[str, Any]]],
    audit_path: Path,
    plan_sha256: str,
) -> None:
    from model_adapter import load_bridge_module

    adapter = load_bridge_module()
    bridge = getattr(adapter, "install_sleep_dispatch", None) if adapter else None
    if not callable(bridge):
        raise NativeDelayHookError(
            "model adapter must define install_sleep_dispatch for feature dispatch"
        )
    bridge(
        models=models,
        audit_path=audit_path,
        plan_sha256=plan_sha256,
        assembly_context=_ASSEMBLY_CONTEXT,
        feature_program_keys=_FEATURE_PROGRAM_KEYS,
        feature_program_values=_FEATURE_PROGRAM_VALUES,
        feature_program_variant_objects=_FEATURE_PROGRAM_VARIANT_OBJECTS,
        normalize_features=_normalize_variant_features,
        feature_key=_feature_key,
        select_features=_dispatch_variant_features,
        append_record=_append_json_record,
        program_from_path=_program_from_path,
        error_type=NativeDelayHookError,
    )


def _phase_mixed_enabled() -> bool:
    return (
        os.environ.get("PYPTO_CAUSAL_SCHEDULER_CLOCK", "legacy_core_offset")
        == _PHASE_MIXED_SCHEDULER_CLOCK
    )


def _phase_metadata_magic(phase: str) -> int:
    if phase == "prefill":
        return _CAUSAL_METADATA_VIRTUAL_RELEASE_WORK_CLOCK_MAGIC
    if phase == "decode":
        return _CAUSAL_METADATA_VIRTUAL_RELEASE_CLOCK_MAGIC
    raise NativeDelayHookError(f"unsupported causal phase {phase!r}")


def _set_causal_phase(phase: str) -> None:
    """Select which phase's callable variants dispatch submits to.

    Called by the timewarp adapter at model-dispatch configure time (driver
    process); the ranked phase handle reads this at submit time.
    """
    global _ACTIVE_CAUSAL_PHASE
    if phase not in ("prefill", "decode"):
        raise NativeDelayHookError(f"unsupported causal phase {phase!r}")
    _ACTIVE_CAUSAL_PHASE = phase


def _phase_variant_ranked_callables(
    ranked: dict[int, Any],
    *,
    program: str,
) -> dict[str, dict[int, Any]]:
    """Build phase variants for each ranked callable by re-stamping metadata.

    Only the stub signature metadata slots differ between phases (work-frontier
    magic for prefill, virtual-release magic for decode); the stub binary is
    identical, so each phase variant reuses the compiled binary and just gets
    its own CoreCallable copy with re-stamped metadata. Children without
    causal metadata (unmodeled/preserved) are copied as-is.
    """
    from pypto.runtime.task_interface import CoreCallable

    phase_ranked: dict[str, dict[int, Any]] = {}
    for phase in ("prefill", "decode"):
        magic = _phase_metadata_magic(phase)
        phase_handles: dict[int, Any] = {}
        for rank, chip_callable in ranked.items():
            phase_handles[rank] = _restamp_chip_callable(
                chip_callable, program=program, chip_rank=rank, metadata_magic=magic
            )
        phase_ranked[phase] = phase_handles
    return phase_ranked


def _restamp_chip_callable(
    chip_callable: Any,
    *,
    program: str,
    chip_rank: int,
    metadata_magic: int,
) -> Any:
    from pypto.runtime.task_interface import ChipCallable, CoreCallable

    child_count = int(chip_callable.child_count)
    children = []
    for index in range(child_count):
        child = chip_callable.child(index)
        func_id = int(chip_callable.child_func_id(index))
        signature = [child.sig(i) for i in range(int(child.sig_count))]
        replacement = CoreCallable.build(
            signature=signature, binary=_core_binary(child)
        )
        entry_metadata = ctypes.string_at(
            int(child.buffer_ptr()) + _CAUSAL_METADATA_FIRST_SLOT * 4, 16
        )
        magic, ticks, identity, checksum = struct.unpack("<IIII", entry_metadata)
        if magic in (
            _CAUSAL_METADATA_MAGIC,
            _CAUSAL_METADATA_INDEPENDENT_SCHEDULER_CLOCK_MAGIC,
            _CAUSAL_METADATA_SCHEDULER_SERVICE_CLOCK_MAGIC,
            _CAUSAL_METADATA_CAUSAL_SERVICE_CLOCK_MAGIC,
            _CAUSAL_METADATA_VIRTUAL_RELEASE_CLOCK_MAGIC,
            _CAUSAL_METADATA_VIRTUAL_RELEASE_SELECTIVE_CLOCK_MAGIC,
            _CAUSAL_METADATA_VIRTUAL_RELEASE_WORK_CLOCK_MAGIC,
            _CAUSAL_METADATA_EDGE_BOUNDARY_INSERTION_MAGIC,
        ):
            new_checksum = metadata_magic ^ ticks ^ identity ^ (func_id & 0xFFFFFFFF)
            metadata = struct.pack("<IIII", metadata_magic, ticks, identity, new_checksum)
            ctypes.memmove(
                int(replacement.buffer_ptr()) + _CAUSAL_METADATA_FIRST_SLOT * 4,
                metadata,
                len(metadata),
            )
        else:
            ctypes.memmove(
                int(replacement.buffer_ptr()) + _CAUSAL_METADATA_FIRST_SLOT * 4,
                entry_metadata,
                len(entry_metadata),
            )
        children.append((func_id, replacement))
    return ChipCallable.build(
        signature=[chip_callable.sig(i) for i in range(int(chip_callable.sig_count))],
        func_name=chip_callable.func_name,
        binary=_parent_binary(chip_callable),
        children=children,
        config_name=chip_callable.config_name,
    )


def _install_rank_callable_dispatch() -> None:
    global _RANK_DISPATCH_INSTALLED
    if _RANK_DISPATCH_INSTALLED:
        return
    from pypto.runtime import distributed_runner

    original_register = distributed_runner._register_callables
    original_submit = distributed_runner._submit_chip

    def register_callables(w, sub_worker_fns, chip_callables):
        if not any(id(callable_obj) in _RANK_CALLABLE_VARIANTS for callable_obj in chip_callables.values()):
            return original_register(w, sub_worker_fns, chip_callables)
        sub_ids = {name: w.register(fn) for name, fn in sub_worker_fns.items()}
        chip_cids = distributed_runner._ChipCallables()
        for name, callable_obj in chip_callables.items():
            variants = _RANK_CALLABLE_VARIANTS.get(id(callable_obj))
            if variants is None:
                chip_cids[name] = w.register(callable_obj)
                continue
            phase_variants = _RANK_PHASE_CALLABLE_VARIANTS.get(id(callable_obj))
            if phase_variants is not None:
                chip_cids[name] = _PhaseRankedCallableHandle(
                    {
                        phase: {
                            rank: w.register(variant)
                            for rank, variant in sorted(phase_ranked.items())
                        }
                        for phase, phase_ranked in sorted(phase_variants.items())
                    }
                )
                continue
            chip_cids[name] = _RankedCallableHandle(
                {
                    rank: w.register(variant)
                    for rank, variant in sorted(variants.items())
                }
            )
        if isinstance(chip_callables, distributed_runner._ChipCallables):
            chip_cids.host_tensor_indices = chip_callables.host_tensor_indices.copy()
        return sub_ids, chip_cids

    def submit_chip(orch, callable_id, task_args, config, worker):
        if isinstance(callable_id, _PhaseRankedCallableHandle):
            if worker is None:
                raise NativeDelayHookError("phase-ranked callable dispatch is not rank-bound")
            callable_id = callable_id.for_worker(int(worker))
        if isinstance(callable_id, _RankedCallableHandle):
            if worker is None:
                raise NativeDelayHookError("ranked callable dispatch is not rank-bound")
            callable_id = callable_id.for_worker(int(worker))
        return original_submit(orch, callable_id, task_args, config, worker)

    distributed_runner._register_callables = register_callables
    distributed_runner._submit_chip = submit_chip
    _RANK_DISPATCH_INSTALLED = True


def _program_models(plan: dict[str, Any]) -> dict[str, dict[int, dict[str, Any]]]:
    programs: dict[str, dict[int, dict[str, Any]]] = {}
    for entry in plan.get("kernel_models", []):
        program = str(entry.get("program", "default"))
        func_id = int(entry["func_id"])
        duration = float(entry["duration_us"])
        if not math.isfinite(duration) or duration < 0:
            raise NativeDelayHookError(f"invalid duration for {program}:{func_id}")
        rank_variants = list(entry.get("rank_variants", []))
        if rank_variants:
            ranks = [int(variant.get("chip_rank", -1)) for variant in rank_variants]
            if sorted(ranks) != list(range(len(ranks))) or len(ranks) != len(set(ranks)):
                raise NativeDelayHookError(
                    f"invalid rank coverage for {program}:{func_id}: {sorted(ranks)}"
                )
            for variant in rank_variants:
                if str(variant.get("program")) != program or int(variant.get("func_id", -1)) != func_id:
                    raise NativeDelayHookError(
                        f"rank variant identity mismatch for {program}:{func_id}"
                    )
                rank_duration = float(variant.get("duration_us", -1))
                if not math.isfinite(rank_duration) or rank_duration < 0:
                    raise NativeDelayHookError(
                        f"invalid rank duration for {program}:{func_id}: {variant!r}"
                    )
        existing = programs.setdefault(program, {}).get(func_id)
        if existing is not None:
            same_duration = math.isclose(
                float(existing["duration_us"]), duration, rel_tol=0.01, abs_tol=0.5
            )
            same_controls = existing.get("control_outputs", []) == entry.get(
                "control_outputs", []
            )
            same_ranks = existing.get("rank_variants", []) == entry.get("rank_variants", [])
            if not same_duration or not same_controls or not same_ranks:
                raise NativeDelayHookError(
                    f"func_id collision for {program}:{func_id}; one child needs one model"
                )
            continue
        programs[program][func_id] = entry
    if not programs:
        raise NativeDelayHookError("native delay plan contains no kernel models")
    return programs


def _program_control_models(
    plan: dict[str, Any],
) -> dict[str, dict[int, dict[str, dict[int, float]]]]:
    strategy = str(plan.get("timewarp", {}).get("execution_strategy", ""))
    entries = list(plan.get("timewarp", {}).get("causal_control_models", []))
    if strategy != "native_control_flow_tp_task_causal_replay":
        if entries:
            raise NativeDelayHookError("non-TP replay plan contains causal control models")
        return {}
    if not entries:
        raise NativeDelayHookError("TP task replay plan contains no causal control models")
    programs: dict[str, dict[int, dict[str, dict[int, float]]]] = {}
    for entry in entries:
        program = str(entry.get("program", ""))
        func_id = int(entry.get("func_id", -1))
        if (
            not program
            or func_id < 0
            or entry.get("binary_execution") != "preserved_native_control_callable"
        ):
            raise NativeDelayHookError(f"invalid causal control model: {entry}")
        variants: dict[str, dict[int, float]] = {}
        for variant in entry.get("feature_variants", []):
            features = _normalize_variant_features(
                program, dict(variant.get("features", {}))
            )
            key = _feature_key(features)
            ranks: dict[int, float] = {}
            for rank_variant in variant.get("rank_variants", []):
                rank = int(rank_variant.get("chip_rank", -1))
                duration = float(rank_variant.get("duration_us", -1))
                if rank not in (0, 1) or rank in ranks or not math.isfinite(duration) or duration < 0:
                    raise NativeDelayHookError(
                        f"invalid causal control rank model for {program}:{func_id}: {rank_variant}"
                    )
                ranks[rank] = duration
            if set(ranks) != {0, 1} or key in variants:
                raise NativeDelayHookError(
                    f"invalid causal control feature coverage for {program}:{func_id}: {features}"
                )
            variants[key] = ranks
        if not variants or func_id in programs.setdefault(program, {}):
            raise NativeDelayHookError(
                f"invalid or duplicate causal control callable {program}:{func_id}"
            )
        programs[program][func_id] = variants
    return programs


def _program_from_path(path: Path, programs: dict[str, Any]) -> str:
    from model_adapter import load_bridge_module

    adapter = load_bridge_module()
    compiled_name = getattr(adapter, "compiled_program_name", None)
    if callable(compiled_name):
        matches = [
            program
            for program in programs
            if str(compiled_name(program)) in path.parts
        ]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise NativeDelayHookError(
                f"ambiguous compiled artifact {path} matches programs {matches}"
            )
        if (path / "kernel_config.py").is_file():
            return ""
    next_levels = path / "next_levels"
    if next_levels.is_dir():
        names = [
            child.name
            for child in next_levels.iterdir()
            if child.is_dir()
            and (child / "kernel_config.py").is_file()
            and child.name in programs
        ]
        if len(names) == 1:
            return names[0]
    for parent in (path, *path.parents):
        sidecar = parent / "dispatch_program.json"
        if not sidecar.is_file():
            continue
        try:
            data = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for key in ("program", "program_name", "name", "dispatch_program"):
            value = str(data.get(key, ""))
            if value in programs:
                return value
    basename = path.name.lower()
    aliases: dict[str, set[str]] = {}
    for program in programs:
        normalized = program.lower()
        names = {normalized}
        if normalized.endswith("_fwd"):
            names.add(normalized[:-4])
        aliases[program] = names
    matches = sorted(
        program
        for program, names in aliases.items()
        if any(
            re.search(rf"(?:^|_){re.escape(alias)}(?:_|$)", basename)
            for alias in names
        )
    )
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise NativeDelayHookError(
            f"ambiguous artifact {path} matches programs {matches}"
        )
    for part in reversed(path.parts):
        if part in programs:
            return part
    if len(programs) == 1:
        return next(iter(programs))
    if "default" in programs:
        return "default"
    raise NativeDelayHookError(f"cannot map artifact {path} to {sorted(programs)}")


def _load_kernel_config(work_dir: Path) -> list[dict[str, Any]]:
    path = work_dir / "kernel_config.py"
    spec = importlib.util.spec_from_file_location(
        f"_native_delay_kernel_config_{hashlib.sha256(str(path).encode()).hexdigest()[:12]}",
        path,
    )
    if spec is None or spec.loader is None:
        raise NativeDelayHookError(f"cannot load kernel config: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return list(module.KERNELS)


def _control_source(outputs: list[dict[str, Any]]) -> str:
    from model_adapter import load_bridge_module

    adapter = load_bridge_module()
    if adapter is not None:
        builder = getattr(adapter, "sleep_control_source", None)
        if callable(builder):
            source = builder(outputs)
            if source is not None:
                if not isinstance(source, str):
                    raise NativeDelayHookError("model adapter sleep_control_source must return str or None")
                return source
    lines: list[str] = []
    for output in outputs:
        if output.get("strategy") != "constant_token" or "arg_index" not in output:
            continue
        index = int(output["arg_index"])
        token = int(output["token_id"])
        padding = int(output.get("padding_value", 0))
        lines.extend(
            [
                f"    if (args != nullptr && args[{index}] != 0) {{",
                f"        __gm__ Tensor *tensor = reinterpret_cast<__gm__ Tensor *>(args[{index}]);",
                "        __gm__ int32_t *base = reinterpret_cast<__gm__ int32_t *>(tensor->buffer.addr);",
                "        if (base != nullptr && tensor->ndims >= 1 && tensor->shapes[0] > 0) {",
                "            const uint32_t rows = tensor->shapes[0];",
                "            const uint32_t cols = tensor->ndims > 1 ? tensor->shapes[1] : 1;",
                "            const uint32_t stride0 = tensor->strides[0];",
                "            const uint32_t stride1 = tensor->ndims > 1 ? tensor->strides[1] : 1;",
                "            for (uint32_t row = 0; row < rows; ++row) {",
                "                for (uint32_t col = 0; col < cols; ++col) {",
                f"                    base[tensor->start_offset + row * stride0 + col * stride1] = {padding};",
                "                }",
                f"                base[tensor->start_offset + row * stride0] = {token};",
                "            }",
                "            dcci(base, SINGLE_CACHE_LINE, CACHELINE_OUT);",
                "        }",
                "    }",
            ]
        )
    return "\n".join(lines)


def _scalar_delay_source(default_ticks: int, pre_wait: str = "") -> str:
    return f"""
    const uint64_t started_at = get_sys_cnt();
{pre_wait}
    while (get_sys_cnt() - started_at < {default_ticks}ULL) {{
        __asm__ volatile("" ::: "memory");
    }}
"""


def _causal_program_identity(program: str, chip_rank: int | None) -> int:
    program_hash = int(hashlib.sha256(program.encode("ascii")).hexdigest()[:6], 16)
    if chip_rank is None:
        rank = 0xFF
    else:
        rank = int(chip_rank)
        if rank < 0 or rank > 0xFE:
            raise NativeDelayHookError(f"invalid causal metadata rank {rank} for {program}")
    return (rank << 24) | program_hash


def _stamp_causal_duration(
    callable_obj: Any,
    *,
    program: str,
    chip_rank: int | None,
    func_id: int,
    duration_us: float,
    metadata_magic: int | None = None,
) -> None:
    """Store exact modeled ticks in unused CoreCallable signature slots.

    The runtime reads these slots only when the magic and checksum match. The
    live signature count is unchanged, so this metadata does not alter the
    callable wire ABI or argument materialization.
    """
    sig_count = int(callable_obj.sig_count)
    if sig_count > _CAUSAL_METADATA_FIRST_SLOT:
        raise NativeDelayHookError(
            f"callable {func_id} uses {sig_count} signature slots; causal metadata needs "
            f"slots {_CAUSAL_METADATA_FIRST_SLOT}..31"
        )
    ticks = max(0, round(float(duration_us) * _SYS_CNT_TICKS_PER_US))
    if ticks > 0xFFFFFFFF:
        raise NativeDelayHookError(
            f"callable {program}:{func_id} duration exceeds 32-bit causal tick range"
        )
    identity = _causal_program_identity(program, chip_rank)
    scheduler_clock = os.environ.get("PYPTO_CAUSAL_SCHEDULER_CLOCK", "legacy_core_offset")
    if metadata_magic is None:
        if scheduler_clock == "legacy_core_offset":
            metadata_magic = _CAUSAL_METADATA_MAGIC
        elif scheduler_clock == "independent_physical_origin":
            metadata_magic = _CAUSAL_METADATA_INDEPENDENT_SCHEDULER_CLOCK_MAGIC
        elif scheduler_clock == "per_thread_service_frontier":
            metadata_magic = _CAUSAL_METADATA_SCHEDULER_SERVICE_CLOCK_MAGIC
        elif scheduler_clock == "per_thread_causal_service_frontier":
            metadata_magic = _CAUSAL_METADATA_CAUSAL_SERVICE_CLOCK_MAGIC
        elif scheduler_clock == "per_thread_virtual_release_frontier":
            metadata_magic = _CAUSAL_METADATA_VIRTUAL_RELEASE_CLOCK_MAGIC
        elif scheduler_clock == "per_thread_virtual_release_selective_frontier":
            metadata_magic = _CAUSAL_METADATA_VIRTUAL_RELEASE_SELECTIVE_CLOCK_MAGIC
        elif scheduler_clock == "per_thread_virtual_release_work_frontier":
            metadata_magic = _CAUSAL_METADATA_VIRTUAL_RELEASE_WORK_CLOCK_MAGIC
        elif scheduler_clock == "per_edge_boundary_insertion":
            metadata_magic = _CAUSAL_METADATA_EDGE_BOUNDARY_INSERTION_MAGIC
        elif scheduler_clock == _PHASE_MIXED_SCHEDULER_CLOCK:
            # The install-time stamp is only the base variant; the effective
            # per-phase metadata is written by _restamp_chip_callable when the
            # phase-ranked callables are registered. Prefill magic is the base
            # stamp so an unselected phase still records a valid magic+checksum.
            metadata_magic = _CAUSAL_METADATA_VIRTUAL_RELEASE_WORK_CLOCK_MAGIC
        else:
            raise NativeDelayHookError(
                f"unsupported causal scheduler clock {scheduler_clock!r}"
            )
    checksum = metadata_magic ^ ticks ^ identity ^ (int(func_id) & 0xFFFFFFFF)
    metadata = struct.pack("<IIII", metadata_magic, ticks, identity, checksum)
    ctypes.memmove(
        int(callable_obj.buffer_ptr()) + _CAUSAL_METADATA_FIRST_SLOT * 4,
        metadata,
        len(metadata),
    )


def _stub_source(
    entry: dict[str, Any], *, zero_duration: bool, core_type: str = "aiv"
) -> str:
    if entry.get("fail_closed"):
        return '''#include <cstdint>
#include <cstdlib>
#include <pto/pto-inst.hpp>
#include "intrinsic.h"
#include "tensor.h"

#ifndef __gm__
#define __gm__
#endif
#ifndef __aicore__
#define __aicore__ [aicore]
#endif

extern "C" __aicore__ void kernel_entry(__gm__ int64_t *) {
    for (;;) {
        __asm__ volatile("nop" ::: "memory");
    }
}
'''
    if entry.get("block_duration_us_by_subslot") or entry.get("block_duration_mapping"):
        raise NativeDelayHookError(
            "block-indexed durations are forbidden; duration inputs are kernel name and ordered input shapes only"
        )
    controls = _control_source(list(entry.get("control_outputs", [])))
    duration_us = 0.0 if zero_duration else float(entry["duration_us"])
    ticks = max(0, round(duration_us * _SYS_CNT_TICKS_PER_US))
    if zero_duration and not controls:
        ticks = 0
    barrier = "    pipe_barrier(PIPE_ALL);" if controls else ""
    pre_wait = "\n".join(value for value in (controls.rstrip(), barrier) if value)
    delay = _scalar_delay_source(ticks, pre_wait) if ticks else ""
    body = (
        delay
        if ticks
        else pre_wait
        if pre_wait
        else '    __asm__ volatile("nop" ::: "memory");'
    )
    return f'''#include <cstdint>
#include <pto/pto-inst.hpp>
#include "intrinsic.h"
#include "tensor.h"

#ifndef __gm__
#define __gm__
#endif
#ifndef __aicore__
#define __aicore__ [aicore]
#endif

extern "C" __aicore__ void kernel_entry(__gm__ int64_t *args) {{
{body}
}}
'''


def _compile_stub(
    entry: dict[str, Any],
    core_type: str,
    compiler: Any,
    pto_isa_root: str,
    runtime_name: str,
    *,
    zero_duration: bool,
    source: str | None = None,
) -> bytes:
    from pypto.runtime.elf_parser import extract_text_section

    if source is None:
        source = _stub_source(entry, zero_duration=zero_duration, core_type=core_type)
    identity = hashlib.sha256(
        (source + "\0" + core_type + "\0" + runtime_name).encode("utf-8")
    ).hexdigest()
    root = Path(
        os.environ.get(
            "PYPTO_NATIVE_DELAY_STUB_CACHE",
            str(Path(tempfile.gettempdir()) / "pypto-sleep-a2a3-stubs"),
        )
    ).resolve()
    root.mkdir(parents=True, exist_ok=True)
    source_path = root / f"{identity}.cpp"
    binary_path = root / f"{identity}.bin"
    with _LOCK:
        cached_memory = _STUB_BINARY_CACHE.get(identity)
        if cached_memory is not None:
            return cached_memory
        if binary_path.is_file():
            cached = binary_path.read_bytes()
            if cached:
                _STUB_BINARY_CACHE[identity] = cached
                return cached
            binary_path.unlink()
        source_path.write_text(source, encoding="ascii")
        raw = compiler.compile_incore(
            str(source_path),
            core_type=core_type,
            pto_isa_root=pto_isa_root,
            runtime_name=runtime_name,
            build_dir=str(root),
        )
        binary = extract_text_section(raw)
        if not binary:
            raise NativeDelayHookError(
                f"compiler produced an empty replacement binary: identity={identity}"
            )
        temporary = binary_path.with_name(
            f"{binary_path.name}.{threading.get_ident()}.tmp"
        )
        temporary.write_bytes(binary)
        os.replace(temporary, binary_path)
        _STUB_BINARY_CACHE[identity] = binary
        return binary


def _install_graph_budget(path: Path, audit_path: Path, sleep_plan_sha256: str) -> None:
    from model_adapter import load_bridge_module

    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise NativeDelayHookError(f"cannot load graph model plan: {error}") from error
    adapter = load_bridge_module()
    bridge = getattr(adapter, "install_sleep_graph_budget", None) if adapter else None
    if not callable(bridge):
        raise NativeDelayHookError(
            "measured graph budget requires an explicit model adapter bridge"
        )
    bridge(
        plan=plan,
        graph_plan_path=path,
        graph_plan_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        sleep_plan_sha256=sleep_plan_sha256,
        audit_path=audit_path,
        append_record=_append_json_record,
    )


def _install_graph_timing(path: Path) -> None:
    from model_adapter import load_bridge_module

    adapter = load_bridge_module()
    bridge = getattr(adapter, "install_sleep_graph_timing", None) if adapter else None
    if not callable(bridge):
        raise NativeDelayHookError(
            "model adapter must define install_sleep_graph_timing when graph timing is enabled"
        )
    bridge(
        path=path,
        feature_program_values=_FEATURE_PROGRAM_VALUES,
        select_features=_dispatch_variant_features,
    )


def _core_binary(callable_obj: Any) -> bytes:
    size = int(callable_obj.binary_size)
    binary = ctypes.string_at(
        int(callable_obj.buffer_ptr()) + _CORE_CALLABLE_HEADER_SIZE, size
    )
    if len(binary) != size or not binary:
        raise NativeDelayHookError("preserved control callable has an invalid binary")
    return binary


def _parent_binary(callable_obj: Any) -> bytes:
    size = int(callable_obj.binary_size)
    return ctypes.string_at(int(callable_obj.buffer_ptr()) + _HEADER_SIZE, size)


def _fnv1a64(data: bytes) -> int:
    value = 0xCBF29CE484222325
    for byte in data:
        value ^= byte
        value = (value * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return value


def _callable_fingerprint(callable_obj: Any) -> dict[str, Any]:
    buffer_size = int(callable_obj.buffer_size())
    raw = ctypes.string_at(int(callable_obj.buffer_ptr()), buffer_size)
    children: list[dict[str, Any]] = []
    for index in range(int(callable_obj.child_count)):
        func_id = int(callable_obj.child_func_id(index))
        binary_size = int(callable_obj.child(index).binary_size)
        binary_offset = _HEADER_SIZE + int(callable_obj.child_offset(index)) + 192
        binary = raw[binary_offset : binary_offset + binary_size]
        if len(binary) != binary_size:
            raise NativeDelayHookError(
                f"callable child {func_id} binary exceeds buffer: "
                f"offset={binary_offset} size={binary_size} buffer={buffer_size}"
            )
        children.append(
            {
                "func_id": func_id,
                "child_offset": int(callable_obj.child_offset(index)),
                "binary_offset": binary_offset,
                "binary_size": binary_size,
                "binary_sha256": hashlib.sha256(binary).hexdigest(),
                "binary_fnv1a64": f"0x{_fnv1a64(binary):016x}",
                "resolved_addr_before_device_patch": 0,
            }
        )
    return {
        "buffer_size": buffer_size,
        "buffer_fnv1a64": f"0x{_fnv1a64(raw):016x}",
        "children": children,
    }


def _record_replacement(
    path: Path,
    program: str,
    plan_sha256: str,
    replacements: list[dict[str, Any]],
    omitted_func_ids: list[int],
    preserved_func_ids: list[int] | None,
    zero: bool,
    callable_fingerprint: dict[str, Any] | None = None,
    *,
    assembly_cache_hit: bool = False,
) -> None:
    record = {
        "schema_version": 1,
        "event": "sleep_callable_replaced",
        "program": program,
        "plan_sha256": plan_sha256,
        "zero_duration": zero,
        "assembly_cache_hit": assembly_cache_hit,
        "replacements": replacements,
        "unregistered_unmodeled_func_ids": sorted(
            set(omitted_func_ids) - set(preserved_func_ids or [])
        ),
        "preserved_real_func_ids": sorted(preserved_func_ids or []),
    }
    if callable_fingerprint is not None:
        record["callable_fingerprint"] = callable_fingerprint
    line = json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"
    with _LOCK, path.open("a", encoding="ascii") as stream:
        stream.write(line)


def install() -> None:
    global _INSTALLED
    if _INSTALLED:
        return
    if os.environ.get("PYPTO_NATIVE_DELAY_ENABLE", "") != "1":
        raise NativeDelayHookError("PYPTO_NATIVE_DELAY_ENABLE=1 is required")
    plan, plan_sha256 = _load_plan()
    memory_profile = _load_memory_profile()
    models = _program_models(plan)
    control_models = _program_control_models(plan)
    feature_dispatch_union = (
        plan.get("coverage", {}).get("feature_dispatch")
        == "registered_program_variant_clone_v1"
    )
    preserved_by_program: dict[str, set[int]] = {}
    for value in plan.get("coverage", {}).get("preserved_compiled_callable_ids", []):
        program, separator, func_id = str(value).partition(":")
        if separator:
            preserved_by_program.setdefault(program, set()).add(int(func_id))
    audit_raw = os.environ.get("PYPTO_NATIVE_DELAY_AUDIT", "").strip()
    if not audit_raw:
        raise NativeDelayHookError("PYPTO_NATIVE_DELAY_AUDIT is required")
    audit_path = Path(audit_raw).resolve()
    zero_duration = os.environ.get("PYPTO_NATIVE_DELAY_ZERO", "0") == "1"
    simpler_log_level = os.environ.get("PYPTO_SLEEP_SIMPLER_LOG_LEVEL", "").strip()
    if simpler_log_level:
        from simpler_setup.log_config import configure_logging

        configure_logging(simpler_log_level.lower())

    from pypto.runtime.kernel_compiler import KernelCompiler
    from pypto.runtime.pto_isa import ensure_pto_isa_root
    from pypto.runtime.task_interface import ChipCallable, CoreCallable

    from pypto.runtime import device_runner

    runtime_lib_dir = os.environ.get("PYPTO_NATIVE_DELAY_RUNTIME_LIB_DIR", "").strip()
    if runtime_lib_dir:
        from simpler_setup import runtime_builder

        custom_lib = Path(runtime_lib_dir).resolve()
        expected = custom_lib / "a2a3" / "onboard" / "tensormap_and_ringbuffer" / "libhost_runtime.so"
        if not expected.is_file():
            raise NativeDelayHookError(f"custom a2a3 runtime is incomplete: {expected}")
        runtime_builder.RuntimeBuilder._LIB_DIR = custom_lib

    original_assemble = device_runner._compile_and_assemble
    assembly_bundles: dict[tuple[str, str], dict[str, Any]] = {}
    assembly_bundles_lock = threading.Lock()

    def select_bundle(bundle: dict[str, Any], *, cache_hit: bool):
        selected_key = getattr(_ASSEMBLY_CONTEXT, "key", None)
        selected_callable = bundle["replacement_callable"]
        if selected_key is not None:
            try:
                selected_callable = bundle["variants_by_key"][selected_key]
            except KeyError as error:
                raise NativeDelayHookError(
                    f"no compiled feature variant for {bundle['program']}: {selected_key}"
                ) from error
        _record_replacement(
            audit_path,
            bundle["program"],
            plan_sha256,
            bundle["replacement_audit"],
            bundle["omitted_func_ids"],
            bundle["preserved_func_ids"],
            zero_duration,
            bundle["callable_fingerprint"],
            assembly_cache_hit=cache_hit,
        )
        return selected_callable, bundle["runtime_name"], bundle["runtime_config"]

    def assemble(work_dir, platform, *, save_prebuilt=False):
        work_dir = Path(work_dir).resolve()
        bundle_key = (str(work_dir), platform)
        if not save_prebuilt:
            with assembly_bundles_lock:
                cached_bundle = assembly_bundles.get(bundle_key)
            if cached_bundle is not None:
                return select_bundle(cached_bundle, cache_hit=True)
        callable_obj, runtime_name, runtime_config = original_assemble(
            work_dir, platform, save_prebuilt=save_prebuilt
        )
        if platform != "a2a3":
            return callable_obj, runtime_name, runtime_config
        program = _program_from_path(Path(work_dir).resolve(), models)
        if not program:
            return callable_obj, runtime_name, runtime_config
        per_func = models.get(program, {})
        per_control = control_models.get(program, {})
        kernels = _load_kernel_config(Path(work_dir))
        core_types: dict[int, str] = {}
        for kernel in kernels:
            func_id = int(kernel["func_id"])
            core_type = str(kernel["core_type"])
            previous = core_types.setdefault(func_id, core_type)
            if previous != core_type:
                raise NativeDelayHookError(
                    f"{program}:{func_id} maps to multiple core types: {previous}, {core_type}"
                )
        child_ids = [int(callable_obj.child_func_id(i)) for i in range(int(callable_obj.child_count))]
        child_index_by_id = {func_id: index for index, func_id in enumerate(child_ids)}
        if len(child_index_by_id) != len(child_ids):
            raise NativeDelayHookError(f"duplicate callable child ID for {program}")
        unexpected = sorted(set(per_func) - set(child_ids))
        valid_feature_union = feature_dispatch_union and all(
            per_func[func_id].get("feature_variants")
            or per_func[func_id].get("fail_closed") is True
            for func_id in unexpected
        )
        if unexpected and not valid_feature_union:
            raise NativeDelayHookError(
                f"strict callable mismatch for {program}: plan_only={unexpected}"
            )
        unexpected_controls = sorted(set(per_control) - set(child_ids))
        if unexpected_controls:
            raise NativeDelayHookError(
                f"causal control callable mismatch for {program}: plan_only={unexpected_controls}"
            )
        if set(per_control) - set(preserved_by_program.get(program, set())):
            raise NativeDelayHookError(
                f"causal control model would replace a non-preserved callable for {program}"
            )
        omitted_func_ids = sorted(set(child_ids) - set(per_func))
        modeled_indices = [
            index for index, func_id in enumerate(child_ids) if func_id in per_func
        ]
        compiler = KernelCompiler(platform="a2a3")
        pto_isa_root = ensure_pto_isa_root()
        compiled_children: dict[tuple[int, int | None, float, str], tuple[int, Any, dict[str, Any]]] = {}
        compiled_children_lock = threading.Lock()

        def compile_child(
            index: int,
            entry_override: dict[str, Any] | None = None,
            chip_rank: int | None = None,
        ) -> tuple[int, Any, dict[str, Any]]:
            func_id = child_ids[index]
            child = callable_obj.child(index)
            signature = [child.sig(i) for i in range(int(child.sig_count))]
            core_type = core_types.get(func_id)
            if core_type not in {"aic", "aiv"}:
                raise NativeDelayHookError(f"missing core type for {program}:{func_id}")
            entry = per_func[func_id] if entry_override is None else entry_override
            duration_us = float(entry["duration_us"])
            source = _stub_source(
                entry,
                zero_duration=zero_duration,
                core_type=core_type,
            )
            source_identity = hashlib.sha256(
                (source + "\0" + core_type + "\0" + runtime_name).encode("utf-8")
            ).hexdigest()
            child_cache_key = (index, chip_rank, duration_us, source_identity)
            with compiled_children_lock:
                cached_child = compiled_children.get(child_cache_key)
            if cached_child is not None:
                return cached_child
            binary = _compile_stub(
                entry,
                core_type,
                compiler,
                pto_isa_root,
                runtime_name,
                zero_duration=zero_duration,
                source=source,
            )
            if not binary:
                raise NativeDelayHookError(
                    f"compiled replacement is empty for {program}:{func_id}"
                )
            replacement = CoreCallable.build(signature=signature, binary=binary)
            _stamp_causal_duration(
                replacement,
                program=program,
                chip_rank=chip_rank,
                func_id=func_id,
                duration_us=duration_us,
            )
            audit = {
                "func_id": func_id,
                "core_type": core_type,
                "duration_us": 0.0 if zero_duration else duration_us,
                "modeled": True,
                "binary_sha256": hashlib.sha256(binary).hexdigest(),
            }
            result = (func_id, replacement, audit)
            with compiled_children_lock:
                existing = compiled_children.setdefault(child_cache_key, result)
            return existing

        def causal_control_children(
            features: dict[str, Any], rank: int
        ) -> dict[int, Any]:
            key = _feature_key(features)
            children: dict[int, Any] = {}
            for func_id, variants_by_key in per_control.items():
                ranks = variants_by_key.get(key)
                if ranks is None or rank not in ranks:
                    raise NativeDelayHookError(
                        f"no exact causal control model for {program}:{func_id}:rank{rank}: {features}"
                    )
                index = child_index_by_id[func_id]
                child = callable_obj.child(index)
                signature = [child.sig(i) for i in range(int(child.sig_count))]
                preserved = CoreCallable.build(
                    signature=signature,
                    binary=_core_binary(child),
                )
                _stamp_causal_duration(
                    preserved,
                    program=program,
                    chip_rank=rank,
                    func_id=func_id,
                    duration_us=ranks[rank],
                )
                children[func_id] = preserved
            return children

        with ThreadPoolExecutor(max_workers=min(16, len(modeled_indices) or 1)) as executor:
            compiled = list(executor.map(compile_child, modeled_indices))
        compiled_by_func_id = {func_id: child for func_id, child, _ in compiled}

        def make_callable(children_by_func_id: dict[int, Any]) -> Any:
            return ChipCallable.build(
                signature=[callable_obj.sig(i) for i in range(int(callable_obj.sig_count))],
                func_name=callable_obj.func_name,
                binary=_parent_binary(callable_obj),
                children=[
                    (
                        func_id,
                        children_by_func_id.get(func_id, callable_obj.child(index)),
                    )
                    for index, func_id in enumerate(child_ids)
                ],
                config_name=callable_obj.config_name,
            )

        replacement_callable = make_callable(compiled_by_func_id)

        rank_sets = {
            tuple(sorted(int(variant["chip_rank"]) for variant in entry.get("rank_variants", [])))
            for entry in per_func.values()
            if entry.get("rank_variants")
        }
        if len(rank_sets) > 1:
            raise NativeDelayHookError(
                f"inconsistent rank variants for {program}: {sorted(rank_sets)}"
            )
        rank_ids = next(iter(rank_sets), tuple())

        def rank_entry(func_id: int, rank: int) -> dict[str, Any]:
            variants = per_func[func_id].get("rank_variants", [])
            if not variants:
                return per_func[func_id]
            matches = [
                variant
                for variant in variants
                if int(variant.get("chip_rank", -1)) == rank
            ]
            if len(matches) != 1:
                raise NativeDelayHookError(
                    f"{program}:{func_id} has {len(matches)} models for rank {rank}"
                )
            return matches[0]

        rank_children: dict[int, dict[int, Any]] = {}
        if rank_ids:
            for rank in rank_ids:
                with ThreadPoolExecutor(max_workers=min(16, len(modeled_indices) or 1)) as executor:
                    rank_compiled = list(
                        executor.map(
                            lambda index, rank=rank: compile_child(
                                index, rank_entry(child_ids[index], rank), rank
                            ),
                            modeled_indices,
                        )
                    )
                children = {func_id: child for func_id, child, _ in rank_compiled}
                rank_children[rank] = children
            base_ranked = {
                rank: make_callable(children) for rank, children in rank_children.items()
            }
            if _phase_mixed_enabled():
                _RANK_PHASE_CALLABLE_VARIANTS[id(replacement_callable)] = (
                    _phase_variant_ranked_callables(
                        base_ranked, program=program
                    )
                )
                for rank, chip_callable in base_ranked.items():
                    _RANK_CALLABLE_VARIANTS.setdefault(id(replacement_callable), {})[
                        rank
                    ] = chip_callable
            else:
                _RANK_CALLABLE_VARIANTS[id(replacement_callable)] = base_ranked

        variant_keys = sorted(
            {
                _feature_key(
                    _normalize_variant_features(
                        program, dict(features)
                    )
                )
                for entry in per_func.values()
                for variant in entry.get("feature_variants", [])
                for features in [variant.get("features", {})]
                if features
            }
        )
        expected_variant_keys = set(variant_keys)
        for func_id, variants_by_key in per_control.items():
            if set(variants_by_key) != expected_variant_keys:
                raise NativeDelayHookError(
                    f"causal control feature coverage mismatch for {program}:{func_id}: "
                    f"missing={sorted(expected_variant_keys - set(variants_by_key))}, "
                    f"extra={sorted(set(variants_by_key) - expected_variant_keys)}"
                )
        variants: list[tuple[dict[str, Any], Any]] = []
        for variant_key in variant_keys:
            features = json.loads(variant_key)
            variant_indices = [
                index
                for index, func_id in enumerate(child_ids)
                if func_id in per_func
                and any(
                    _feature_key(
                        _normalize_variant_features(
                            program, dict(item.get("features", {}))
                        )
                    )
                    == variant_key
                    for item in per_func[func_id].get("feature_variants", [])
                )
            ]
            if not variant_indices:
                continue
            def variant_entry(func_id: int, rank: int | None = None) -> dict[str, Any]:
                base = per_func[func_id] if rank is None else rank_entry(func_id, rank)
                for item in base.get("feature_variants", []):
                    normalized = _normalize_variant_features(
                        program, dict(item.get("features", {}))
                    )
                    if _feature_key(normalized) == variant_key:
                        return {
                            **base,
                            **item,
                            "features": normalized,
                            "feature_variants": [],
                        }
                if rank is not None and base.get("feature_variants"):
                    raise NativeDelayHookError(
                        f"no feature variant for {program}:{func_id}:rank{rank}: {features}"
                    )
                return {**base, "feature_variants": []}
            with ThreadPoolExecutor(max_workers=min(16, len(variant_indices))) as executor:
                variant_compiled = list(
                    executor.map(
                        lambda index: compile_child(index, variant_entry(child_ids[index])),
                        variant_indices,
                    )
                )
            variant_children = dict(compiled_by_func_id)
            variant_children.update({func_id: child for func_id, child, _ in variant_compiled})
            candidate_callable = make_callable(variant_children)
            if rank_ids:
                ranked_candidates: dict[int, Any] = {}
                for rank in rank_ids:
                    with ThreadPoolExecutor(max_workers=min(16, len(variant_indices))) as executor:
                        rank_variant_compiled = list(
                            executor.map(
                                lambda index, rank=rank: compile_child(
                                    index, variant_entry(child_ids[index], rank), rank
                                ),
                                variant_indices,
                            )
                        )
                    children = dict(rank_children[rank])
                    children.update(
                        {func_id: child for func_id, child, _ in rank_variant_compiled}
                    )
                    children.update(causal_control_children(features, rank))
                    ranked_candidates[rank] = make_callable(children)
                if _phase_mixed_enabled():
                    _RANK_PHASE_CALLABLE_VARIANTS[id(candidate_callable)] = (
                        _phase_variant_ranked_callables(
                            ranked_candidates, program=program
                        )
                    )
                    for rank, chip_callable in ranked_candidates.items():
                        _RANK_CALLABLE_VARIANTS.setdefault(id(candidate_callable), {})[
                            rank
                        ] = chip_callable
                else:
                    _RANK_CALLABLE_VARIANTS[id(candidate_callable)] = ranked_candidates
            variants.append((features, candidate_callable))
        _FEATURE_VARIANTS[id(replacement_callable)] = variants
        bundle = {
            "program": program,
            "replacement_callable": replacement_callable,
            "variants_by_key": {
                _feature_key(features): candidate for features, candidate in variants
            },
            "replacement_audit": [audit for _, _, audit in compiled],
            "omitted_func_ids": omitted_func_ids,
            "preserved_func_ids": sorted(
                preserved_by_program.get(program, set()) & set(omitted_func_ids)
            ),
            "callable_fingerprint": _callable_fingerprint(replacement_callable),
            "runtime_name": runtime_name,
            "runtime_config": runtime_config,
        }
        if not save_prebuilt:
            with assembly_bundles_lock:
                existing_bundle = assembly_bundles.setdefault(bundle_key, bundle)
            if existing_bundle is not bundle:
                return select_bundle(existing_bundle, cache_hit=True)
        return select_bundle(bundle, cache_hit=False)

    assemble._pypto_original_compile_and_assemble = original_assemble
    device_runner._compile_and_assemble = assemble
    _install_rank_callable_dispatch()
    _install_feature_dispatch(models, audit_path, plan_sha256)
    graph_model_raw = os.environ.get(
        "PYPTO_NATIVE_DELAY_GRAPH_MODEL_PLAN", ""
    ).strip()
    if graph_model_raw:
        _install_graph_budget(Path(graph_model_raw).resolve(), audit_path, plan_sha256)
    graph_timing_raw = os.environ.get("PYPTO_NATIVE_DELAY_GRAPH_TIMING", "").strip()
    if graph_timing_raw:
        _install_graph_timing(Path(graph_timing_raw).resolve())
    _install_virtual_model_memory(memory_profile, plan.get("model"))
    _INSTALLED = True


if __name__ == "__main__":
    install()
