"""Single-attempt private Agent stream transport and durable run executor."""

import http.client
import json
import logging
import socket
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager, suppress
from datetime import UTC, datetime

from config import settings
from core.llm_usage import persist_agent_llm_usages
from modules.ai import chat_runs
from modules.ai.chat_context import validate_query_plan

EVENT_BYTES = 64 * 1024
RESULT_BYTES = 1024 * 1024
STREAM_BYTES = 2 * 1024 * 1024
STAGES = ("context", "routing", "retrieving", "reranking", "formatting", "succeeded", "failed")


class StreamError(Exception):
    """内部流协议/执行错误。reason 为脱敏机器原因，供上层映射结构化错误码。"""

    def __init__(self, message, reason="protocol_error"):
        super().__init__(message)
        self.reason = reason


# Agent error 事件 reason → 内部失败原因（与 chat_runs.error_outcome 目录对齐）
_AGENT_REASON_MAP = {
    # Agent 原始原因 → 内部原因
    "database_unavailable": "knowledge_unavailable",
    "llm_error": "llm_unavailable",
    "unauthorized": "protocol_error",
    "stream_limit": "protocol_error",
    "stream_overflow": "protocol_error",
    "router_error": "execution_error",
    "execution_failed": "execution_error",
    # 内部原因原样透传
    "knowledge_unavailable": "knowledge_unavailable",
    "llm_unavailable": "llm_unavailable",
    "agent_unavailable": "agent_unavailable",
    "overloaded": "overloaded",
    "timeout": "timeout",
    "expired": "expired",
    "lease_lost": "lease_lost",
    "protocol_error": "protocol_error",
    "execution_error": "execution_error",
}


def _agent_failure_reason(reason):
    return _AGENT_REASON_MAP.get(reason, "execution_error")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


class _ConnectionBudget:
    def __init__(self, deadline):
        self.deadline = deadline
        self.expired = threading.Event()
        self.connections = []
        self.sockets = []
        self.lock = threading.Lock()

    def track(self, connection):
        with self.lock:
            self.connections.append(connection)

    def check(self):
        if self.expired.is_set() or time.monotonic() >= self.deadline:
            raise StreamError("execution deadline", reason="timeout")

    def track_socket(self, connection_socket):
        with self.lock:
            self.sockets.append(connection_socket)

    def interrupt(self):
        self.expired.set()
        with self.lock:
            connections = tuple(self.connections)
            sockets = tuple(self.sockets)
        for connection_socket in sockets + tuple(connection.sock for connection in connections):
            if connection_socket is not None:
                with suppress(OSError):
                    connection_socket.shutdown(socket.SHUT_RDWR)


class _DeadlineConnection:
    def __init__(self, *args, budget, **kwargs):
        self.budget = budget
        super().__init__(*args, **kwargs)
        budget.track(self)

    def connect(self):
        self.budget.check()
        super().connect()
        self.budget.track_socket(self.sock)
        self.budget.check()


class _HTTPConnection(_DeadlineConnection, http.client.HTTPConnection):
    pass


class _HTTPSConnection(_DeadlineConnection, http.client.HTTPSConnection):
    pass


class _HTTPHandler(urllib.request.HTTPHandler):
    def __init__(self, budget):
        super().__init__()
        self.budget = budget

    def http_open(self, request):
        return self.do_open(lambda *args, **kwargs: _HTTPConnection(*args, budget=self.budget, **kwargs), request)


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, budget):
        super().__init__()
        self.budget = budget

    def https_open(self, request):
        return self.do_open(
            lambda *args, **kwargs: _HTTPSConnection(*args, budget=self.budget, **kwargs),
            request,
            context=self._context,
        )


def private_opener(budget=None):
    handlers = [urllib.request.ProxyHandler({}), NoRedirect()]
    if budget is not None:
        handlers.extend([_HTTPHandler(budget), _HTTPSHandler(budget)])
    return urllib.request.build_opener(*handlers)


