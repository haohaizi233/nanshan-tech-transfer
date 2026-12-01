"""安全后台协调调度器。

严格区分两种逻辑职责（允许同进程独立调度任务，绝不混淆）：

- **Security Maintenance**（本文件 `run_security_maintenance_tick`）：
  风险协调及清理，**零外部 Provider 调用**；
- **Security Delivery Consumer**（本文件 `run_security_delivery_consumer_tick`）：
  负责合法待发送任务消费（会触发真实 Provider 外呼）。
  仅领取 `state='queued' AND provider_called=false` 且在领取窗内的任务；
  unknown / 已进入 Provider 调用结果不明 / 已接受投递 / 已消费挑战 / 已过期挑战
  一律禁止自动重新发送。不宣称严格 Exactly-Once 外部发送（崩溃语义由
  幂等键 + 保守收敛 + DB 最终权威兜底）。

其他：
- 多实例通过 PostgreSQL CAS 互斥认领；
- 暴露可观测积压数量与最后成功时间。
"""

from __future__ import annotations

import logging
import os
import threading
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger("nanshan.security.maintenance")

_DEFAULT_INTERVAL_SECONDS = 30.0
_state_lock = threading.Lock()
_stop_event = threading.Event()
_thread: threading.Thread | None = None
_status: dict[str, Any] = {
    "running": False,
    "lastRunAt": None,
    "lastSuccessAt": None,
    "lastError": None,
    "pendingRiskSyncCount": 0,
    "lastSummary": None,
}


def get_security_maintenance_status() -> dict[str, Any]:
    with _state_lock:
        return dict(_status)


