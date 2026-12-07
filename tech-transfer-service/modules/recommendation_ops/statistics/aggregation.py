"""统一 AI 推荐概览与漏斗聚合查询（Phase P9-Chart-R1-Hotfix Batch B/D/E/F）。"""

from __future__ import annotations

import logging
from typing import Any

from config import settings
from modules.recommendation_ops.statistics.cohort import (
    COMPLETED_STATUSES,
    VALID_CARD_SQL_PREDICATE,
    build_attribution_ctes,
    build_unified_cohort_cte,
    detect_cohort_sources,
    normalize_status,
    resolve_cohort_source,
)
from modules.recommendation_ops.statistics.data_quality import (
    evaluate_funnel_quality,
    evaluate_overview_quality,
    log_statistics_event,
)
from modules.recommendation_ops.statistics.time_window import (
    BusinessTimeWindow,
    to_business_day_key,
)

logger = logging.getLogger(__name__)


def _enter_repeatable_read_snapshot(cur: Any) -> str:
    """在真实 psycopg2 连接上启用 REPEATABLE READ 只读快照，保证同一请求内多条统计 SQL 看到一致快照。"""
    conn = getattr(cur, "connection", None)
    if conn is None or getattr(conn, "autocommit", False):
        return "cursor_default"
    try:
        # psycopg2 status 0 == STATUS_READY (no active tx yet)
        if getattr(conn, "status", 1) == 1:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            return "repeatable_read"
    except Exception:
        return "cursor_default"
    return "cursor_default"


def _probe_attribution_capabilities(cur: Any) -> tuple[bool, bool, bool, dict[str, str]]:
    """结合表存在性与 AI 功能开关判断曝光、点击、合作归因采集能力（Batch D3）。"""
    cur.execute(
        """
        SELECT to_regclass('ai_recommendation_impression') AS imp,
               to_regclass('product_event') AS evt,
               to_regclass('ai_cooperation_attribution') AS attr,
               to_regclass('cooperation_intent') AS coop
        """
    )
    rel_row = cur.fetchone() or {}
    if isinstance(rel_row, dict) and "imp" in rel_row:
        has_imp = bool(rel_row.get("imp"))
        has_evt = bool(rel_row.get("evt"))
        has_attr = bool(rel_row.get("attr"))
        has_coop = bool(rel_row.get("coop"))
    else:
        has_imp = has_evt = has_attr = has_coop = False

    feature_enabled = bool(getattr(settings, "AI_FEATURE_ENABLED", True))

    def _cap(tables_ok: bool) -> str:
        if not feature_enabled:
            return "disabled"
        return "collected" if tables_ok else "unavailable"

    imp_status = _cap(has_imp)
    clk_status = _cap(has_imp and has_evt)
    coop_status = _cap(has_imp and has_evt and has_attr and has_coop)
    return (
        imp_status == "collected",
        clk_status == "collected",
        coop_status == "collected",
        {
            "impression": imp_status,
            "click": clk_status,
            "cooperation": coop_status,
        },
    )