@contextmanager
def private_response(request, deadline):
    budget = _ConnectionBudget(deadline)
    budget.check()
    timer = threading.Timer(max(0.001, deadline - time.monotonic()), budget.interrupt)
    timer.daemon = True
    timer.start()
    try:
        with private_opener(budget).open(request, timeout=max(0.001, deadline - time.monotonic())) as response:
            budget.check()
            yield response
    finally:
        timer.cancel()


def validate_result(result):
    if not isinstance(result, dict) or type(result.get("success")) is not bool:
        raise StreamError("invalid result")
    if result["success"] is not True:
        raise StreamError("unsuccessful result")
    if not isinstance(result.get("intent"), str) or not isinstance(result.get("message"), str):
        raise StreamError("invalid result text")
    cards = result.get("data")
    card_limit = 20 if result["intent"] == "evaluate_achievement" else 10
    if not isinstance(cards, list) or len(cards) > card_limit:
        raise StreamError("invalid result cards")
    for card in cards:
        if (
            not isinstance(card, dict)
            or card.get("card_type") not in ("achievement", "demand")
            or type(card.get("id")) is not int
            or card["id"] < 1
        ):
            raise StreamError("invalid card locator")
    plan = result.get("queryPlan")
    if plan is not None:
        try:
            validate_query_plan(plan)
        except ValueError as exc:
            raise StreamError("invalid query plan") from exc
    if len(json.dumps(result, ensure_ascii=False).encode()) > RESULT_BYTES:
        raise StreamError("result limit")
    return result


def consume_stream(stream, execution_id, deadline, on_stage, clock=time.monotonic, *, on_usage=None):
    total = 0
    terminal = None
    previous_sequence = 0
    while True:
        if clock() >= deadline:
            raise StreamError("execution deadline", reason="timeout")
        raw = stream.readline(EVENT_BYTES + 1)
        if clock() >= deadline:
            raise StreamError("execution deadline", reason="timeout")
        if not raw:
            if clock() >= deadline:
                raise StreamError("execution deadline", reason="timeout")
            break
        total += len(raw)
        if len(raw) > EVENT_BYTES or total > STREAM_BYTES or not raw.endswith(b"\n"):
            raise StreamError("stream limit")
        try:
            event = json.loads(raw)
        except (ValueError, UnicodeError) as exc:
            raise StreamError("invalid event JSON") from exc
        if not isinstance(event, dict) or event.get("executionId") != execution_id:
            raise StreamError("execution mismatch")
        if terminal is not None:
            raise StreamError("event after terminal")
        kind = event.get("type")
        if kind == "heartbeat":
            continue
        if kind == "stage":
            stage, sequence = event.get("stage"), event.get("sequence")
            if stage not in STAGES or type(sequence) is not int or sequence <= previous_sequence:
                raise StreamError("invalid stage")
            previous_sequence = sequence
            if stage in ("succeeded", "failed"):
                continue
            if on_stage(stage, sequence) is False:
                raise StreamError("execution ownership lost", reason="lease_lost")
        elif kind == "usage":
            usage = event.get("usage")
            if on_usage is None or not isinstance(usage, dict) or not isinstance(usage.get("llmCallId"), str):
                raise StreamError("invalid usage event")
            on_usage([usage])
        elif kind == "result":
            terminal = validate_result(event.get("result"))
        elif kind == "error":
            # 保留 Agent 结构化原因（agentReason/llmReason/timeout/…），上层映射错误码
            raise StreamError("agent error", reason=event.get("reason") or "execution_failed")
        else:
            raise StreamError("invalid event type")
    if terminal is None:
        raise StreamError("stream ended without result")
    return terminal


def post_agent(url, service_key, payload, budget, on_stage, *, on_usage=None):
    deadline = time.monotonic() + max(0.01, budget)
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode(),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/x-ndjson",
            "X-AI-Service-Key": service_key,
            "X-AI-Timeout-Seconds": str(max(0.01, budget - 0.1)),
        },
        method="POST",
    )
    if on_usage is not None:
        request.add_header("X-AI-Usage-Events", "1")
    with private_response(request, deadline) as response:
        return consume_stream(response, payload["executionId"], deadline, on_stage, on_usage=on_usage)


