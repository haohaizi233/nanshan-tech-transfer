"""Private connection to the backend model runtime. The Agent holds no provider keys in managed mode."""

from __future__ import annotations

import json
import os
import re
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic
from uuid import uuid4

from app.config import settings
from app.runtime_trace import current_trace_id

_VERSION: ContextVar[int | None] = ContextVar("ai_runtime_version", default=None)
_EXECUTION: ContextVar[str | None] = ContextVar("ai_runtime_execution", default=None)
_state_lock = threading.Lock()
_version = None
_seen = 0.0
_MAX_BYTES = 2 * 1024 * 1024 + 4096


class RuntimeUnavailable(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def _request(path, timeout, payload=None):
    token = settings.AI_RUNTIME_AGENT_TOKEN
    if len(token) < 32:
        raise RuntimeUnavailable("configuration_unavailable")
    headers = {
        "X-AI-Runtime-Token": token,
        "X-Request-Id": current_trace_id() or "",
        "Content-Type": "application/json",
    }
    request = urllib.request.Request(
        f"{settings.TECH_TRANSFER_API_URL}/internal/ai/runtime/{path}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if payload is not None
        else None,
        headers=headers,
    )
    try:
        with _opener.open(request, timeout=timeout) as response:
            data = response.read(_MAX_BYTES + 1)
        if len(data) > _MAX_BYTES:
            raise RuntimeUnavailable("invalid_response")
        return json.loads(data)["data"]
    except urllib.error.HTTPError as exc:
        exc.close()
        raise RuntimeUnavailable("model_unavailable") from None
    except (OSError, KeyError, ValueError, TypeError):
        raise RuntimeUnavailable("configuration_unavailable") from None


def available():
    with _state_lock:
        return (
            _version is not None
            and monotonic() - _seen <= settings.AI_RUNTIME_MAX_STALE_SECONDS
        )


def _refresh():
    global _version, _seen
    data = _request("version", 0.6)
    version = data.get("version")
    digest = data.get("hash")
    if (
        type(version) is not int
        or version <= 0
        or not isinstance(digest, str)
        or not re.fullmatch(r"[0-9a-f]{64}", digest)
    ):
        raise RuntimeUnavailable("invalid_response")
    with _state_lock:
        if _version is None or version >= _version:
            _version = version
            _seen = monotonic()


@contextmanager
def bind_execution(version=None, execution=None):
    if settings.AI_RUNTIME_ENABLED and version is None:
        with _state_lock:
            if monotonic() - _seen <= settings.AI_RUNTIME_MAX_STALE_SECONDS:
                version = _version
    token = _VERSION.set(version)
    execution_token = _EXECUTION.set(execution)
    try:
        yield
    finally:
        _VERSION.reset(token)
        _EXECUTION.reset(execution_token)


def complete(scene, messages, max_tokens, temperature, timeout):
    version = _VERSION.get()
    if version is None:
        raise RuntimeUnavailable("configuration_unavailable")
    result = _request(
        "complete",
        timeout,
        {
            "scene": scene,
            "version": version,
            "messages": messages,
            "timeout": min(timeout, 60),
            "max_tokens": max_tokens,
            "temperature": temperature,
            "execution_id": _EXECUTION.get(),
        },
    )
    if not isinstance(result.get("content"), str) or not isinstance(
        result.get("usage"), dict
    ):
        raise RuntimeUnavailable("invalid_response")
    return result


def start_monitor():
    stop = threading.Event()
    instance = str(uuid4())

    def run():
        while not stop.is_set():
            error = None
            try:
                _refresh()
            except RuntimeUnavailable:
                error = "configuration_unavailable"
            with _state_lock:
                version = _version
            try:
                _request(
                    "instances",
                    0.6,
                    {
                        "id": instance,
                        "pid": os.getpid(),
                        "version": version,
                        "error": error,
                    },
                )
            except RuntimeUnavailable:
                pass
            stop.wait(0.75)

    thread = threading.Thread(target=run, name="ai-runtime-sync", daemon=True)
    thread.start()
    return stop