def query_ai_overview_aggregates(
    cur: Any,
    window: BusinessTimeWindow,
    *,
    tz_obj: Any,
) -> dict[str, Any]:
    """查询统一推荐请求群体的每日趋势、KPI、P95 耗时及曝光/点击/合作归因指标。"""
    snapshot_isolation = _enter_repeatable_read_snapshot(cur)
    use_fact, use_turn = detect_cohort_sources(cur)
    cohort_source = resolve_cohort_source(use_fact, use_turn)
    if cohort_source == "unavailable":
        return {
            "core_ok": False,
            "unavailable_reason": "table_missing",
            "cohort_source": cohort_source,
            "snapshot_isolation": snapshot_isolation,
        }

    cohort_sql, cohort_params = build_unified_cohort_cte(
        use_fact=use_fact,
        use_turn=use_turn,
        window=window,
    )

    date_keys = list(window.date_keys)
    daily_requests = dict.fromkeys(date_keys, 0)
    daily_completed = dict.fromkeys(date_keys, 0)
    daily_with_results = dict.fromkeys(date_keys, 0)
    daily_failed = dict.fromkeys(date_keys, 0)

    request_count = 0
    completed_count = 0
    with_results_count = 0
    failed_count = 0

    completed_in_sql = ", ".join(f"'{s}'" for s in COMPLETED_STATUSES)
    cur.execute(
        f"""
        WITH cohort AS (
            {cohort_sql}
        ),
        enriched AS (
            SELECT
                c.cohort_key,
                to_char(c.event_at AT TIME ZONE %s, 'YYYY-MM-DD') AS day_key,
                c.raw_status,
                CASE
                    WHEN c.raw_status IN ({completed_in_sql})
                     AND (c.completed_at IS NULL OR c.completed_at <= %s::timestamptz)
                     AND EXISTS (
                         SELECT 1
                         FROM jsonb_array_elements(
                             CASE WHEN jsonb_typeof(c.cards) = 'array' THEN c.cards ELSE '[]'::jsonb END
                         ) card
                         WHERE {VALID_CARD_SQL_PREDICATE}
                     )
                    THEN 1
                    ELSE 0
                END AS has_results
            FROM cohort c
        )
        SELECT day_key, raw_status, has_results, COUNT(*) AS cnt
        FROM enriched
        GROUP BY 1, 2, 3
        """,
        [*cohort_params, window.timezone, window.observed_at_utc],
    )
    rows = cur.fetchall() or []

    for r in rows:
        cnt = int(r.get("cnt") or 0)
        if cnt <= 0:
            continue
        has_res = int(r.get("has_results") or 0)
        norm = normalize_status(r.get("raw_status"), has_res)
        day_key = str(r.get("day_key") or "")
        if not day_key and hasattr(r.get("event_at"), "strftime"):
            day_key = to_business_day_key(r.get("event_at"), tz_obj)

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

    # Batch E：精确耗时样本（completed_at）与历史估算样本（legacy_updated_at）分离统计
    avg_latency: float | None = None
    p95_latency: float | None = None
    exact_sample_count = 0
    estimated_sample_count = 0
    latency_data_status = "empty"

    cur.execute(
        f"""
        WITH cohort AS (
            {cohort_sql}
        ),
        samples AS (
            SELECT
                CASE
                    WHEN c.completed_at IS NOT NULL
                     AND c.completed_at >= c.event_at
                     AND c.completed_at <= %s::timestamptz
                    THEN EXTRACT(EPOCH FROM (c.completed_at - c.event_at)) * 1000.0
                    ELSE NULL
                END AS exact_ms,
                CASE
                    WHEN c.completed_at IS NULL
                     AND c.legacy_updated_at IS NOT NULL
                     AND c.legacy_updated_at >= c.event_at
                     AND c.legacy_updated_at <= %s::timestamptz
                    THEN EXTRACT(EPOCH FROM (c.legacy_updated_at - c.event_at)) * 1000.0
                    ELSE NULL
                END AS est_ms
            FROM cohort c
            WHERE c.raw_status IN ({completed_in_sql})
        )
        SELECT
            COUNT(exact_ms) AS exact_cnt,
            COUNT(est_ms) AS est_cnt,
            ROUND(AVG(exact_ms)::numeric, 1) AS exact_avg_ms,
            ROUND((percentile_disc(0.95) WITHIN GROUP (ORDER BY exact_ms))::numeric, 1) AS exact_p95_ms,
            ROUND(AVG(est_ms)::numeric, 1) AS est_avg_ms,
            ROUND((percentile_disc(0.95) WITHIN GROUP (ORDER BY est_ms))::numeric, 1) AS est_p95_ms
        FROM samples
        """,
        [*cohort_params, window.observed_at_utc, window.observed_at_utc],
    )
    lat_row = cur.fetchone() or {}
    exact_sample_count = int(lat_row.get("exact_cnt") or 0)
    estimated_sample_count = int(lat_row.get("est_cnt") or 0)
    if exact_sample_count > 0:
        avg_latency = float(lat_row["exact_avg_ms"]) if lat_row.get("exact_avg_ms") is not None else None
        p95_latency = float(lat_row["exact_p95_ms"]) if lat_row.get("exact_p95_ms") is not None else None
        latency_data_status = "partial" if estimated_sample_count > 0 else "ok"
    elif estimated_sample_count > 0:
        avg_latency = float(lat_row["est_avg_ms"]) if lat_row.get("est_avg_ms") is not None else None
        p95_latency = float(lat_row["est_p95_ms"]) if lat_row.get("est_p95_ms") is not None else None
        latency_data_status = "estimated_only"

    # Batch B4：复用公共归因 CTE 单次查询曝光 / 严格点击 / 合作归因请求数
    imp_collected, clk_collected, coop_collected, cap_map = _probe_attribution_capabilities(cur)
    exposed_count: int | None = None
    clicked_count: int | None = None
    cooperation_count: int | None = None

    if imp_collected:
        attr_ctes = build_attribution_ctes(
            cohort_sql,
            include_impressions=imp_collected,
            include_clicks=clk_collected,
            include_cooperations=coop_collected,
        )
        select_parts = ["(SELECT COUNT(DISTINCT recommendation_id) FROM impressions) AS exposed_cnt"]
        if clk_collected:
            select_parts.append("(SELECT COUNT(DISTINCT recommendation_id) FROM strict_clicks) AS clicked_cnt")
        else:
            select_parts.append("NULL::bigint AS clicked_cnt")
        if coop_collected:
            select_parts.append(
                """
                (SELECT COUNT(DISTINCT a.recommendation_id) FROM cooperations a WHERE EXISTS (
                    SELECT 1 FROM strict_clicks sc
                    WHERE sc.recommendation_id = a.recommendation_id
                      AND sc.user_id = a.user_id
                      AND sc.target_type = a.result_type
                      AND sc.target_id = a.result_id::text
                      AND sc.created_at <= a.attributed_at
                )) AS coop_cnt
                """
            )
        else:
            select_parts.append("NULL::bigint AS coop_cnt")

        cur.execute(
            f"WITH {', '.join(attr_ctes)}\nSELECT {', '.join(select_parts)}",
            [window.window_days, window.observed_at_utc, *cohort_params],
        )
        attr_row = cur.fetchone() or {}
        exposed_count = int(attr_row.get("exposed_cnt") or 0)
        if clk_collected:
            clicked_count = int(attr_row.get("clicked_cnt") or 0)
        if coop_collected:
            cooperation_count = int(attr_row.get("coop_cnt") or 0)

    daily_series = {
        "requests": [daily_requests[k] for k in date_keys],
        "completed": [daily_completed[k] for k in date_keys],
        "withResults": [daily_with_results[k] for k in date_keys],
        "failed": [daily_failed[k] for k in date_keys],
    }
    data_quality, quality_issues = evaluate_overview_quality(
        request_count=request_count,
        completed_count=completed_count,
        with_results_count=with_results_count,
        failed_count=failed_count,
        exposed_count=exposed_count,
        clicked_count=clicked_count,
        cooperation_count=cooperation_count,
        daily_series=daily_series,
    )

    if cohort_source == "legacy_only":
        quality_issues.append("recommendation_fact_source_unavailable")
        log_statistics_event(
            logging.WARNING,
            "AI overview degraded to legacy_only source",
            window_days=window.window_days,
            data_source=cohort_source,
            data_status="partial",
            error_category="single_source_degraded",
        )
    elif cohort_source == "fact_only":
        quality_issues.append("legacy_chat_turn_source_unavailable")
        log_statistics_event(
            logging.WARNING,
            "AI overview degraded to fact_only source",
            window_days=window.window_days,
            data_source=cohort_source,
            data_status="partial",
            error_category="single_source_degraded",
        )

    return {
        "core_ok": True,
        "unavailable_reason": None,
        "cohort_source": cohort_source,
        "snapshot_isolation": snapshot_isolation,
        "use_fact": use_fact,
        "use_turn": use_turn,
        "request_count": request_count,
        "completed_count": completed_count,
        "with_results_count": with_results_count,
        "failed_count": failed_count,
        "exposed_count": exposed_count,
        "clicked_count": clicked_count,
        "cooperation_count": cooperation_count,
        "impression_collected": imp_collected,
        "click_collected": clk_collected,
        "cooperation_collected": coop_collected,
        "collection_status": cap_map,
        "avg_latency": avg_latency,
        "p95_latency": p95_latency,
        "latency_sample_count": exact_sample_count if exact_sample_count > 0 else estimated_sample_count,
        "exact_latency_sample_count": exact_sample_count,
        "estimated_latency_sample_count": estimated_sample_count,
        "latency_data_status": latency_data_status,
        "daily_series": daily_series,
        "data_quality": data_quality,
        "quality_issues": quality_issues,
    }


