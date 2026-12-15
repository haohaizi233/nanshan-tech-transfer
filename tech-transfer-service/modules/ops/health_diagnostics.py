"""AI Chat 专项健康诊断（Phase R7.3）。

输出任务书要求的 16 项诊断清单，并按层级区分就绪状态：
整体服务存活 / 普通业务就绪 / AI 对话就绪 / AI 评价就绪 / 安全投递就绪。

诚实性约束（禁令 #10：禁止伪造 Worker 健康状态）：
- Chat Worker 以 ai_chat_worker 心跳为唯一证据，无证据一律 not alive；
- 托管评估使用持有生效版本的 Eval Worker 心跳；兼容模式从评估任务时间线推断存活；
- 非核心依赖（Agent / Redis / 评测 Worker）故障只降级所属就绪层级，
  不得拖垮普通业务就绪（businessReady 仅依赖 DB + Schema）。
"""

from __future__ import annotations

import contextlib
import json
import logging
import threading
import time
import urllib.request
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger("nanshan.ops.health_diagnostics")

# Agent 内部协议版本（与 nanshan-ai-agent /internal/ai/ready 的 schemaVersion 对齐）
EXPECTED_AGENT_PROTOCOL_VERSION = 1

# 评测 Worker 证据窗口：该时长内存在任务时间线活动 → 视为存活
EVAL_ACTIVITY_FRESH_SECONDS = 60.0
# 排队积压超过该时长且无任何活动 → Worker 未消费（stale）
EVAL_BACKLOG_STALE_SECONDS = 120.0
# Security Delivery Consumer 心跳窗口（tick 周期 15s，留足抖动余量）
DELIVERY_ALIVE_WINDOW_SECONDS = 120.0


def _field(row: Any, key: str, idx: int, default: Any = None) -> Any:
    if row is None:
        return default
    val = row.get(key, default) if isinstance(row, dict) else (row[idx] if len(row) > idx else default)
    return default if val is None else val


def _as_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _default_agent_probe() -> dict[str, Any]:
    """探测 AI Agent /internal/ai/ready（服务间密钥），输出可达性/模型配置/协议兼容性。

    异常仅记录异常类型，绝不外泄 URL/密钥等内部信息。
    """
    from config import settings

    url = str(getattr(settings, "AI_CHAT_STREAM_URL", "") or "").strip()
    if not url:
        return {"reachable": False, "modelConfigured": None, "protocolCompatible": None, "error": "unconfigured"}
    parsed = urlparse(url)
    ready_url = f"{parsed.scheme}://{parsed.netloc}/internal/ai/ready"
    try:
        req = urllib.request.Request(
            ready_url, headers={"X-AI-Service-Key": str(getattr(settings, "AI_INTERNAL_SERVICE_KEY", "") or "")}
        )
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            payload = json.loads(resp.read(4096) or b"{}")
        return {
            "reachable": resp.status == 200,
            "modelConfigured": bool(payload.get("modelConfigured")),
            "protocolCompatible": payload.get("schemaVersion") == EXPECTED_AGENT_PROTOCOL_VERSION,
            "error": None,
        }
    except Exception as exc:
        return {"reachable": False, "modelConfigured": None, "protocolCompatible": None, "error": type(exc).__name__}


def _default_redis_probe() -> bool | None:
    """Redis 就绪探测：未启用返回 None（跳过），启用后 ping 失败返回 False。"""
    from config import settings

    if not getattr(settings, "REDIS_ENABLED", False):
        return None
    try:
        import redis as redis_lib

        client = redis_lib.Redis.from_url(
            settings.REDIS_URL, protocol=2, decode_responses=True, socket_connect_timeout=1.0
        )
        return bool(client.ping())
    except Exception:
        return False


