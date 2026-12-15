"""Run durable chat workers independently of the evaluation worker."""

import argparse
import concurrent.futures
import json
import logging
import signal
import sys
import threading
import time
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import settings
from core.llm_usage import record_llm_usage_event
from db import close_pool, get_cursor
from modules.ai import chat_runs
from modules.ai.chat_runner import execute_run, private_response

logger = logging.getLogger("nanshan.ai.chat.worker")


def _future_status(future):
    """收割单个执行 Future：异常只汇报、不传播，避免杀死主循环。"""
    try:
        return future.result()
    except concurrent.futures.CancelledError:
        return "cancelled"
    except Exception:
        logger.exception("chat execution future crashed")
        return "error"


def probe_agent():
    parsed = urlparse(settings.AI_CHAT_STREAM_URL)
    url = f"{parsed.scheme}://{parsed.netloc}/internal/ai/ready"
    try:
        request = urllib.request.Request(url, headers={"X-AI-Service-Key": settings.AI_INTERNAL_SERVICE_KEY})
        with private_response(request, time.monotonic() + 2) as response:
            payload = json.loads(response.read(4096))
            return (
                response.status == 200
                and isinstance(payload, dict)
                and payload.get("schemaVersion") == 1
                and payload.get("capacity") == settings.AI_CHAT_GLOBAL_SLOTS
                and type(payload.get("executionBudgetSeconds")) in (int, float)
                and payload["executionBudgetSeconds"] >= min(55, settings.AI_CHAT_EXECUTION_SECONDS)
                and payload.get("modelConfigured") is True
            )
    except Exception:
        return False


def drain_usage_outbox() -> bool:
    parsed = urlparse(settings.AI_CHAT_STREAM_URL)
    url = f"{parsed.scheme}://{parsed.netloc}/internal/ai/usage-outbox"
    headers = {"X-AI-Service-Key": settings.AI_INTERNAL_SERVICE_KEY, "Content-Type": "application/json"}
    try:
        request = urllib.request.Request(url, headers=headers)
        with private_response(request, time.monotonic() + 2) as response:
            batch = json.loads(response.read(128 * 1024))
        acknowledgements = []
        for row in batch["items"][:50]:
            event = row["event"]
            call_id = event.get("llmCallId")
            if not isinstance(call_id, str) or not call_id.startswith("llm-") or len(call_id) > 96:
                raise ValueError("invalid usage call ID")
            record_llm_usage_event(event, raise_on_error=True)
            acknowledgements.append({"llmCallId": call_id, "revision": row["revision"]})
        if acknowledgements:
            ack = urllib.request.Request(
                url + "/ack", headers=headers, data=json.dumps({"items": acknowledgements}).encode(), method="POST"
            )
            with private_response(ack, time.monotonic() + 2):
                pass
        return True
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            logger.warning("LLM usage outbox transport failed: %s", exc.code)
    except Exception as exc:
        logger.warning("LLM usage outbox delivery deferred: %s", type(exc).__name__)
    return False


def main():
    parser = argparse.ArgumentParser(description="Run durable chat execution leases and recovery")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--health", action="store_true")
    parser.add_argument("--reaper-only", action="store_true")
    args = parser.parse_args()
    if args.health:
        status = chat_runs.health_status()
        print(json.dumps(status))
        return 0 if all(status.values()) else 2
    if not args.reaper_only and not chat_runs.configuration_ready():
        print("Chat worker configuration unavailable: private stream URL and service key are required")
        return 2
    if settings.AI_CHAT_RENEW_SECONDS >= settings.AI_CHAT_LEASE_SECONDS:
        print("Renew interval must be shorter than lease duration")
        return 2
    stop = threading.Event()

    def shutdown(*_args):
        stop.set()

    for signal_id in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signal_id, shutdown)
    worker_id = str(uuid.uuid4())
    if not args.reaper_only:
        with get_cursor(commit=True) as cur:
            cur.execute(
                "INSERT INTO ai_chat_execution_slot(slot_id) SELECT generate_series(1, %s) ON CONFLICT DO NOTHING",
                (settings.AI_CHAT_GLOBAL_SLOTS,),
            )
    futures = set()
    last_housekeeping = 0.0
    next_usage_sync = 0.0
    consecutive_usage_failures = 0
    from modules.ai_runtime.snapshots import start_monitor

    monitor = start_monitor("chat-worker") if not args.reaper_only else None
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=settings.AI_CHAT_GLOBAL_SLOTS) as pool:
            while not stop.is_set():
                for future in list(futures):
                    if future.done():
                        print(f"chat execution status={_future_status(future)}")
                        futures.remove(future)
                now = time.monotonic()
                if now - last_housekeeping >= settings.AI_CHAT_REAP_SECONDS:
                    # 房务异常相互隔离：单个数据库抖动不得终止 Worker 主循环（R1.6）
                    try:
                        chat_runs.reap_runs()
                    except Exception:
                        logger.exception("chat reap failed")
                    if not args.reaper_only:
                        try:
                            chat_runs.heartbeat_worker(worker_id, probe_agent())
                        except Exception:
                            logger.exception("chat worker heartbeat failed")
                    last_housekeeping = now
                if not args.reaper_only and now >= next_usage_sync:
                    if drain_usage_outbox():
                        consecutive_usage_failures = 0
                    else:
                        consecutive_usage_failures = min(consecutive_usage_failures + 1, 4)
                        logger.warning("LLM usage sync deferred consecutive_failures=%s", consecutive_usage_failures)
                    next_usage_sync = time.monotonic() + min(60, 5 * (2**consecutive_usage_failures))
                if not args.reaper_only and len(futures) < settings.AI_CHAT_GLOBAL_SLOTS:
                    try:
                        run = chat_runs.claim_one(worker_id)
                    except Exception:
                        logger.exception("chat claim failed")
                        run = None
                    if run:
                        futures.add(pool.submit(execute_run, run))
                if args.once:
                    statuses = []
                    for future in futures:
                        statuses.append(_future_status(future))
                    print(f"chat worker once={','.join(statuses) if statuses else 'idle'}")
                    return 0 if all(status == "succeeded" for status in statuses) else 1
                stop.wait(0.5)
        return 0
    finally:
        if monitor:
            monitor.stop()
        if not args.reaper_only:
            # 优雅退出：给在途执行一个有界收尾窗口，超时后交由租约回收
            deadline = time.monotonic() + max(1, min(settings.AI_CHAT_LEASE_SECONDS, 20))
            for future in futures:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                concurrent.futures.wait([future], timeout=remaining)
            try:
                with get_cursor(commit=True) as cur:
                    cur.execute("DELETE FROM ai_chat_worker WHERE worker_id = %s", (worker_id,))
            except Exception:
                logger.exception("chat worker cleanup failed")
        close_pool()


if __name__ == "__main__":
    raise SystemExit(main())
