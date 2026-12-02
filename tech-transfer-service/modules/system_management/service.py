"""系统管理中心服务：聚合真实健康探针、Worker 诊断、版本矩阵与数据库迁移台账。

安全约束：
- 仅暴露脱敏运行状态与配置就绪布尔值，绝不返回密码、API_KEY、连接串、绝对路径或异常堆栈。
- 未启用的可选依赖（如未启用 Redis）标记为 disabled，不将平台整体误标为不可用。
- 无法获取的版本信息如实返回 "unreported"，禁止推测或硬编码。
"""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from typing import Any

from config import settings
from core.errors import not_found
from db import get_cursor
from modules.ops import health_diagnostics
from modules.security import schema_gate


def _iso_now() -> str:
    return datetime.now(UTC).isoformat()


def _probe_db_latency_and_extra() -> dict[str, Any]:
    """探测数据库延迟、AI 任务队列统计、最近失败原因与内容审核表可用性。"""
    t0 = time.perf_counter()
    info: dict[str, Any] = {
        "dbLatencyMs": None,
        "activeChatTasks": 0,
        "queuedChatTasks": 0,
        "lastChatFailureReason": None,
        "contentModerationReady": False,
        "recentEvents": [],
    }
    try:
        with get_cursor() as cur:
            cur.execute("SELECT 1")
            info["dbLatencyMs"] = round((time.perf_counter() - t0) * 1000, 1)

            try:
                cur.execute(
                    """SELECT count(*) FILTER (WHERE status = 'running') AS active_cnt,
                              count(*) FILTER (WHERE status = 'queued') AS queued_cnt
                       FROM ai_chat_turn
                       WHERE execution_mode = 'durable'"""
                )
                row = cur.fetchone() or {}
                info["activeChatTasks"] = int(row.get("active_cnt") or 0)
                info["queuedChatTasks"] = int(row.get("queued_cnt") or 0)

                cur.execute(
                    """SELECT error_code, error_message, updated_at
                       FROM ai_chat_turn
                       WHERE status IN ('failed', 'timeout')
                       ORDER BY updated_at DESC
                       LIMIT 1"""
                )
                fail_row = cur.fetchone()
                if fail_row:
                    code = fail_row.get("error_code") or "ERROR"
                    msg = (fail_row.get("error_message") or "")[:120]
                    info["lastChatFailureReason"] = f"{code}: {msg}" if msg else code
            except Exception:
                pass

            try:
                cur.execute("SELECT to_regclass('content_sensitive_word') AS w, to_regclass('content_report') AS r")
                mod_row = cur.fetchone() or {}
                info["contentModerationReady"] = bool(mod_row.get("w") and mod_row.get("r"))
            except Exception:
                pass

            try:
                cur.execute(
                    """SELECT id, actor_user_no, action, resource_type, resource_id, request_id, created_at
                       FROM audit_log
                       ORDER BY id DESC
                       LIMIT 15"""
                )
                for r in cur.fetchall() or []:
                    ts = r.get("created_at")
                    info["recentEvents"].append(
                        {
                            "id": r.get("id"),
                            "actorUserNo": r.get("actor_user_no") or "系统",
                            "action": r.get("action") or "",
                            "resourceType": r.get("resource_type") or "",
                            "resourceId": r.get("resource_id"),
                            "requestId": r.get("request_id") or "",
                            "createdAt": ts.isoformat() if hasattr(ts, "isoformat") else str(ts or ""),
                        }
                    )
            except Exception:
                pass
    except Exception:
        info["dbLatencyMs"] = None
    return info


def _probe_storage_writable() -> bool:
    try:
        media_root = settings.media_root_path
        media_root.mkdir(parents=True, exist_ok=True)
        probe = media_root / ".sys_health_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except Exception:
        return False