def query_ai_funnel_aggregates(
    cur: Any,
    window: BusinessTimeWindow,
    *,
    attribution_window_days: int,
    scene: str | None = None,
    strategy_version: str | None = None,
    taxonomy_version: str | None = None,
) -> dict[str, Any]:
    """查询同口径推荐请求群体在独立归因窗口内的递进转化漏斗（复用公共归因 CTE）。"""
    snapshot_isolation = _enter_repeatable_read_snapshot(cur)
    use_fact, use_turn = detect_cohort_sources(cur)
    cohort_source = resolve_cohort_source(use_fact, use_turn)
    if cohort_source == "unavailable":
        return {
            "data_status": "unavailable",
            "unavailable_reason": "table_missing",
            "cohort_source": cohort_source,
            "snapshot_isolation": snapshot_isolation,
            "stages": [],
            "raw_counts": None,
            "data_quality": "unavailable",
            "quality_issues": [],
            "cooperation_collected": False,
        }

    impression_collected, click_collected, coop_collected, cap_map = _probe_attribution_capabilities(cur)
    cohort_sql, cohort_params = build_unified_cohort_cte(
        use_fact=use_fact,
        use_turn=use_turn,
        window=window,
        scene=scene,
        strategy_version=strategy_version,
        taxonomy_version=taxonomy_version,
    )

    completed_in_sql = ", ".join(f"'{s}'" for s in COMPLETED_STATUSES)
    ctes = build_attribution_ctes(
        cohort_sql,
        include_impressions=impression_collected,
        include_clicks=click_collected,
        include_cooperations=coop_collected,
    )

    select_cols = [
        "(SELECT COUNT(*) FROM cohort) AS requested",
        f"(SELECT COUNT(*) FROM cohort WHERE raw_status IN ({completed_in_sql})) AS completed",
        "(SELECT COUNT(DISTINCT cohort_key) FROM valid_cards_all) AS with_results",
    ]

    if impression_collected:
        select_cols.extend(
            [
                "(SELECT COUNT(DISTINCT recommendation_id) FROM impressions) AS impressions",
                "(SELECT COUNT(*) FROM impressions) AS raw_impressions",
            ]
        )
    else:
        select_cols.extend(["NULL::bigint AS impressions", "NULL::bigint AS raw_impressions"])

    if click_collected:
        select_cols.extend(
            [
                "(SELECT COUNT(DISTINCT recommendation_id) FROM strict_clicks) AS clicks",
                "(SELECT COUNT(*) FROM clicks) AS raw_clicks",
            ]
        )
    else:
        select_cols.extend(["NULL::bigint AS clicks", "NULL::bigint AS raw_clicks"])

    if coop_collected:
        select_cols.extend(
            [
                """
                (SELECT COUNT(DISTINCT a.recommendation_id) FROM cooperations a WHERE EXISTS (
                    SELECT 1 FROM strict_clicks c
                    WHERE c.recommendation_id = a.recommendation_id
                      AND c.user_id = a.user_id
                      AND c.target_type = a.result_type
                      AND c.target_id = a.result_id::text
                      AND c.created_at <= a.attributed_at
                )) AS cooperations
                """,
                "(SELECT COUNT(DISTINCT cooperation_id) FROM cooperations) AS raw_cooperations",
            ]
        )
    else:
        select_cols.extend(["NULL::bigint AS cooperations", "NULL::bigint AS raw_cooperations"])

    sql = f"WITH {', '.join(ctes)}\nSELECT {', '.join(select_cols)}"
    cur.execute(sql, [attribution_window_days, window.observed_at_utc, *cohort_params])
    counts = cur.fetchone() or {}

    stage_specs = (
        ("requested", "requested", "发起推荐", True),
        ("completed", "completed", "成功获得推荐", True),
        ("with_results", "with_results", "返回有效卡片", True),
        ("impression", "impressions", "实际曝光", impression_collected),
        ("clicked", "clicks", "点击推荐", click_collected),
        ("cooperation", "cooperations", "发起合作归因", coop_collected),
    )

    stages = [
        {
            "key": key,
            "label": label,
            "count": int(counts.get(col) or 0) if collected else None,
            "collected": collected,
        }
        for key, col, label, collected in stage_specs
    ]

    data_quality, quality_issues = evaluate_funnel_quality(stages)
    if cohort_source == "legacy_only":
        quality_issues.append("recommendation_fact_source_unavailable")
    elif cohort_source == "fact_only":
        quality_issues.append("legacy_chat_turn_source_unavailable")

    requested_total = stages[0]["count"] or 0
    if cohort_source in ("legacy_only", "fact_only") or not (
        impression_collected and click_collected and coop_collected
    ):
        data_status = "partial"
    elif requested_total == 0:
        data_status = "empty"
    else:
        data_status = "ok"

    return {
        "data_status": data_status,
        "unavailable_reason": None,
        "cohort_source": cohort_source,
        "snapshot_isolation": snapshot_isolation,
        "collection_status": cap_map,
        "stages": stages,
        "raw_counts": {
            "impressions": int(counts.get("raw_impressions") or 0) if impression_collected else None,
            "clicks": int(counts.get("raw_clicks") or 0) if click_collected else None,
            "cooperations": int(counts.get("raw_cooperations") or 0) if coop_collected else None,
        },
        "data_quality": data_quality,
        "quality_issues": quality_issues,
        "cooperation_collected": coop_collected,
    }
