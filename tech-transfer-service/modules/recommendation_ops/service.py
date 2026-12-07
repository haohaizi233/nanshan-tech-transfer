"""AI 推荐运营中心服务（Phase P4 Batch A）。

诚实性 & 隐私约束：
- 分母为 0 或尚未采集的指标一律返回 None（前端展示「暂无数据」），绝不伪造 0% / 100%。
- 列表与详情对用户原始需求文本做脱敏与摘要截断，不透传明文联系方式/凭据。
- 旧版未采集执行阶段轨迹的记录，明确标注 stageTraceStatus="uncollected"。
"""

from __future__ import annotations

import json
import logging
import math
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from config import settings
from core.errors import conflict, not_found
from core.response import get_request_id
from db import get_cursor
from modules.ai.privacy_sanitize import sanitize_cards, sanitize_text
from modules.analytics.service import get_operational_metrics
from modules.ops import health_diagnostics

logger = logging.getLogger(__name__)


def _clamp_days(raw_days: Any) -> int:
    try:
        val = int(raw_days or 7)
    except (TypeError, ValueError):
        val = 7
    return max(1, min(90, val))


def _safe_rate(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def _parse_cards(raw_cards: Any) -> list[dict[str, Any]]:
    if raw_cards is None:
        return []
    if isinstance(raw_cards, str):
        try:
            raw_cards = json.loads(raw_cards)
        except Exception:
            return []
    if not isinstance(raw_cards, list):
        return []
    return sanitize_cards(raw_cards) or []


def _summarize_query(raw_text: str | None, max_len: int = 120) -> str:
    cleaned = sanitize_text(raw_text or "").replace("\n", " ").strip()
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 1] + "…"


def _normalize_status(raw_status: str | None, result_count: int) -> str:
    s = (raw_status or "").strip().lower()
    if s in ("queued", "pending"):
        return "queued"
    if s == "running":
        return "running"
    if s in ("completed", "done", "succeeded", "success"):
        return "completed" if result_count > 0 else "no_results"
    if s in ("failed", "error"):
        return "failed"
    if s == "timeout":
        return "timeout"
    return s or "unknown"


def _compute_p95(values_ms: list[float]) -> float | None:
    if not values_ms:
        return None
    sorted_vals = sorted(values_ms)
    idx = min(len(sorted_vals) - 1, max(0, math.ceil(len(sorted_vals) * 0.95) - 1))
    return round(sorted_vals[idx], 1)


def _business_tz() -> ZoneInfo:
    try:
        return ZoneInfo(settings.BUSINESS_TIMEZONE)
    except Exception:
        return ZoneInfo("Asia/Shanghai")


def _to_business_day_key(dt: Any, tz: ZoneInfo) -> str:
    if not hasattr(dt, "strftime"):
        return ""
    if getattr(dt, "tzinfo", None) is not None:
        return dt.astimezone(tz).strftime("%Y-%m-%d")
    return dt.replace(tzinfo=UTC).astimezone(tz).strftime("%Y-%m-%d")


def _check_overview_consistency(
    request_count: int,
    completed_count: int,
    with_results_count: int,
    failed_count: int,
) -> str:
    if (
        request_count < completed_count
        or completed_count < with_results_count
        or request_count < failed_count
        or (completed_count + failed_count) > request_count
    ):
        logger.warning(
            "AI overview count invariant violated: request=%s completed=%s with_results=%s failed=%s request_id=%s",
            request_count,
            completed_count,
            with_results_count,
            failed_count,
            get_request_id(),
        )
        return "inconsistent"
    return "consistent"