def _read_version_payload() -> dict[str, Any]:
    actual = schema_gate.read_actual_schema_version()
    compatible = False
    if actual:
        try:
            compatible = int(actual) >= int(schema_gate.REQUIRED_APPLICATION_SCHEMA_VERSION)
        except ValueError:
            compatible = False
    else:
        try:
            sec_ok = bool(schema_gate.check_required_security_schema().get("ok"))
            app_ok = bool(schema_gate.check_required_application_schema().get("ok"))
            compatible = sec_ok and app_ok
        except Exception:
            compatible = False

    commit = os.getenv("BUILD_COMMIT", "").strip() or os.getenv("GIT_COMMIT", "").strip() or "unreported"
    build_time = os.getenv("BUILD_TIME", "").strip() or "unreported"
    return {
        "backend": {
            "version": settings.APP_VERSION,
            "commit": commit,
            "buildTime": build_time,
        },
        "aiAgent": os.getenv("AI_AGENT_VERSION", "").strip() or "unreported",
        "chatWorker": os.getenv("AI_CHAT_WORKER_VERSION", "").strip() or "unreported",
        "evalWorker": os.getenv("AI_EVAL_WORKER_VERSION", "").strip() or "unreported",
        "adminWeb": os.getenv("ADMIN_WEB_VERSION", "").strip() or "unreported",
        "h5": os.getenv("H5_VERSION", "").strip() or "unreported",
        "miniapp": os.getenv("MINIAPP_VERSION", "").strip() or "unreported",
        "requiredSchemaVersion": schema_gate.REQUIRED_APPLICATION_SCHEMA_VERSION,
        "actualSchemaVersion": actual if actual else "unverified",
        "schemaCompatible": compatible,
        "buildTime": build_time,
    }