def _collect_db_state(cur: Any, heartbeat_fresh_seconds: float, slot_limit: int) -> dict[str, Any]:
    from config import settings

    # ── Chat Worker：心跳是唯一存活证据 ──
    cur.execute(
        """SELECT count(*) FILTER (WHERE heartbeat_at > clock_timestamp() - %s * interval '1 second') AS fresh_workers,
                  count(*) FILTER (WHERE heartbeat_at <= clock_timestamp() - %s * interval '1 second') AS stale_workers,
                  count(*) AS total_workers,
                  COALESCE(sum(capacity) FILTER (WHERE heartbeat_at > clock_timestamp() - %s * interval '1 second'), 0) AS fresh_capacity
           FROM ai_chat_worker""",
        (heartbeat_fresh_seconds, heartbeat_fresh_seconds, heartbeat_fresh_seconds),
    )
    worker = cur.fetchone()
    fresh_workers = int(_field(worker, "fresh_workers", 0, 0))
    total_workers = int(_field(worker, "total_workers", 1, 0))
    stale_workers = int(_field(worker, "stale_workers", 2, 0))

    # ── 执行槽位：空闲或租约过期均可回收 ──
    cur.execute(
        """SELECT count(*) FILTER (WHERE slot_id <= %s) AS total_slots,
                  count(*) FILTER (WHERE slot_id <= %s
                                   AND (execution_id IS NULL OR lease_until IS NULL
                                        OR lease_until < clock_timestamp())) AS free_slots
           FROM ai_chat_execution_slot""",
        (slot_limit, slot_limit),
    )
    slots = cur.fetchone()
    free_slots = int(_field(slots, "free_slots", 1, 0))

    # ── 任务队列龄 + 评测 Worker 时间线证据 ──
    cur.execute(
        """SELECT EXTRACT(EPOCH FROM (clock_timestamp() - min(created_at) FILTER (WHERE status = 'queued'))) AS oldest_queued_age,
                  EXTRACT(EPOCH FROM (clock_timestamp() - min(started_at) FILTER (WHERE status = 'running'))) AS oldest_running_age,
                  count(*) AS total_tasks,
                  count(*) FILTER (WHERE status = 'queued') AS queued_count,
                  max(GREATEST(updated_at, COALESCE(started_at, updated_at), COALESCE(finished_at, updated_at))) AS last_activity
           FROM ai_task WHERE task_type = 'evaluation'"""
    )
    tasks = cur.fetchone()
    total_tasks = int(_field(tasks, "total_tasks", 2, 0))
    queued_count = int(_field(tasks, "queued_count", 3, 0))
    oldest_queued_age = _as_float(_field(tasks, "oldest_queued_age", 0))
    oldest_running_age = _as_float(_field(tasks, "oldest_running_age", 1))
    last_activity = _field(tasks, "last_activity", 4)

    if total_tasks == 0:
        eval_worker_alive = "unknown"  # 无任何证据，禁止虚报
    elif last_activity is not None:
        from datetime import UTC, datetime

        now = datetime.now(UTC)
        ts = last_activity if last_activity.tzinfo else last_activity.replace(tzinfo=UTC)
        age = (now - ts).total_seconds()
        if age <= EVAL_ACTIVITY_FRESH_SECONDS:
            eval_worker_alive = "alive"
        elif queued_count > 0 and (oldest_queued_age or 0) > EVAL_BACKLOG_STALE_SECONDS:
            eval_worker_alive = "stale"  # 积压老化且无活动：Worker 未消费
        else:
            eval_worker_alive = "unknown"
    else:
        eval_worker_alive = "unknown"

    if settings.AI_RUNTIME_ENABLED:
        cur.execute(
            """SELECT EXISTS (
                   SELECT 1
                   FROM ai_runtime_instance instance
                   JOIN ai_runtime_configuration config ON config.active_version = instance.applied_version
                   WHERE config.singleton AND instance.role = 'eval-worker'
                     AND instance.last_error IS NULL
                     AND instance.heartbeat_at >= now() - interval '10 seconds'
               ) AS managed_eval_ready"""
        )
        eval_worker_alive = "alive" if _field(cur.fetchone(), "managed_eval_ready", 0, False) else "unknown"

    return {
        "chatWorkerAlive": fresh_workers > 0,
        "chatWorkerHeartbeatFresh": total_workers > 0 and stale_workers == 0,
        "chatWorkerCapacity": int(_field(worker, "fresh_capacity", 3, 0)),
        "evaluationWorkerAlive": eval_worker_alive,
        "executionSlotsAvailable": free_slots,
        "oldestQueuedTaskAgeSeconds": oldest_queued_age,
        "oldestRunningTaskAgeSeconds": oldest_running_age,
    }


