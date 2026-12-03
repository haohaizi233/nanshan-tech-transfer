"""产品业务事件与运营指标聚合（与安全审计日志严格分离）。

严禁记录明文 OTP、认证 Token、密码恢复链接、私人联系方式及完整 AI 对话原文。

Phase P3-R / R9 修复：
- R9.1 真实埋点：本模块提供 record_product_event，真实业务路径在 modules/{achievement,demand,
  search,cooperation,membership}/service.py 及 routes/ai.py 中调用（见 tests/test_business_events_real.py）；
- R9.2 元数据安全：从「黑名单」收敛为「按事件类型字段白名单」，任意自由文本（description/note/
  value/prompt/message 等）不再可能进入事件元数据；
- R9.3 事务失败隔离：传入 cur 的统计事件用 SAVEPOINT 包裹，INSERT 失败仅回滚该 Savepoint，
  不使业务事务进入 aborted 状态；无 cur 时用独立隔离事务；
- R9.4 指标口径：区分 clicksPerRequest / requestClickRate / impressionClickRate，
  没有曝光事件时 impressionClickRate 明确为 null，不再把「点击数/请求数」冒充严格 CTR。
"""

from __future__ import annotations

import logging
from typing import Any

from psycopg2.extras import Json

from db import get_cursor

logger = logging.getLogger("nanshan.analytics")

ALLOWED_PRODUCT_EVENTS = frozenset(
    {
        "achievement_viewed",
        "demand_viewed",
        "search_executed",
        "ai_match_requested",
        "ai_result_clicked",
        "recommendation_impression",
        "recommendation_feedback",
        "cooperation_requested",
        "cooperation_accepted",
        "cooperation_confirmed",
        "cooperation_completed",
        "organization_joined",
    }
)

# R9.2 按事件类型定义元数据字段白名单。只有白名单内的字段会被持久化；
# 任何自由文本（搜索词、AI 原文、备注、描述、联系方式）一律不得进入事件元数据。
_EVENT_METADATA_ALLOWLIST: dict[str, frozenset[str]] = {
    "achievement_viewed": frozenset({"source", "position", "targetType"}),
    "demand_viewed": frozenset({"source", "position", "targetType"}),
    "search_executed": frozenset({"source", "searchType", "resultCount"}),
    "ai_match_requested": frozenset({"source", "turnId", "resultCount"}),
    "ai_result_clicked": frozenset({"source", "turnId", "recommendationId", "scene", "position", "targetType"}),
    "recommendation_impression": frozenset({"source", "turnId", "resultCount"}),
    "recommendation_feedback": frozenset({"source", "turnId", "feedbackType", "reasonCode"}),
    "cooperation_requested": frozenset({"source", "targetType"}),
    "cooperation_accepted": frozenset({"source", "position"}),
    "cooperation_confirmed": frozenset({"source"}),
    "cooperation_completed": frozenset({"source"}),
    "organization_joined": frozenset({"source", "role"}),
}

# 纵深防御：即便字段名碰巧落在白名单，值中含这些子串的也一律拒绝。
_FORBIDDEN_VALUE_SUBSTRINGS = ("token", "secret", "password", "otp", "phone", "email", "wechat", "bearer")

# 兼容旧调用方（单参数签名）：未指定事件类型时仅保留最保守的一组字段。
_LEGACY_ALLOWLIST = frozenset({"source", "resultCount"})


def sanitize_event_metadata(metadata: dict[str, Any] | None, event_name: str | None = None) -> dict[str, Any]:
    """按事件类型字段白名单清洗元数据（R9.2）。

    event_name 为空时走 legacy 白名单，保持旧单参数调用方兼容。
    """
    if not isinstance(metadata, dict):
        return {}
    allow = _EVENT_METADATA_ALLOWLIST.get(event_name or "", _LEGACY_ALLOWLIST)
    cleaned: dict[str, Any] = {}
    for k, v in metadata.items():
        key = str(k).strip()
        if key not in allow:
            continue
        lk = key.lower()
        if any(bad in lk for bad in _FORBIDDEN_VALUE_SUBSTRINGS):
            continue
        if isinstance(v, str):
            if any(bad in v.lower() for bad in _FORBIDDEN_VALUE_SUBSTRINGS):
                continue
            cleaned[key] = v[:120]
        elif isinstance(v, (int, float, bool)) or v is None:
            cleaned[key] = v
    return cleaned