def _build_services_list(force_refresh: bool = False) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    checked_at = _iso_now()
    diag = health_diagnostics.collect_ai_chat_health_cached(force_refresh=force_refresh)
    extra = _probe_db_latency_and_extra()
    storage_ok = _probe_storage_writable()

    from modules.security.maintenance import (
        get_security_delivery_consumer_status,
        get_security_maintenance_status,
    )

    delivery = get_security_delivery_consumer_status() or {}
    maintenance = get_security_maintenance_status() or {}

    ai_url = str(getattr(settings, "AI_CHAT_STREAM_URL", "") or "").strip()
    redis_ready = diag.get("redisReady")
    db_ready = bool(diag.get("databaseReady"))
    schema_ok = bool(diag.get("schemaCompatible"))
    agent_ok = bool(diag.get("agentReachable"))
    model_ok = bool(diag.get("agentModelConfigured"))
    proto_ok = bool(diag.get("agentProtocolCompatible"))
    chat_alive = bool(diag.get("chatWorkerAlive"))
    chat_fresh = bool(diag.get("chatWorkerHeartbeatFresh"))
    eval_alive = diag.get("evaluationWorkerAlive") or "unknown"
    delivery_alive = bool(diag.get("securityDeliveryConsumerAlive"))

    # 1. Tech Transfer API
    api_status = "healthy" if (db_ready and schema_ok) else "degraded"
    api_reason = None if (db_ready and schema_ok) else "核心数据库或 Schema 未就绪"

    # 2. PostgreSQL
    pg_status = "healthy" if (db_ready and schema_ok) else ("degraded" if db_ready else "unavailable")
    pg_reason = None if pg_status == "healthy" else ("Schema 版本不兼容" if db_ready else "数据库连接失败")

    # 3. Redis
    if redis_ready is None:
        redis_status = "disabled"
        redis_reason = "未启用（当前使用进程内降级路径）"
    elif redis_ready:
        redis_status = "healthy"
        redis_reason = None
    else:
        redis_status = "unavailable"
        redis_reason = "Redis 连通性探测失败"

    # 4. AI Agent
    if not ai_url:
        agent_status = "not_configured"
        agent_reason = "未配置 AI Agent 服务地址"
    elif agent_ok and model_ok and proto_ok:
        agent_status = "healthy"
        agent_reason = None
    elif agent_ok:
        agent_status = "degraded"
        agent_reason = "模型未配置或内部协议不兼容" if not model_ok else "内部协议版本不匹配"
    else:
        agent_status = "unavailable"
        agent_reason = "AI Agent 服务不可达"

    # 5. AI Chat Worker
    if not ai_url:
        cw_status = "not_configured"
        cw_reason = "依赖的 AI Agent 未配置"
    elif chat_alive and chat_fresh and agent_ok and model_ok and proto_ok:
        cw_status = "healthy"
        cw_reason = None
    elif chat_alive:
        cw_status = "degraded"
        cw_reason = "心跳陈旧或上游 Agent/模型未就绪"
    else:
        cw_status = "unavailable"
        cw_reason = extra.get("lastChatFailureReason") or "未检测到有效 Worker 心跳"

    # 6. AI Evaluation Worker
    if eval_alive == "alive":
        ew_status = "healthy"
        ew_reason = None
    elif eval_alive == "stale":
        ew_status = "degraded"
        ew_reason = "评测任务队列积压且近期无消费活动"
    else:
        ew_status = "unknown"
        ew_reason = "暂无近期评测任务心跳证据"

    # 7. Security Delivery
    if delivery_alive:
        sd_status = "healthy"
        sd_reason = None
    elif delivery.get("running"):
        sd_status = "degraded"
        sd_reason = "投递消费线程长时间未上报完成"
    else:
        sd_status = "unavailable"
        sd_reason = "安全投递消费线程未运行"

    # 8. Security Maintenance
    maint_running = bool(maintenance.get("running"))
    maint_err = maintenance.get("lastError")
    if maint_running and not maint_err:
        sm_status = "healthy"
        sm_reason = None
    elif maint_running:
        sm_status = "degraded"
        sm_reason = str(maint_err)[:120]
    else:
        sm_status = "unavailable"
        sm_reason = "安全维护线程未运行"

    # 9. File Storage
    fs_status = "healthy" if storage_ok else "unavailable"
    fs_reason = None if storage_ok else "媒体目录写入探测失败"

    # 10. Content Moderation
    cm_ready = bool(extra.get("contentModerationReady"))
    cm_status = "healthy" if (db_ready and cm_ready) else ("degraded" if db_ready else "unavailable")
    cm_reason = None if cm_status == "healthy" else "内容治理数据表未就绪"

    services = [
        {
            "id": "api",
            "name": "Tech Transfer API",
            "type": "核心服务",
            "status": api_status,
            "lastCheckedAt": checked_at,
            "latencyMs": extra.get("dbLatencyMs"),
            "reason": api_reason,
            "details": {
                "apiAlive": True,
                "businessReady": bool((diag.get("readiness") or {}).get("businessReady")),
                "appVersion": settings.APP_VERSION,
            },
        },
        {
            "id": "postgres",
            "name": "PostgreSQL",
            "type": "数据库",
            "status": pg_status,
            "lastCheckedAt": checked_at,
            "latencyMs": extra.get("dbLatencyMs"),
            "reason": pg_reason,
            "details": {
                "databaseReady": db_ready,
                "schemaCompatible": schema_ok,
                "requiredSchemaVersion": schema_gate.REQUIRED_APPLICATION_SCHEMA_VERSION,
            },
        },
        {
            "id": "redis",
            "name": "Redis",
            "type": "基础设施",
            "status": redis_status,
            "lastCheckedAt": checked_at,
            "latencyMs": None,
            "reason": redis_reason,
            "details": {"enabled": bool(getattr(settings, "REDIS_ENABLED", False)), "redisReady": redis_ready},
        },
        {
            "id": "ai_agent",
            "name": "AI Agent",
            "type": "AI 服务",
            "status": agent_status,
            "lastCheckedAt": checked_at,
            "latencyMs": None,
            "reason": agent_reason,
            "details": {
                "configured": bool(ai_url),
                "reachable": agent_ok,
                "modelConfigured": diag.get("agentModelConfigured"),
                "protocolCompatible": diag.get("agentProtocolCompatible"),
            },
        },
        {
            "id": "ai_chat_worker",
            "name": "AI Chat Worker",
            "type": "执行器",
            "status": cw_status,
            "lastCheckedAt": checked_at,
            "latencyMs": None,
            "reason": cw_reason,
            "details": {
                "configReady": bool(ai_url),
                "databaseReady": db_ready,
                "agentReachable": agent_ok,
                "protocolCompatible": diag.get("agentProtocolCompatible"),
                "modelConfigured": diag.get("agentModelConfigured"),
                "workerAlive": chat_alive,
                "heartbeatFresh": chat_fresh,
                "capacity": diag.get("chatWorkerCapacity"),
                "activeTasks": extra.get("activeChatTasks"),
                "queuedTasks": extra.get("queuedChatTasks"),
                "oldestQueuedTaskAgeSeconds": diag.get("oldestQueuedTaskAgeSeconds"),
                "oldestRunningTaskAgeSeconds": diag.get("oldestRunningTaskAgeSeconds"),
                "executionSlotsAvailable": diag.get("executionSlotsAvailable"),
                "lastFailureReason": extra.get("lastChatFailureReason"),
                "checkedAt": checked_at,
            },
        },
        {
            "id": "ai_eval_worker",
            "name": "AI Evaluation Worker",
            "type": "执行器",
            "status": ew_status,
            "lastCheckedAt": checked_at,
            "latencyMs": None,
            "reason": ew_reason,
            "details": {"evaluationWorkerAlive": eval_alive},
        },
        {
            "id": "security_delivery",
            "name": "Security Delivery",
            "type": "安全服务",
            "status": sd_status,
            "lastCheckedAt": delivery.get("lastRunAt") or checked_at,
            "latencyMs": None,
            "reason": sd_reason,
            "details": {
                "running": bool(delivery.get("running")),
                "lastRunAt": delivery.get("lastRunAt"),
                "alive": delivery_alive,
            },
        },
        {
            "id": "security_maintenance",
            "name": "Security Maintenance",
            "type": "维护服务",
            "status": sm_status,
            "lastCheckedAt": maintenance.get("lastSuccessAt") or checked_at,
            "latencyMs": None,
            "reason": sm_reason,
            "details": {
                "running": maint_running,
                "lastSuccessAt": maintenance.get("lastSuccessAt"),
            },
        },
        {
            "id": "file_storage",
            "name": "文件存储",
            "type": "存储服务",
            "status": fs_status,
            "lastCheckedAt": checked_at,
            "latencyMs": None,
            "reason": fs_reason,
            "details": {"writable": storage_ok},
        },
        {
            "id": "content_moderation",
            "name": "内容审核",
            "type": "治理能力",
            "status": cm_status,
            "lastCheckedAt": checked_at,
            "latencyMs": None,
            "reason": cm_reason,
            "details": {"tablesReady": cm_ready},
        },
    ]
    return services, diag, extra


