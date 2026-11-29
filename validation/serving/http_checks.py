"""HTTP and SSE checks for generated serving systems."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from .common import result


@dataclass
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes
    error: str | None = None


def request(
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 30,
) -> HttpResponse:
    data = None
    request_headers = {"Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    if payload is not None:
        data = json.dumps(payload).encode()
        request_headers["Content-Type"] = "application/json"
    req = urllib.request.Request(
        base_url.rstrip("/") + path,
        data=data,
        headers=request_headers,
        method=method,
    )
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as response:
            return HttpResponse(response.status, dict(response.headers.items()), response.read())
    except urllib.error.HTTPError as exc:
        return HttpResponse(exc.code, dict(exc.headers.items()), exc.read())
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return HttpResponse(0, {}, b"", str(exc))


def check_basic_endpoints(base_url: str, endpoints: dict[str, str]) -> list[dict[str, Any]]:
    checks = []
    health = request(base_url, endpoints.get("health", "/health"))
    checks.append(result("http.health", "http", "passed" if health.status == 200 else "failed",
                          expected={"status": 200}, observed={"status": health.status},
                          error=health.error))
    models = request(base_url, endpoints.get("models", "/v1/models"))
    checks.append(result("http.models", "http", "passed" if models.status == 200 else "failed",
                          expected={"status": 200}, observed={"status": models.status},
                          error=models.error))
    return checks


def check_chat(
    base_url: str,
    endpoints: dict[str, str],
    *,
    stream: bool,
    model_name: str = "validation",
) -> dict[str, Any]:
    path = endpoints.get("chat_completions", "/v1/chat/completions")
    payload = {
        "model": model_name,
        "messages": [{"role": "user", "content": "validation probe"}],
        "max_tokens": 4,
        "temperature": 0,
        "stream": stream,
    }
    response = request(
        base_url,
        path,
        method="POST",
        payload=payload,
        headers={"Accept": "text/event-stream"} if stream else None,
    )
    body = response.body.decode("utf-8", errors="replace")
    if stream:
        valid = response.status == 200 and "data:" in body
        observed = {"status": response.status, "data_events": body.count("data:")}
        return result("http.sse", "sse", "passed" if valid else "failed",
                       expected={"status": 200, "data_events": True}, observed=observed,
                       error=response.error or "stream response has no SSE data event" if not valid else None)
    valid = response.status == 200
    return result("http.chat_completion", "http", "passed" if valid else "failed",
                  expected={"status": 200}, observed={"status": response.status},
                  error=response.error or body[:500] if not valid else None)


def check_repeated_prefix(
    base_url: str,
    endpoints: dict[str, str],
    *,
    model_name: str,
) -> dict[str, Any]:
    prefix = "repeatable prefix " * 24
    payload = {
        "model": model_name,
        "messages": [{"role": "user", "content": prefix + "request"}],
        "max_tokens": 2,
        "temperature": 0,
        "stream": False,
    }
    first = request(
        base_url,
        endpoints.get("chat_completions", "/v1/chat/completions"),
        method="POST",
        payload=payload,
    )
    second = request(
        base_url,
        endpoints.get("chat_completions", "/v1/chat/completions"),
        method="POST",
        payload=payload,
    )
    valid = first.status == 200 and second.status == 200
    return result(
        "http.repeated_prefix",
        "prefix-caching",
        "passed" if valid else "failed",
        expected={"two_successful_requests_with_shared_prefix": True},
        observed={"first_status": first.status, "second_status": second.status},
        error=first.error or second.error or "repeated-prefix probe failed" if not valid else None,
    )