def collect_ai_chat_health(
    *,
    cursor_factory: Callable | None = None,
    agent_probe: Callable[[], dict[str, Any]] | None = None,
    redis_probe: Callable[[], bool | None] | None = None,
    provider_configured: Callable[[], bool] | None = None,
    delivery_status_fn: Callable[[], dict[str, Any]] | None = None,
    maintenance_status_fn: Callable[[], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """采集 AI Chat 专项健康诊断（16 项清单 + 5 级就绪）。"""
    from config import settings

    agent_probe = agent_probe or _default_agent_probe
    redis_probe = redis_probe or _default_redis_probe
    if provider_configured is None:
        from modules.ai import provider

        provider_configured = provider.configured
    if delivery_status_fn is None:
        from modules.security.maintenance import get_security_delivery_consumer_status

        delivery_status_fn = get_security_delivery_consumer_status
    if maintenance_status_fn is None:
        from modules.security.maintenance import get_security_maintenance_status

        maintenance_status_fn = get_security_maintenance_status

    # ── 数据库 + Schema（普通业务核心） ──
    database_ready = False
    schema_compatible = False
    db_state: dict[str, Any] = {
        "chatWorkerAlive": False,
        "chatWorkerHeartbeatFresh": False,
        "chatWorkerCapacity": 0,
        "evaluationWorkerAlive": "unknown",
        "executionSlotsAvailable": 0,
        "oldestQueuedTaskAgeSeconds": None,
        "oldestRunningTaskAgeSeconds": None,
    }
    if cursor_factory is None:
        from db import get_cursor

        cursor_factory = get_cursor
    try:
        with cursor_factory() as cur:
            conn = getattr(cur, "connection", None)
            try:
                cur.execute("SELECT 1")
                database_ready = True
                db_state = _collect_db_state(
                    cur,
                    heartbeat_fresh_seconds=max(getattr(settings, "AI_CHAT_REAP_SECONDS", 5) * 3, 15),
                    slot_limit=int(getattr(settings, "AI_CHAT_GLOBAL_SLOTS", 4)),
                )
                from modules.security.schema_gate import (
                    check_required_application_schema,
                    check_required_security_schema,
                )

                sec_gate = check_required_security_schema(cur)
                app_gate = check_required_application_schema(cur)
                schema_compatible = bool(sec_gate["ok"] and app_gate["ok"])
            except Exception:
                if conn is not None:
                    with contextlib.suppress(Exception):
                        conn.rollback()
                raise
    except Exception as exc:
        logger.warning("health diagnostics db probe failed: %s", type(exc).__name__)

    # ── 非核心依赖（独立探测，故障只降级所属层级） ──
    try:
        agent = agent_probe() or {}
    except Exception as exc:
        agent = {"reachable": False, "modelConfigured": None, "protocolCompatible": None, "error": type(exc).__name__}
    try:
        redis_ready = redis_probe()
    except Exception:
        redis_ready = False
    try:
        provider_ok = bool(provider_configured())
    except Exception:
        provider_ok = False

    try:
        delivery = delivery_status_fn() or {}
        delivery_alive = bool(delivery.get("running")) and _within_window(
            delivery.get("lastRunAt"), DELIVERY_ALIVE_WINDOW_SECONDS
        )
    except Exception:
        delivery = {}
        delivery_alive = False
    try:
        maintenance = maintenance_status_fn() or {}
    except Exception:
        maintenance = {}
    maintenance_ok = bool(maintenance.get("running")) and not maintenance.get("lastError")

    # ── 五级就绪：层级隔离，非核心依赖故障不得拖垮普通业务 ──
    service_alive = True
    business_ready = database_ready and schema_compatible
    ai_chat_ready = (
        business_ready
        and redis_ready is not False  # 未启用（None）走进程内降级路径，不算阻断
        and bool(agent.get("reachable"))
        and bool(agent.get("protocolCompatible"))
        and bool(agent.get("modelConfigured"))
        and bool(db_state["chatWorkerAlive"])
        and bool(db_state["chatWorkerHeartbeatFresh"])
    )
    ai_eval_ready = business_ready and provider_ok and db_state["evaluationWorkerAlive"] == "alive"
    security_delivery_ready = business_ready and delivery_alive and maintenance_ok

    return {
        "apiAlive": True,
        "databaseReady": database_ready,
        "schemaCompatible": schema_compatible,
        "redisReady": redis_ready,
        "agentReachable": agent.get("reachable"),
        "agentModelConfigured": agent.get("modelConfigured"),
        "agentProtocolCompatible": agent.get("protocolCompatible"),
        "chatWorkerAlive": db_state["chatWorkerAlive"],
        "chatWorkerHeartbeatFresh": db_state["chatWorkerHeartbeatFresh"],
        "chatWorkerCapacity": db_state["chatWorkerCapacity"],
        "evaluationWorkerAlive": db_state["evaluationWorkerAlive"],
        "executionSlotsAvailable": db_state["executionSlotsAvailable"],
        "oldestQueuedTaskAgeSeconds": db_state["oldestQueuedTaskAgeSeconds"],
        "oldestRunningTaskAgeSeconds": db_state["oldestRunningTaskAgeSeconds"],
        "securityDeliveryConsumerAlive": delivery_alive,
        "securityMaintenanceLastSuccess": maintenance.get("lastSuccessAt"),
        "readiness": {
            "serviceAlive": service_alive,
            "businessReady": business_ready,
            "aiChatReady": ai_chat_ready,
            "aiEvalReady": ai_eval_ready,
            "securityDeliveryReady": security_delivery_ready,
        },
    }


_HEALTH_CACHE_LOCK = threading.Lock()
_HEALTH_CACHE_AT = 0.0
_HEALTH_CACHE_DATA: dict[str, Any] | None = None
_HEALTH_CACHE_FN: Any = None


def collect_ai_chat_health_cached(force_refresh: bool = False, ttl_seconds: float = 5.0) -> dict[str, Any]:
    """带短 TTL 缓存的 AI Chat 健康诊断，避免并发或高频切换页面时重复探测。"""
    global _HEALTH_CACHE_AT, _HEALTH_CACHE_DATA, _HEALTH_CACHE_FN

    now = time.monotonic()
    current_fn = collect_ai_chat_health
    with _HEALTH_CACHE_LOCK:
        if (
            not force_refresh
            and _HEALTH_CACHE_DATA is not None
            and _HEALTH_CACHE_FN is current_fn
            and (now - _HEALTH_CACHE_AT) < ttl_seconds
        ):
            return _HEALTH_CACHE_DATA

    fresh = current_fn()
    with _HEALTH_CACHE_LOCK:
        _HEALTH_CACHE_DATA = fresh
        _HEALTH_CACHE_AT = time.monotonic()
        _HEALTH_CACHE_FN = current_fn
    return fresh


def _within_window(iso_ts: Any, window_seconds: float) -> bool:
    """ISO 时间戳是否在窗口内；None 表示刚启动未出首 tick，视为在窗口内。"""
    if iso_ts is None:
        return True
    try:
        from datetime import UTC, datetime

        ts = datetime.fromisoformat(str(iso_ts))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        return (datetime.now(UTC) - ts).total_seconds() <= window_seconds
    except Exception:
        return False