def count_pending_risk_syncs(cursor_factory: Any = None) -> int:
    from db import get_cursor

    factory = cursor_factory or get_cursor
    with factory() as cur:
        cur.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM auth_challenge
            WHERE risk_sync_state IN ('sync_pending', 'retryable_failure')
              AND risk_sync_target IS NOT NULL
            """
        )
        row = cur.fetchone()
    if isinstance(row, dict):
        return int(row.get("cnt") or 0)
    return int(row[0] or 0) if row else 0


def run_security_maintenance_tick(
    limit: int = 50,
    *,
    email_engine: Any = None,
    sms_engine: Any = None,
    cursor_factory: Any = None,
) -> dict[str, Any]:
    """执行一次有界风险协调与过期队列清理，并更新可观测状态。"""
    from modules.security.delivery_models import reconcile_pending_risk_syncs
    from modules.security.sms_gateway import cleanup_delivery_tasks

    now_iso = datetime.now(UTC).isoformat()
    try:
        summary = reconcile_pending_risk_syncs(
            limit=limit,
            email_engine=email_engine,
            sms_engine=sms_engine,
            cursor_factory=cursor_factory,
        )
        if cursor_factory is None:
            cleanup_delivery_tasks()
        backlog = count_pending_risk_syncs(cursor_factory=cursor_factory)
        with _state_lock:
            _status["lastRunAt"] = now_iso
            _status["lastSuccessAt"] = now_iso
            _status["lastError"] = None
            _status["pendingRiskSyncCount"] = backlog
            _status["lastSummary"] = dict(summary)
        return {"ok": True, "summary": summary, "pendingRiskSyncCount": backlog}
    except Exception as exc:
        logger.warning("Security maintenance tick failed: %s", type(exc).__name__)
        with _state_lock:
            _status["lastRunAt"] = now_iso
            _status["lastError"] = type(exc).__name__
        return {"ok": False, "error": type(exc).__name__}


def _loop(interval_seconds: float) -> None:
    while not _stop_event.wait(interval_seconds):
        run_security_maintenance_tick()


def start_security_maintenance(interval_seconds: float = _DEFAULT_INTERVAL_SECONDS) -> bool:
    """在应用生命周期内启动后台协调线程（幂等）。"""
    global _thread
    if os.getenv("PYTEST_CURRENT_TEST") or os.getenv("SECURITY_MAINTENANCE_DISABLED") == "1":
        return False
    with _state_lock:
        if _thread is not None and _thread.is_alive():
            return False
        _stop_event.clear()
        _status["running"] = True
        _thread = threading.Thread(
            target=_loop,
            args=(max(5.0, float(interval_seconds)),),
            name="nanshan-security-maintenance",
            daemon=True,
        )
        _thread.start()
        return True


def stop_security_maintenance(timeout: float = 2.0) -> None:
    global _thread
    _stop_event.set()
    t = _thread
    if t is not None and t.is_alive():
        t.join(timeout=timeout)
    with _state_lock:
        _status["running"] = False
        _thread = None


# ══ Security Delivery Consumer：合法待发送任务消费（唯一允许触发 Provider 外呼的后台职责） ══

_DELIVERY_INTERVAL_SECONDS = 15.0
_delivery_lock = threading.Lock()
_delivery_stop = threading.Event()
_delivery_thread: threading.Thread | None = None
_delivery_status: dict[str, Any] = {
    "running": False,
    "lastRunAt": None,
    "lastSuccessAt": None,
    "lastError": None,
    "lastClaimed": 0,
}


def get_security_delivery_consumer_status() -> dict[str, Any]:
    with _delivery_lock:
        return dict(_delivery_status)


def run_security_delivery_consumer_tick(limit: int = 50) -> dict[str, Any]:
    """消费一次合法 queued 投递任务（有界批次；多 Worker CAS 认领安全）。

    职责边界：本函数是唯一允许触发真实 Provider 外呼的后台入口；
    Security Maintenance（run_security_maintenance_tick）保持零 Provider 调用。
    禁止自动重发：unknown / 已进入 Provider 调用结果不明（provider_called=true）/
    已接受投递 / 已消费挑战 / 已过期挑战 —— 由领取谓词与 cleanup 保守收敛共同保证。
    """
    from modules.security.sms_gateway import process_pending_recovery_tasks

    now_iso = datetime.now(UTC).isoformat()
    try:
        claimed = process_pending_recovery_tasks(limit=max(1, int(limit)))
        with _delivery_lock:
            _delivery_status["lastRunAt"] = now_iso
            _delivery_status["lastSuccessAt"] = now_iso
            _delivery_status["lastError"] = None
            _delivery_status["lastClaimed"] = claimed
        return {"ok": True, "claimed": claimed}
    except Exception as exc:
        logger.warning("Security delivery consumer tick failed: %s", type(exc).__name__)
        with _delivery_lock:
            _delivery_status["lastRunAt"] = now_iso
            _delivery_status["lastError"] = type(exc).__name__
        return {"ok": False, "claimed": 0, "error": type(exc).__name__}


def _delivery_loop(interval_seconds: float) -> None:
    while not _delivery_stop.wait(interval_seconds):
        run_security_delivery_consumer_tick()


def start_security_delivery_consumer(interval_seconds: float = _DELIVERY_INTERVAL_SECONDS) -> bool:
    """在应用生命周期内启动后台投递消费线程（独立于 Maintenance，幂等）。"""
    global _delivery_thread
    if os.getenv("PYTEST_CURRENT_TEST") or os.getenv("SECURITY_DELIVERY_CONSUMER_DISABLED") == "1":
        return False
    with _delivery_lock:
        if _delivery_thread is not None and _delivery_thread.is_alive():
            return False
        _delivery_stop.clear()
        _delivery_status["running"] = True
        _delivery_thread = threading.Thread(
            target=_delivery_loop,
            args=(max(5.0, float(interval_seconds)),),
            name="nanshan-security-delivery-consumer",
            daemon=True,
        )
        _delivery_thread.start()
        return True


def stop_security_delivery_consumer(timeout: float = 2.0) -> None:
    global _delivery_thread
    _delivery_stop.set()
    t = _delivery_thread
    if t is not None and t.is_alive():
        t.join(timeout=timeout)
    with _delivery_lock:
        _delivery_status["running"] = False
        _delivery_thread = None