def _execute_run_impl(run):
    stop = threading.Event()
    lost = threading.Event()

    def persist_usage(usages):
        persist_agent_llm_usages(
            usages,
            recommendation_id=run.get("recommendation_id"),
            execution_id=run.get("execution_id"),
            scene=str(run.get("scene") or "chat"),
        )

    def renew():
        while not stop.wait(settings.AI_CHAT_RENEW_SECONDS):
            try:
                if not chat_runs.renew_run(run):
                    lost.set()
                    return
            except Exception:
                lost.set()
                return

    thread = threading.Thread(target=renew, daemon=True)
    thread.start()
    try:
        remaining = (run["execution_deadline"] - datetime.now(UTC)).total_seconds()
        if remaining <= 0 or lost.is_set():
            return "failed"
        snapshot = run.get("strategy_snapshot") if isinstance(run.get("strategy_snapshot"), dict) else None
        payload = {
            "message": run["user_message"],
            "exclude_owner_user_id": run["user_id"],
            "executionId": run["execution_id"],
            "context": run["context_snapshot"],
        }
        if run.get("recommendation_id"):
            payload["recommendationId"] = run["recommendation_id"]
        if snapshot:
            if settings.AI_RUNTIME_ENABLED:
                if not run.get("runtime_config_version"):
                    raise StreamError("模型配置版本缺失，请重新提交对话", reason="llm_unavailable")
                payload["runtimeConfigVersion"] = run["runtime_config_version"]
            if snapshot.get("strategyVersion"):
                payload["strategyVersion"] = snapshot["strategyVersion"]
            if isinstance(snapshot.get("strategyParams"), dict):
                payload["strategySnapshot"] = snapshot["strategyParams"]
            if snapshot.get("taxonomyVersion"):
                payload["taxonomyVersion"] = snapshot["taxonomyVersion"]
            if isinstance(snapshot.get("taxonomyTerms"), dict):
                payload["taxonomyTerms"] = snapshot["taxonomyTerms"]
        result = post_agent(
            settings.AI_CHAT_STREAM_URL,
            settings.AI_INTERNAL_SERVICE_KEY,
            payload,
            remaining,
            lambda stage, sequence: not lost.is_set() and chat_runs.update_stage(run, stage, sequence),
            on_usage=persist_usage,
        )
        persist_usage(result.get("llmUsages"))
        if lost.is_set():
            return "ownership_lost"
        if not chat_runs.finish_run(run, result=result):
            return "ownership_lost"
        persisted = chat_runs.get_run(run["user_id"], run["turn_id"])
        return persisted["status"] if persisted else "ownership_lost"
    except StreamError as exc:
        reason = _agent_failure_reason(exc.reason)
        logging.getLogger("nanshan.ai.chat").warning(
            "chat execution failed turn=%s reason=%s detail=%s", run["turn_id"], reason, exc
        )
        chat_runs.finish_run(run, **chat_runs.failure_payload(reason))
        return "failed"
    except urllib.error.HTTPError as exc:
        reason = "protocol_error" if exc.code in (401, 403) else "agent_unavailable"
        logging.getLogger("nanshan.ai.chat").warning(
            "chat execution failed turn=%s reason=%s http_status=%s", run["turn_id"], reason, exc.code
        )
        chat_runs.finish_run(run, **chat_runs.failure_payload(reason))
        return "failed"
    except (TimeoutError, OSError) as exc:
        logging.getLogger("nanshan.ai.chat").warning(
            "chat execution failed turn=%s reason=agent_unavailable detail=%r", run["turn_id"], exc
        )
        chat_runs.finish_run(run, **chat_runs.failure_payload("agent_unavailable"))
        return "failed"
    except Exception:
        logging.getLogger("nanshan.ai.chat").exception("chat execution failed turn=%s", run["turn_id"])
        chat_runs.finish_run(run, **chat_runs.failure_payload("execution_error"))
        return "failed"
    finally:
        stop.set()
        thread.join(timeout=1)


def execute_run(run):
    """执行一条聊天运行并记录 chat_worker 任务终态指标（进程内指标）。"""
    from core.observability import metrics

    status = _execute_run_impl(run)
    metrics.record_worker_task("chat_worker", str(status or "unknown"))
    return status
