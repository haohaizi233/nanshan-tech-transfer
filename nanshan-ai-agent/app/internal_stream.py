import asyncio
import hmac
import json
import logging
import queue
import re
import threading
import time
from threading import Event

from fastapi import HTTPException
from starlette.responses import StreamingResponse

from app.config import settings
from app.runtime_trace import usage_observer


logger = logging.getLogger("nanshan.ai.agent")

HEARTBEAT_SECONDS = 5.0
MAX_EVENT_BYTES = 64 * 1024
MAX_RESULT_BYTES = 1024 * 1024
MAX_STREAM_BYTES = 2 * 1024 * 1024

# 允许出现在 error 事件中的结构化原因（与消费端 chat_runner._AGENT_REASON_MAP 对齐）。
_REASON_TOKEN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def _failure_reason(exc):
    """把执行异常映射为 error 事件的结构化 reason（R2.7/CF-2）。

    - TimeoutError -> timeout
    - HTTPException(detail 含 agentReason/reason 且为合法 token) -> 原因透传
      （例：database_unavailable / overloaded / router_error）
    - HTTPException(layer=llm / 含 llmReason) -> llm_error（llmReason 原文不外泄）
    - 其他 -> execution_failed（不外泄异常细节）
    """
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, HTTPException):
        detail = exc.detail
        if isinstance(detail, dict):
            if detail.get("layer") == "llm" or "llmReason" in detail:
                return "llm_error"
            for key in ("agentReason", "reason"):
                value = detail.get(key)
                if isinstance(value, str) and _REASON_TOKEN.match(value):
                    return value
        return "execution_failed"
    return "execution_failed"


def authorize_internal(supplied):
    configured = settings.AI_INTERNAL_SERVICE_KEY
    if not configured:
        raise HTTPException(status_code=503, detail={"reason": "internal_key_not_configured"})
    if not supplied or not hmac.compare_digest(supplied.encode("utf-8"), configured.encode("utf-8")):
        raise HTTPException(status_code=401, detail={"reason": "unauthorized"})


def prepare_stream(body, request, *, slots, executor, run, timeout_seconds):
    authorize_internal(request.headers.get("X-AI-Service-Key"))
    if not slots.acquire(blocking=False):
        raise HTTPException(status_code=503, detail={"reason": "overloaded"})
    events = queue.Queue(maxsize=32)
    stopped = Event()
    execution_id = body.executionId
    deadline_at = time.monotonic() + timeout_seconds
    sequence = [0]
    # 终结事件（result / error）单独存放，不与阶段事件抢队列容量。
    #
    # 原因：阶段事件是有损的（丢一两个不影响结论），而终结事件是唯一的。
    # 原实现把两者放进同一个有界队列，消费端一旦变慢触发 queue.Full，
    # 终结事件会被连带丢弃——用户拿到的不是结果，而是一个「溢出」错误。
    terminal = []
    terminal_lock = threading.Lock()
    overflow = Event()

    def publish(event):
        if stopped.is_set():
            return
        event["executionId"] = execution_id
        try:
            events.put_nowait(event)
        except queue.Full:
            # 阶段事件可丢：记录溢出并停止继续投递，避免内存无界增长。
            overflow.set()
            stopped.set()

    def publish_terminal(event):
        """投递唯一的终结事件。永不丢弃，且保证至多一个。"""
        event["executionId"] = execution_id
        with terminal_lock:
            if terminal:
                return
            terminal.append(event)
        stopped.set()

    def observer(stage):
        sequence[0] += 1
        publish({"type": "stage", "stage": stage, "sequence": sequence[0]})

    def execute():
        try:
            send_usage = (
                (lambda entry: publish({"type": "usage", "usage": entry}))
                if request.headers.get("X-AI-Usage-Events") == "1"
                else None
            )
            with usage_observer(send_usage, {"executionId": execution_id, "recommendationId": getattr(body, "recommendationId", None), "scene": "chat"}):
                result = run(body, execution_id, deadline_at, observer)
            if time.monotonic() >= deadline_at:
                raise TimeoutError()
            final = {"type": "result", "executionId": execution_id, "result": result.model_dump(exclude_none=True)}
            encoded = (json.dumps(final, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
            if len(encoded) > MAX_EVENT_BYTES:
                observer("failed")
                publish_terminal({"type": "error", "reason": "stream_limit"})
            else:
                publish_terminal(final)
        except Exception as exc:
            observer("failed")
            # R2.7/CF-2：保留结构化原因（agentReason），终结事件必须即时交付。
            # 处理器自身严禁抛异常（历史上未导入 logging 触发 NameError，
            # 终结事件被拖到 deadline 才以 timeout 交付）。
            reason = _failure_reason(exc)
            logger.exception("chat execution failed reason=%s", reason)
            publish_terminal({"type": "error", "reason": reason})

    try:
        worker = executor.submit(execute)
    except BaseException:
        slots.release()
        raise
    worker.add_done_callback(lambda completed: slots.release())

    async def stream():
        total = 0
        last_output = time.monotonic()
        try:
            while True:
                now = time.monotonic()
                # 1) 先把队列里的阶段事件排空——终结事件必须排在所有阶段事件之后，
                #    否则消费端会先收到终结、再收到阶段，触发「终结后仍有事件」。
                event = None
                try:
                    event = events.get_nowait()
                except queue.Empty:
                    pass
                if event is None:
                    # 2) 队列已空：若执行已完成，交付唯一的终结事件。
                    with terminal_lock:
                        pending = terminal[0] if terminal else None
                    if pending is not None:
                        event = pending
                    elif now >= deadline_at:
                        # 3) 执行未在时限内完成：交付超时终结事件。
                        event = {"type": "error", "executionId": execution_id, "reason": "timeout"}
                    elif overflow.is_set():
                        # 4) 阶段事件队列溢出（消费端过慢）：显式失败而非静默丢事件。
                        event = {"type": "error", "executionId": execution_id, "reason": "stream_overflow"}
                    elif now - last_output >= HEARTBEAT_SECONDS:
                        event = {"type": "heartbeat", "executionId": execution_id}
                    else:
                        await asyncio.sleep(min(0.05, max(0.001, deadline_at - now)))
                        continue
                try:
                    line = (json.dumps(event, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
                    result_size = len(json.dumps(event.get("result"), ensure_ascii=False).encode("utf-8")) if event["type"] == "result" else 0
                    if len(line) > MAX_EVENT_BYTES or result_size > MAX_RESULT_BYTES or total + len(line) > MAX_STREAM_BYTES - 256:
                        raise ValueError("stream_limit")
                except (TypeError, ValueError):
                    event = {"type": "error", "executionId": execution_id, "reason": "stream_limit"}
                    line = (json.dumps(event) + "\n").encode("utf-8")
                total += len(line)
                last_output = time.monotonic()
                yield line
                if event["type"] in ("result", "error"):
                    break
        finally:
            stopped.set()
            if not worker.running() and not worker.done():
                worker.cancel()

    return StreamingResponse(stream(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
