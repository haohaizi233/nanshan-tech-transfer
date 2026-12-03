import logging
import re
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic, sleep
from uuid import uuid4

from app import llm_usage_outbox

_trace_id = ContextVar("ai_trace_id", default="")
_stage_observer = ContextVar("ai_stage_observer", default=None)
_current_stage = ContextVar("ai_current_stage", default="unknown")
_llm_usages: ContextVar[list[dict] | None] = ContextVar("ai_llm_usages", default=None)
_usage_observer = ContextVar("ai_usage_observer", default=None)
_usage_attribution = ContextVar("ai_usage_attribution", default=None)
_logger = logging.getLogger("nanshan.ai.trace")

# 阶段级计数白名单：只允许业务可解释的指标名进日志，避免任意 key 注入。
_COUNT_WHITELIST = {
    "candidate_count",
    "selected_count",
    "returned_count",
    "llm_call_count",
    "llm_error_count",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "db_query_count",
    "stage_count",
}

# 降级原因白名单。
_DEGRADATION_WHITELIST = {
    "small_candidate_set",
    "budget_low",
    "rerank_failed",
    "context_limit",
    "no_candidates",
    "visibility_changed",
    "preference_weighted",
    "llm_degraded",
    "retrieval_degraded",
    "empty_diagnostics",
}


def current_trace_id() -> str:
    return _trace_id.get()


@contextmanager
def stage_observer(observer):
    token = _stage_observer.set(observer)
    try:
        yield
    finally:
        _stage_observer.reset(token)


def emit_stage(stage: str):
    _current_stage.set(str(stage or "unknown"))
    observer = _stage_observer.get()
    if observer is not None:
        observer(stage)


def current_stage() -> str:
    return _current_stage.get()


@contextmanager
def usage_observer(observer, attribution=None):
    token = _usage_observer.set(observer)
    attribution_token = _usage_attribution.set(attribution)
    try:
        yield
    finally:
        _usage_observer.reset(token)
        _usage_attribution.reset(attribution_token)


def spool_llm_usage(entry: dict, *, wait_seconds: float = 0) -> bool:
    if _llm_usages.get() is None:
        return True
    payload = {**(_usage_attribution.get() or {}), **entry}
    for attempt in range(3):
        try:
            llm_usage_outbox.enqueue(payload, wait_seconds=wait_seconds)
        except (OSError, ValueError, llm_usage_outbox.sqlite3.Error) as exc:
            if attempt < 2 and isinstance(exc, llm_usage_outbox.sqlite3.OperationalError) and "locked" in str(exc):
                sleep(0.05 * (2 ** attempt))
                continue
            llm_usage_outbox.record_write_health(failed=True)
            _logger.error("LLM usage outbox unavailable: %s", type(exc).__name__)
            return False
        else:
            llm_usage_outbox.record_write_health(failed=False)
            return True
    return False


def trace_llm_usage(entry: dict) -> None:
    bucket = _llm_usages.get()
    if bucket is not None and isinstance(entry, dict):
        spool_llm_usage(entry)
        bucket.append(entry)
        observer = _usage_observer.get()
        if observer is not None:
            observer(entry)


def get_llm_usages() -> list[dict]:
    bucket = _llm_usages.get()
    return list(bucket) if bucket else []


def trace_count(name: str, count: int):
    if name not in _COUNT_WHITELIST:
        return
    if type(count) is int and count >= 0:
        _logger.info(
            "agent_count trace_id=%s metric=%s value=%d", current_trace_id(), name, count
        )


def trace_degradation(reason: str):
    if reason in _DEGRADATION_WHITELIST:
        _logger.info(
            "agent_degradation trace_id=%s reason=%s", current_trace_id(), reason
        )


@contextmanager
def request_trace(request_id: str | None = None):
    identifier = (
        request_id
        if isinstance(request_id, str) and re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", request_id)
        else uuid4().hex
    )
    token = _trace_id.set(identifier)
    usage_token = _llm_usages.set([])
    stage_token = _current_stage.set("unknown")
    try:
        yield identifier
    finally:
        _current_stage.reset(stage_token)
        _llm_usages.reset(usage_token)
        _trace_id.reset(token)


@contextmanager
def trace_stage(name: str):
    started = monotonic()
    outcome = "ok"
    try:
        yield
    except BaseException:
        outcome = "error"
        raise
    finally:
        _logger.info(
            "agent_stage trace_id=%s stage=%s duration_ms=%.1f outcome=%s",
            current_trace_id(), name, (monotonic() - started) * 1000, outcome,
        )