def _record_on_cursor(cur: Any, event_name: str, safe_meta: dict[str, Any], params: tuple) -> bool:
    """在调用方游标上以 SAVEPOINT 隔离写入统计事件（R9.3）。

    统计事件为非关键事件：写失败只回滚 Savepoint，业务事务保持可用；
    绝不伪造成功，也不污染业务事务为 aborted 状态。
    """
    sp = "sp_product_event"
    try:
        cur.execute(f"SAVEPOINT {sp}")
        cur.execute(
            "INSERT INTO product_event (event_name, actor_user_id, target_type, target_id, metadata) VALUES (%s, %s, %s, %s, %s)",
            params,
        )
        cur.execute(f"RELEASE SAVEPOINT {sp}")
        return True
    except Exception as exc:
        try:
            cur.execute(f"ROLLBACK TO SAVEPOINT {sp}")
            cur.execute(f"RELEASE SAVEPOINT {sp}")
        except Exception:  # 连接已彻底损坏，交由调用方事务处理
            logger.debug(
                "record_product_event savepoint rollback failed event=%s err=%s", event_name, type(exc).__name__
            )
            return False
        logger.debug("record_product_event skipped event=%s err=%s", event_name, type(exc).__name__)
        return False


def record_product_event(
    event_name: str,
    *,
    actor_user_id: int | None = None,
    target_type: str | None = None,
    target_id: int | None = None,
    metadata: dict[str, Any] | None = None,
    cur: Any = None,
) -> bool:
    """写入一个产品业务事件；任何失败都不影响业务主流程（R9.3）。

    - cur 非空：SAVEPOINT 隔离写入（与业务同事务但失败可回滚，不连坐）；
    - cur 为空：独立 get_cursor(commit=True) 事务写入。
    """
    if event_name not in ALLOWED_PRODUCT_EVENTS:
        return False
    safe_meta = sanitize_event_metadata(metadata, event_name)
    params = (event_name, actor_user_id, target_type, target_id, Json(safe_meta))
    if cur is not None:
        return _record_on_cursor(cur, event_name, safe_meta, params)
    try:
        with get_cursor(commit=True) as db_cur:
            db_cur.execute(
                "INSERT INTO product_event (event_name, actor_user_id, target_type, target_id, metadata) VALUES (%s, %s, %s, %s, %s)",
                params,
            )
        return True
    except Exception as exc:
        logger.debug("record_product_event skipped event=%s err=%s", event_name, type(exc).__name__)
        return False