def get_system_overview(force_refresh: bool = False) -> dict[str, Any]:
    services, diag, extra = _build_services_list(force_refresh=force_refresh)
    versions = _read_version_payload()

    healthy_count = sum(1 for s in services if s["status"] == "healthy")
    issue_count = sum(1 for s in services if s["status"] in ("unavailable", "degraded"))
    enabled_count = sum(1 for s in services if s["status"] not in ("disabled", "not_configured"))

    business_ready = bool((diag.get("readiness") or {}).get("businessReady"))
    if not business_ready:
        platform_status = "unavailable"
    elif issue_count > 0:
        platform_status = "degraded"
    else:
        platform_status = "healthy"

    return {
        "checkedAt": _iso_now(),
        "platformStatus": platform_status,
        "readyServices": healthy_count,
        "enabledServices": enabled_count,
        "totalServices": len(services),
        "issueCount": issue_count,
        "version": versions["backend"]["version"],
        "schemaVersion": versions["actualSchemaVersion"],
        "schemaCompatible": versions["schemaCompatible"],
        "readiness": diag.get("readiness") or {},
        "services": services,
        "recentEvents": extra.get("recentEvents") or [],
    }


def list_system_services() -> dict[str, Any]:
    services, _, _ = _build_services_list()
    return {"checkedAt": _iso_now(), "list": services, "total": len(services)}


def get_system_service_detail(service_id: str) -> dict[str, Any]:
    services, _, _ = _build_services_list()
    target = next((s for s in services if s["id"] == service_id), None)
    if not target:
        raise not_found("未找到指定服务")
    return target


def get_system_versions() -> dict[str, Any]:
    return _read_version_payload()


def list_system_migrations() -> dict[str, Any]:
    try:
        with get_cursor() as cur:
            cur.execute("SELECT to_regclass('public.schema_migrations') AS rel")
            rel = cur.fetchone() or {}
            if not rel.get("rel"):
                return {"available": False, "items": [], "total": 0}
            cur.execute(
                """SELECT version, name, ok, applied_at, checksum
                   FROM public.schema_migrations
                   ORDER BY version DESC, applied_at DESC"""
            )
            items = []
            for r in cur.fetchall() or []:
                ts = r.get("applied_at")
                items.append(
                    {
                        "version": r.get("version") or "",
                        "name": r.get("name") or "",
                        "status": "ok" if r.get("ok") else "failed",
                        "ok": bool(r.get("ok")),
                        "appliedAt": ts.isoformat() if hasattr(ts, "isoformat") else str(ts or ""),
                        "checksum": str(r.get("checksum") or "")[:12],
                    }
                )
            return {"available": True, "items": items, "total": len(items)}
    except Exception:
        return {"available": False, "items": [], "total": 0}
