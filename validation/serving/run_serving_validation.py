"""Run static and runtime validation for a generated serving package."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .cli_checks import (
    add_deployment_flags,
    add_parallel_flags,
    check_feature_declarations,
    check_help,
    check_manifest,
)
from .common import feature_set, load_yaml, result
from .http_checks import (
    check_basic_endpoints,
    check_chat,
    check_repeated_prefix,
    request,
)
from .metrics_checks import check_metric_deltas, check_metric_families
from .profile_checks import check_features
from .service_process import ServiceProcess


def _resolve_path(value: Any, base: Path) -> Path | None:
    if not value:
        return None
    path = Path(str(value))
    return path if path.is_absolute() else (base / path).resolve()


def _resolve_command(command: list[str], service_root: Path) -> list[str]:
    placeholder = "$" + "{SERVICE_ROOT}"
    resolved = []
    for item in command:
        value = item.replace(placeholder, str(service_root))
        if value.startswith("./"):
            value = str(service_root / value[2:])
        resolved.append(value)
    return resolved


def _write_report(path: Path, checks: list[dict[str, Any]], metadata: dict[str, Any]) -> int:
    status_values = {check["status"] for check in checks}
    if "failed" in status_values:
        status = "failed"
        exit_code = 1
    elif "inconclusive" in status_values or "skipped" in status_values:
        status = "partial"
        exit_code = 2
    else:
        status = "passed"
        exit_code = 0
    report = {
        "schema": 1,
        "status": status,
        "checks": checks,
        "metadata": metadata,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return exit_code


def _load_contract() -> dict[str, Any]:
    return load_yaml(Path(__file__).with_name("contract.yaml"))


def _run(args: argparse.Namespace) -> int:
    spec_path = Path(args.spec).resolve()
    service_root = Path(args.service_root).resolve()
    manifest_path = Path(args.manifest).resolve()
    output_path = Path(args.output).resolve()
    checks: list[dict[str, Any]] = []
    metadata = {
        "spec": str(spec_path),
        "service_root": str(service_root),
        "manifest": str(manifest_path),
    }

    try:
        spec = load_yaml(spec_path)
        manifest = load_yaml(manifest_path)
        contract = _load_contract()
    except (OSError, ValueError, RuntimeError) as exc:
        return _write_report(
            output_path,
            [result("validator.input", "validator", "failed", error=exc)],
            metadata,
        )

    required, optional, disabled = feature_set(spec)
    metadata["required_features"] = sorted(required)
    metadata["optional_features"] = sorted(optional)
    metadata["disabled_features"] = sorted(disabled)

    checks.extend(check_manifest(manifest, service_root))
    checks.extend(check_feature_declarations(manifest, required, disabled))
    if any(check["status"] == "failed" for check in checks):
        return _write_report(output_path, checks, metadata)

    service = manifest["service"]
    deployment = spec.get("deployment") or {}
    command = _resolve_command(service["command"], service_root)
    try:
        command, parallel_sizes = add_parallel_flags(
            command, deployment, contract["parallel_cli_flags"],
        )
    except ValueError as exc:
        checks.append(result("cli.parallel_sizes", "cli-contract", "failed", error=exc))
        return _write_report(output_path, checks, metadata)
    if parallel_sizes:
        metadata["parallel_sizes"] = parallel_sizes
    command = add_deployment_flags(command, deployment)
    env_script = _resolve_path(
        deployment.get("pypto_env_script"),
        spec_path.parent,
    )
    required_flags = (*contract["required_cli_flags"], *parallel_sizes)
    checks.extend(check_help(
        command,
        service_root,
        flags=required_flags,
        env_script=env_script,
    ))

    if args.static_only or any(check["status"] == "failed" for check in checks):
        return _write_report(output_path, checks, metadata)

    host = service.get("host") or (spec.get("deployment") or {}).get("host") or "127.0.0.1"
    port = service.get("port") or (spec.get("deployment") or {}).get("port") or 8000
    endpoints = service.get("endpoints") or {}
    model_name = (
        service.get("model_name")
        or (spec.get("deployment") or {}).get("served_model_name")
        or "validation"
    )
    log_path = output_path.with_name("serving-validation.log")
    process = ServiceProcess(
        command,
        cwd=service_root,
        log_path=log_path,
        host=host,
        port=port,
        env_script=env_script,
    )
    base_url = process.base_url
    health_path = endpoints.get("health", "/health")
    startup_timeout = float(service.get("startup_timeout_seconds", 120))
    shutdown_timeout = float(service.get("shutdown_timeout_seconds", 30))
    metrics_before = ""

    try:
        process.start()
        ready = process.wait_ready(health_path, startup_timeout)
        checks.append(result(
            "runtime.start",
            "service-lifecycle",
            "passed" if ready else "failed",
            expected={"health_status": 200},
            observed={"base_url": base_url, "ready": ready},
            evidence=[log_path],
            error="service did not become ready" if not ready else None,
        ))
        if ready and "ttft-tpot-observability" in required:
            metrics_path = endpoints.get("metrics", "/metrics")
            before_response = request(base_url, metrics_path)
            metrics_before = before_response.body.decode("utf-8", errors="replace")
            checks.append(result(
                "metrics.endpoint",
                "ttft-tpot-observability",
                "passed" if before_response.status == 200 else "failed",
                expected={"status": 200},
                observed={"status": before_response.status},
                error=before_response.error,
            ))

        if ready and "http" in required:
            checks.extend(check_basic_endpoints(base_url, endpoints))
            checks.append(check_chat(base_url, endpoints, stream=False, model_name=model_name))

        if ready and "sse" in required:
            checks.append(check_chat(base_url, endpoints, stream=True, model_name=model_name))

        if ready and "prefix-caching" in required:
            checks.append(check_repeated_prefix(base_url, endpoints, model_name=model_name))

        if ready and "ttft-tpot-observability" in required:
            if "http" not in required:
                checks.append(check_chat(base_url, endpoints, stream=False, model_name=model_name))
            after_response = request(base_url, metrics_path)
            metrics_after = after_response.body.decode("utf-8", errors="replace")
            if after_response.status == 200:
                checks.append(check_metric_families(metrics_after, contract))
                checks.append(check_metric_deltas(metrics_before, metrics_after))
            else:
                checks.append(result(
                    "metrics.after",
                    "ttft-tpot-observability",
                    "failed",
                    expected={"status": 200},
                    observed={"status": after_response.status},
                    error=after_response.error,
                ))
    except (OSError, ValueError, RuntimeError) as exc:
        checks.append(result("runtime.process", "service-lifecycle", "failed", error=exc))
    finally:
        return_code = process.stop(shutdown_timeout)
        checks.append(result(
            "runtime.shutdown",
            "service-lifecycle",
            "passed" if return_code in (0, -15, -2) else "failed",
            expected={"clean_shutdown": True},
            observed={"returncode": return_code},
            evidence=[log_path],
            error="service did not exit cleanly" if return_code not in (0, -15, -2) else None,
        ))

    profile_value = args.profile_trace
    if not profile_value:
        evidence = manifest.get("evidence") or {}
        if isinstance(evidence, dict):
            profile_value = evidence.get("profile_trace")
    profile_path = _resolve_path(profile_value, service_root)
    checks.extend(check_features(profile_path, required, contract))
    return _write_report(output_path, checks, metadata)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True, help="input serving_spec.yaml")
    parser.add_argument("--service-root", required=True, help="generated service directory")
    parser.add_argument("--manifest", required=True, help="generated serving_manifest.yaml")
    parser.add_argument("--output", required=True, help="JSON evidence output")
    parser.add_argument("--profile-trace", help="Chrome trace used for behavior checks")
    parser.add_argument("--static-only", action="store_true")
    return _run(parser.parse_args())


if __name__ == "__main__":
    sys.exit(main())