def _rate(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round(numerator / denominator, 4)


def _ai_request_click_rate(window_days: int) -> tuple[float | None, int, int]:
    """R9.4 可归因请求点击率：至少发生一次点击的请求数 / 可归因请求数。

    归因键为 metadata->>'turnId'（ai_match_requested 与 ai_result_clicked 均以受控白名单字段写入）。
    返回 (rate, requests_with_click, attributed_requests)。任何异常按「不可计算」降级，
    绝不用 0 冒充真实 0。
    """
    try:
        with get_cursor() as cur:
            cur.execute(
                """
                WITH req AS (
                    SELECT metadata->>'turnId' AS turn_id, MIN(created_at) AS req_at
                    FROM product_event
                    WHERE event_name = 'ai_match_requested'
                      AND metadata ? 'turnId'
                      AND created_at >= NOW() - make_interval(days => %s)
                    GROUP BY metadata->>'turnId'
                ), clicked AS (
                    SELECT DISTINCT c.metadata->>'turnId' AS turn_id
                    FROM product_event c
                    JOIN req r ON r.turn_id = c.metadata->>'turnId'
                    WHERE c.event_name = 'ai_result_clicked'
                      AND c.created_at >= r.req_at
                )
                SELECT COUNT(*) AS attributed, COUNT(c.turn_id) AS with_click
                FROM req r LEFT JOIN clicked c ON c.turn_id = r.turn_id
                """,
                (window_days,),
            )
            row = cur.fetchone() or {}
            attributed = int(row.get("attributed") or 0)
            with_click = int(row.get("with_click") or 0)
            return _rate(with_click, attributed), with_click, attributed
    except Exception as exc:
        logger.debug("ai_request_click_rate unavailable err=%s", type(exc).__name__)
        return None, 0, 0


def get_operational_metrics(days: int = 30) -> dict[str, Any]:
    """按显式时间窗口与分母聚合基础运营指标。"""
    window_days = max(1, min(365, int(days or 30)))
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT event_name, COUNT(*) AS cnt
            FROM product_event
            WHERE created_at >= NOW() - make_interval(days => %s)
            GROUP BY event_name
            """,
            (window_days,),
        )
        event_counts = dict.fromkeys(sorted(ALLOWED_PRODUCT_EVENTS), 0)
        for row in cur.fetchall() or []:
            ename = str(row["event_name"])
            if ename in event_counts:
                event_counts[ename] = int(row["cnt"] or 0)

        cur.execute(
            """
            SELECT COUNT(DISTINCT actor_user_id) AS cnt
            FROM product_event
            WHERE actor_user_id IS NOT NULL
              AND created_at >= NOW() - make_interval(days => %s)
            """,
            (window_days,),
        )
        active_users = int((cur.fetchone() or {}).get("cnt") or 0)

        cur.execute("SELECT COUNT(*) AS cnt FROM achievement WHERE status = 'published' AND deleted_at IS NULL")
        published_achievements = int((cur.fetchone() or {}).get("cnt") or 0)

        cur.execute("SELECT COUNT(*) AS cnt FROM demand WHERE status = 'published' AND deleted_at IS NULL")
        published_demands = int((cur.fetchone() or {}).get("cnt") or 0)

        cur.execute(
            """
            SELECT
                COUNT(*) AS total_reqs,
                COUNT(*) FILTER (WHERE accepted_at IS NOT NULL) AS accepted_cnt,
                COUNT(*) FILTER (WHERE completed_at IS NOT NULL) AS completed_cnt,
                AVG(EXTRACT(EPOCH FROM (completed_at - created_at)) / 3600.0)
                    FILTER (WHERE completed_at IS NOT NULL) AS avg_hours
            FROM cooperation_intent
            WHERE created_at >= NOW() - make_interval(days => %s)
            """,
            (window_days,),
        )
        coop_row = cur.fetchone() or {}
        total_reqs = int(coop_row.get("total_reqs") or 0)
        accepted_cnt = int(coop_row.get("accepted_cnt") or 0)
        completed_cnt = int(coop_row.get("completed_cnt") or 0)
        avg_hours = round(float(coop_row["avg_hours"]), 2) if coop_row.get("avg_hours") is not None else None

    requests = event_counts["ai_match_requested"]
    clicks = event_counts["ai_result_clicked"]
    request_click_rate, requests_with_click, attributed_requests = _ai_request_click_rate(window_days)

    return {
        "windowDays": window_days,
        "activeUsers": active_users,
        "publishedAchievements": published_achievements,
        "publishedDemands": published_demands,
        "eventCounts": event_counts,
        # aiCtr 为旧字段名，保留向后兼容；语义等同 clicksPerRequest，不是严格 CTR。
        "aiCtr": _rate(clicks, requests),
        "clicksPerRequest": _rate(clicks, requests),
        "requestClickRate": request_click_rate,
        "impressionClickRate": None,  # 当前无曝光事件，禁止虚构曝光点击率
        "attribution": {
            "attributedRequests": attributed_requests,
            "requestsWithClick": requests_with_click,
            "impressionEventTracked": False,
        },
        "cooperationAcceptRate": _rate(accepted_cnt, total_reqs),
        "cooperationCompleteRate": _rate(completed_cnt, total_reqs),
        "avgCooperationHours": avg_hours,
        "definitions": {
            "aiCtr": "DEPRECATED alias of clicksPerRequest; ai_result_clicked / ai_match_requested (非严格 CTR)",
            "clicksPerRequest": "ai_result_clicked 事件数 / ai_match_requested 事件数（非去重）",
            "requestClickRate": "至少发生一次 ai_result_clicked 的 ai_match_requested 数 / 可归因请求数（按 turnId 去重）",
            "impressionClickRate": "null：当前未采集推荐曝光事件，无法计算真实曝光点击率",
            "cooperationAcceptRate": "accepted_intents / total_intents_in_window",
            "cooperationCompleteRate": "completed_intents / total_intents_in_window",
        },
    }