def get_ai_overview(days: Any = 7) -> dict[str, Any]:
    window_days = _clamp_days(days)
    tz = _business_tz()
    tz_name = getattr(tz, "key", None) or settings.BUSINESS_TIMEZONE
    now_utc = datetime.now(UTC)
    now_local = now_utc.astimezone(tz)
    today = now_local.date()
    start_date = today - timedelta(days=window_days - 1)
    window_start_utc = datetime.combine(start_date, datetime.min.time(), tzinfo=tz).astimezone(UTC)

    labels = [(start_date + timedelta(days=i)).strftime("%m-%d") for i in range(window_days)]
    date_keys = [(start_date + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(window_days)]
    daily_requests = dict.fromkeys(date_keys, 0)
    daily_completed = dict.fromkeys(date_keys, 0)
    daily_with_results = dict.fromkeys(date_keys, 0)
    daily_failed = dict.fromkeys(date_keys, 0)

    request_count = 0
    completed_count = 0
    with_results_count = 0
    failed_count = 0
    latencies_ms: list[float] = []
    avg_latency: float | None = None
    p95_latency: float | None = None

    core_ok = False
    unavailable_reason: str | None = None
    degraded_components: list[str] = []
    req_id = get_request_id()

    try:
        with get_cursor() as cur:
            cur.execute("SELECT to_regclass('ai_chat_turn') AS rel")
            rel = cur.fetchone() or {}
            if not rel.get("rel"):
                unavailable_reason = "table_missing"
                logger.warning("AI overview table ai_chat_turn missing request_id=%s", req_id)
            else:
                cur.execute(
                    """SELECT to_char(created_at AT TIME ZONE %s, 'YYYY-MM-DD') AS day_key,
                              LOWER(TRIM(COALESCE(status, ''))) AS raw_status,
                              CASE
                                  WHEN jsonb_typeof(cards) = 'array' AND jsonb_array_length(cards) > 0 THEN 1
                                  ELSE 0
                              END AS has_results,
                              COUNT(*) AS cnt
                       FROM ai_chat_turn
                       WHERE created_at >= %s
                       GROUP BY 1, 2, 3""",
                    (tz_name, window_start_utc),
                )
                rows = cur.fetchall() or []
                used_sql_agg = bool(rows) and ("cnt" in rows[0])

                if used_sql_agg:
                    for r in rows:
                        cnt = int(r.get("cnt") or 0)
                        if cnt <= 0:
                            continue
                        has_res = int(r.get("has_results") or 0)
                        norm = _normalize_status(r.get("raw_status"), has_res)
                        day_key = str(r.get("day_key") or "")

                        request_count += cnt
                        if day_key in daily_requests:
                            daily_requests[day_key] += cnt

                        if norm in ("completed", "no_results"):
                            completed_count += cnt
                            if day_key in daily_completed:
                                daily_completed[day_key] += cnt
                            if has_res > 0:
                                with_results_count += cnt
                                if day_key in daily_with_results:
                                    daily_with_results[day_key] += cnt
                        elif norm in ("failed", "timeout"):
                            failed_count += cnt
                            if day_key in daily_failed:
                                daily_failed[day_key] += cnt

                    cur.execute(
                        """SELECT
                               ROUND(AVG(delta_ms) FILTER (WHERE delta_ms > 0)::numeric, 1) AS avg_latency_ms,
                               ROUND((percentile_disc(0.95) WITHIN GROUP (ORDER BY delta_ms)
                                   FILTER (WHERE delta_ms > 0))::numeric, 1) AS p95_latency_ms
                           FROM (
                               SELECT GREATEST(0.0, EXTRACT(EPOCH FROM (updated_at - created_at)) * 1000.0) AS delta_ms
                               FROM ai_chat_turn
                               WHERE created_at >= %s
                                 AND LOWER(TRIM(COALESCE(status, ''))) IN ('completed', 'done', 'succeeded', 'success')
                                 AND updated_at IS NOT NULL
                           ) sub""",
                        (window_start_utc,),
                    )
                    lat_row = cur.fetchone() or {}
                    if lat_row.get("avg_latency_ms") is not None:
                        avg_latency = float(lat_row["avg_latency_ms"])
                    if lat_row.get("p95_latency_ms") is not None:
                        p95_latency = float(lat_row["p95_latency_ms"])
                else:
                    for r in rows:
                        request_count += 1
                        cards = _parse_cards(r.get("cards"))
                        res_cnt = len(cards)
                        norm = _normalize_status(r.get("status"), res_cnt)
                        created = r.get("created_at")
                        updated = r.get("updated_at")
                        day_key = _to_business_day_key(created, tz)

                        if day_key in daily_requests:
                            daily_requests[day_key] += 1

                        if norm in ("completed", "no_results"):
                            completed_count += 1
                            if day_key in daily_completed:
                                daily_completed[day_key] += 1
                            if res_cnt > 0:
                                with_results_count += 1
                                if day_key in daily_with_results:
                                    daily_with_results[day_key] += 1
                        elif norm in ("failed", "timeout"):
                            failed_count += 1
                            if day_key in daily_failed:
                                daily_failed[day_key] += 1

                        if (
                            hasattr(created, "timestamp")
                            and hasattr(updated, "timestamp")
                            and norm in ("completed", "no_results")
                        ):
                            delta_ms = max(0.0, (updated - created).total_seconds() * 1000.0)
                            if delta_ms > 0:
                                latencies_ms.append(delta_ms)

                    avg_latency = round(sum(latencies_ms) / len(latencies_ms), 1) if latencies_ms else None
                    p95_latency = _compute_p95(latencies_ms)

                core_ok = True
    except Exception:
        unavailable_reason = "query_failed"
        logger.exception("AI overview core query failed request_id=%s window_days=%s", req_id, window_days)

    try:
        op_metrics = get_operational_metrics(window_days)
    except Exception:
        op_metrics = {}
        degraded_components.append("operational_metrics")
        logger.exception("AI overview operational metrics query failed request_id=%s", req_id)

    try:
        runtime = health_diagnostics.collect_ai_chat_health_cached()
    except Exception:
        runtime = {}
        degraded_components.append("runtime_health")
        logger.exception("AI overview runtime health probe failed request_id=%s", req_id)

    if not core_ok:
        data_status = "unavailable"
        updated_at: str | None = None
        data_quality = "unavailable"
        null_trend = [None for _ in date_keys]
        trends_payload = {
            "labels": labels,
            "dates": date_keys,
            "requests": null_trend,
            "completed": null_trend,
            "withResults": null_trend,
            "failed": null_trend,
        }
        metrics_payload = {
            "requestCount": 0 if unavailable_reason == "table_missing" else None,
            "completedCount": None,
            "withResultsCount": None,
            "failedCount": None,
            "successRate": None,
            "withResultsRate": None,
            "requestClickRate": op_metrics.get("requestClickRate"),
            "impressionClickRate": op_metrics.get("impressionClickRate"),
            "cooperationRate": None,
            "avgLatencyMs": None,
            "p95LatencyMs": None,
        }
    else:
        data_quality = _check_overview_consistency(request_count, completed_count, with_results_count, failed_count)
        if degraded_components:
            data_status = "partial"
        elif request_count == 0:
            data_status = "empty"
        else:
            data_status = "ok"
        updated_at = now_utc.isoformat()
        trends_payload = {
            "labels": labels,
            "dates": date_keys,
            "requests": [daily_requests[k] for k in date_keys],
            "completed": [daily_completed[k] for k in date_keys],
            "withResults": [daily_with_results[k] for k in date_keys],
            "failed": [daily_failed[k] for k in date_keys],
        }
        metrics_payload = {
            "requestCount": request_count,
            "completedCount": completed_count,
            "withResultsCount": with_results_count,
            "failedCount": failed_count,
            "successRate": _safe_rate(completed_count, request_count),
            "withResultsRate": _safe_rate(with_results_count, completed_count),
            "requestClickRate": op_metrics.get("requestClickRate"),
            "impressionClickRate": op_metrics.get("impressionClickRate"),
            "cooperationRate": None,
            "avgLatencyMs": avg_latency,
            "p95LatencyMs": p95_latency,
        }

    return {
        "dataStatus": data_status,
        "unavailableReason": unavailable_reason,
        "degradedComponents": degraded_components,
        "dataQuality": data_quality,
        "timezone": tz_name,
        "metricBasis": "request_created_date",
        "dateRange": {
            "start": date_keys[0] if date_keys else None,
            "end": date_keys[-1] if date_keys else None,
        },
        "windowDays": window_days,
        "updatedAt": updated_at,
        "metrics": metrics_payload,
        "trends": trends_payload,
        "runtime": {
            "agentReachable": runtime.get("agentReachable"),
            "agentModelConfigured": runtime.get("agentModelConfigured"),
            "agentProtocolCompatible": runtime.get("agentProtocolCompatible"),
            "chatWorkerAlive": runtime.get("chatWorkerAlive"),
            "chatWorkerHeartbeatFresh": runtime.get("chatWorkerHeartbeatFresh"),
            "chatWorkerCapacity": runtime.get("chatWorkerCapacity", 0),
            "evaluationWorkerAlive": runtime.get("evaluationWorkerAlive", "unknown"),
            "executionSlotsAvailable": runtime.get("executionSlotsAvailable", 0),
            "oldestQueuedTaskAgeSeconds": runtime.get("oldestQueuedTaskAgeSeconds"),
            "oldestRunningTaskAgeSeconds": runtime.get("oldestRunningTaskAgeSeconds"),
            "readiness": runtime.get("readiness") or {},
        },
    }


def list_ai_recommendations(
    page: int = 1,
    page_size: int = 10,
    status: str = "",
    keyword: str = "",
) -> dict[str, Any]:
    safe_page = max(1, int(page or 1))
    safe_size = max(1, min(50, int(page_size or 10)))
    offset = (safe_page - 1) * safe_size

    where = ["1=1"]
    params: list[Any] = []
    norm_filter = (status or "").strip().lower()
    if norm_filter == "completed":
        where.append("status IN ('completed', 'done', 'succeeded', 'success')")
    elif norm_filter == "failed":
        where.append("status IN ('failed', 'error', 'timeout')")
    elif norm_filter in ("queued", "running"):
        where.append("status = %s")
        params.append(norm_filter)

    kw = (keyword or "").strip()
    if kw:
        where.append("(turn_id ILIKE %s OR user_message ILIKE %s)")
        params.extend([f"%{kw}%", f"%{kw}%"])

    where_sql = " WHERE " + " AND ".join(where)

    try:
        with get_cursor() as cur:
            cur.execute("SELECT to_regclass('ai_chat_turn') AS rel")
            rel = cur.fetchone() or {}
            if not rel.get("rel"):
                return {"list": [], "total": 0, "page": safe_page, "pageSize": safe_size, "totalPages": 1}

            cur.execute("SELECT COUNT(*) AS c FROM ai_chat_turn" + where_sql, params)
            total = int((cur.fetchone() or {}).get("c") or 0)
            cur.execute(
                """SELECT id, recommendation_id, turn_id, status, user_message, cards, error_code, error_message,
                          execution_mode, stage, strategy_version, created_at, updated_at
                   FROM ai_chat_turn"""
                + where_sql
                + " ORDER BY created_at DESC LIMIT %s OFFSET %s",
                params + [safe_size, offset],
            )
            items = []
            for r in cur.fetchall() or []:
                cards = _parse_cards(r.get("cards"))
                res_cnt = len(cards)
                norm_status = _normalize_status(r.get("status"), res_cnt)
                created = r.get("created_at")
                updated = r.get("updated_at")
                latency_ms = None
                if (
                    hasattr(created, "timestamp")
                    and hasattr(updated, "timestamp")
                    and norm_status in ("completed", "no_results")
                ):
                    delta = round(max(0.0, (updated - created).total_seconds() * 1000.0), 1)
                    if delta > 0:
                        latency_ms = delta

                rec_id = r.get("recommendation_id") or (
                    f"rec-{r['id']}" if r.get("id") is not None else r.get("turn_id")
                )
                items.append(
                    {
                        "recommendationId": rec_id,
                        "turnId": r.get("turn_id"),
                        "querySummary": _summarize_query(r.get("user_message")),
                        "scene": "AI 对话推荐",
                        "resultCount": res_cnt,
                        "status": norm_status,
                        "strategyVersion": r.get("strategy_version") or "uncollected",
                        "latencyMs": latency_ms,
                        "errorCode": r.get("error_code"),
                        "errorMessage": (r.get("error_message") or "")[:120] if r.get("error_message") else None,
                        "executionMode": r.get("execution_mode") or "sync",
                        "stage": r.get("stage"),
                        "createdAt": created.isoformat() if hasattr(created, "isoformat") else str(created or ""),
                        "updatedAt": updated.isoformat() if hasattr(updated, "isoformat") else str(updated or ""),
                    }
                )
            total_pages = max(1, (total + safe_size - 1) // safe_size)
            return {
                "list": items,
                "total": total,
                "page": safe_page,
                "pageSize": safe_size,
                "totalPages": total_pages,
            }
    except Exception:
        return {"list": [], "total": 0, "page": safe_page, "pageSize": safe_size, "totalPages": 1}


def get_ai_recommendation_detail(identifier: str) -> dict[str, Any]:
    with get_cursor() as cur:
        cur.execute("SELECT to_regclass('ai_chat_turn') AS rel")
        rel = cur.fetchone() or {}
        if not rel.get("rel"):
            raise not_found("推荐记录不存在")

        cur.execute(
            """SELECT id, recommendation_id, turn_id, user_id, status, user_message, reply, cards,
                      query_plan, strategy_version, taxonomy_version, stage_traces,
                      error_code, error_message, error_status, execution_mode, stage,
                      created_at, updated_at
               FROM ai_chat_turn
               WHERE recommendation_id = %s
               LIMIT 1""",
            (identifier,),
        )
        row = cur.fetchone()
        if not row and identifier.startswith("rec-") and identifier[4:].isdigit():
            cur.execute(
                """SELECT id, recommendation_id, turn_id, user_id, status, user_message, reply, cards,
                          query_plan, strategy_version, taxonomy_version, stage_traces,
                          error_code, error_message, error_status, execution_mode, stage,
                          created_at, updated_at
                   FROM ai_chat_turn
                   WHERE id = %s
                   LIMIT 1""",
                (int(identifier[4:]),),
            )
            row = cur.fetchone()
        if not row:
            cur.execute(
                """SELECT id, recommendation_id, turn_id, user_id, status, user_message, reply, cards,
                          query_plan, strategy_version, taxonomy_version, stage_traces,
                          error_code, error_message, error_status, execution_mode, stage,
                          created_at, updated_at
                   FROM ai_chat_turn
                   WHERE turn_id = %s
                   ORDER BY id DESC
                   LIMIT 2""",
                (identifier,),
            )
            matches = cur.fetchall() or []
            if len(matches) > 1:
                raise conflict("存在多用户同 turnId 记录，请使用全局唯一 recommendationId 查询")
            row = matches[0] if matches else None
        if not row:
            raise not_found("推荐记录不存在")

    cards = _parse_cards(row.get("cards"))
    norm_status = _normalize_status(row.get("status"), len(cards))
    created = row.get("created_at")
    updated = row.get("updated_at")
    latency_ms = None
    if hasattr(created, "timestamp") and hasattr(updated, "timestamp") and norm_status in ("completed", "no_results"):
        delta = round(max(0.0, (updated - created).total_seconds() * 1000.0), 1)
        if delta > 0:
            latency_ms = delta

    qplan = row.get("query_plan")
    traces = row.get("stage_traces") if isinstance(row.get("stage_traces"), list) else []
    rec_id = row.get("recommendation_id") or (f"rec-{row['id']}" if row.get("id") is not None else row.get("turn_id"))
    return {
        "recommendationId": rec_id,
        "turnId": row.get("turn_id"),
        "scene": "AI 对话推荐",
        "status": norm_status,
        "executionMode": row.get("execution_mode") or "sync",
        "stage": row.get("stage") or "uncollected",
        "stageTraceStatus": "collected" if traces else "uncollected",
        "stageTraces": traces,
        "queryPlanStatus": "collected" if isinstance(qplan, dict) and qplan else "uncollected",
        "queryPlan": qplan if isinstance(qplan, dict) else None,
        "strategyVersion": row.get("strategy_version") or "uncollected",
        "taxonomyVersion": row.get("taxonomy_version") or "uncollected",
        "querySummary": _summarize_query(row.get("user_message"), max_len=240),
        "replySummary": _summarize_query(row.get("reply"), max_len=400),
        "resultCount": len(cards),
        "results": cards,
        "latencyMs": latency_ms,
        "errorCode": row.get("error_code"),
        "errorMessage": row.get("error_message"),
        "errorStatus": row.get("error_status"),
        "createdAt": created.isoformat() if hasattr(created, "isoformat") else str(created or ""),
        "updatedAt": updated.isoformat() if hasattr(updated, "isoformat") else str(updated or ""),
    }
