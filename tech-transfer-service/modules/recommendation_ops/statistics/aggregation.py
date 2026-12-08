"""统一 AI 推荐概览与漏斗聚合查询（Phase P9-Chart-Final Batch B/C/E/F）。"""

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
    effective_completed_sql,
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
        # psycopg2 STATUS_READY == 1
        if getattr(conn, "status", 1) == 1:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            return "repeatable_read"
    except Exception:
        return "cursor_default"
    return "cursor_default"


def _probe_attribution_capabilities(cur: Any) -> dict[str, Any]:
    """区分表可用性（历史可读性）与实时采集开关（AI_FEATURE_ENABLED）。"""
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

    live_enabled = bool(getattr(settings, "AI_FEATURE_ENABLED", True))

    imp_tables_ok = has_imp
    clk_tables_ok = has_imp and has_evt
    coop_tables_ok = has_imp and has_evt and has_attr and has_coop

    def _cap(tables_ok: bool) -> str:
        if not tables_ok:
            return "unavailable"
        return "collected" if live_enabled else "disabled"

    return {
        "live_enabled": live_enabled,
        "imp_collected": imp_tables_ok,
        "clk_collected": clk_tables_ok,
        "coop_collected": coop_tables_ok,
        "collection_status": {
            "impression": _cap(imp_tables_ok),
            "click": _cap(clk_tables_ok),
            "cooperation": _cap(coop_tables_ok),
        },
    }


def _stage_health(tables_ok: bool, live_enabled: bool, observed_cnt: int | None, query_failed: bool) -> str:
    if query_failed:
        return "unknown"
    if not tables_ok:
        return "unavailable"
    if not live_enabled:
        return "disabled"
    if observed_cnt is not None and observed_cnt > 0:
        return "observed"
    return "ready"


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
    eff_completed_pred = effective_completed_sql("c", "%s::timestamptz")
    cur.execute(
        f"""
        WITH cohort AS (
            {cohort_sql}
        ),
        enriched AS (
            SELECT
                c.cohort_key,
                to_char(c.event_at AT TIME ZONE %s, 'YYYY-MM-DD') AS day_key,
                CASE
                    WHEN c.raw_status IN ({completed_in_sql}) AND NOT {eff_completed_pred}
                    THEN 'running'
                    ELSE c.raw_status
                END AS raw_status,
                CASE
                    WHEN {eff_completed_pred}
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
        [*cohort_params, window.timezone, window.observed_at_utc, window.observed_at_utc],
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
                     AND {eff_completed_pred}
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

    # Batch B4 & C5：复用公共归因 CTE 并用 SAVEPOINT 隔离归因查询故障，绝不破坏趋势与请求量主统计
    caps = _probe_attribution_capabilities(cur)
    live_enabled = caps["live_enabled"]
    imp_collected = caps["imp_collected"]
    clk_collected = caps["clk_collected"]
    coop_collected = caps["coop_collected"]
    cap_map = caps["collection_status"]

    exposed_count: int | None = None
    clicked_count: int | None = None
    cooperation_count: int | None = None
    raw_imp_cnt: int | None = None
    raw_clk_cnt: int | None = None
    raw_coop_cnt: int | None = None
    attr_query_failed = False
    degraded_components: list[str] = []

    if imp_collected:
        attr_ctes = build_attribution_ctes(
            cohort_sql,
            include_impressions=imp_collected,
            include_clicks=clk_collected,
            include_cooperations=coop_collected,
        )
        select_parts = [
            "(SELECT COUNT(DISTINCT recommendation_id) FROM impressions) AS exposed_cnt",
            "(SELECT COUNT(*) FROM impressions) AS raw_imp_cnt",
        ]
        if clk_collected:
            select_parts.extend(
                [
                    "(SELECT COUNT(DISTINCT recommendation_id) FROM strict_clicks) AS clicked_cnt",
                    "(SELECT COUNT(*) FROM clicks) AS raw_clk_cnt",
                ]
            )
        else:
            select_parts.extend(["NULL::bigint AS clicked_cnt", "NULL::bigint AS raw_clk_cnt"])
        if coop_collected:
            select_parts.extend(
                [
                    """
                    (SELECT COUNT(DISTINCT a.recommendation_id) FROM cooperations a WHERE EXISTS (
                        SELECT 1 FROM strict_clicks sc
                        WHERE sc.recommendation_id = a.recommendation_id
                          AND sc.user_id = a.user_id
                          AND sc.target_type = a.result_type
                          AND sc.target_id = a.result_id::text
                          AND sc.created_at <= a.attributed_at
                    )) AS coop_cnt
                    """,
                    "(SELECT COUNT(DISTINCT cooperation_id) FROM cooperations) AS raw_coop_cnt",
                ]
            )
        else:
            select_parts.extend(["NULL::bigint AS coop_cnt", "NULL::bigint AS raw_coop_cnt"])

        conn = getattr(cur, "connection", None)
        use_savepoint = conn is not None and not getattr(conn, "autocommit", False)
        sp_name = "sp_ai_overview_attr"
        try:
            if use_savepoint:
                cur.execute(f"SAVEPOINT {sp_name}")
            cur.execute(
                f"WITH {', '.join(attr_ctes)}\nSELECT {', '.join(select_parts)}",
                [window.window_days, window.observed_at_utc, *cohort_params],
            )
            attr_row = cur.fetchone() or {}
            if use_savepoint:
                cur.execute(f"RELEASE SAVEPOINT {sp_name}")
            exposed_count = int(attr_row.get("exposed_cnt") or 0)
            raw_imp_cnt = int(attr_row.get("raw_imp_cnt") or 0)
            if clk_collected:
                clicked_count = int(attr_row.get("clicked_cnt") or 0)
                raw_clk_cnt = int(attr_row.get("raw_clk_cnt") or 0)
            if coop_collected:
                cooperation_count = int(attr_row.get("coop_cnt") or 0)
                raw_coop_cnt = int(attr_row.get("raw_coop_cnt") or 0)
        except Exception as exc:
            attr_query_failed = True
            degraded_components.append("attribution_metrics")
            if use_savepoint:
                try:
                    cur.execute(f"ROLLBACK TO SAVEPOINT {sp_name}")
                    cur.execute(f"RELEASE SAVEPOINT {sp_name}")
                except Exception:
                    pass
            exposed_count = None
            clicked_count = None
            cooperation_count = None
            log_statistics_event(
                logging.WARNING,
                "AI overview attribution query failed, isolated via savepoint",
                window_days=window.window_days,
                data_source=cohort_source,
                data_status="partial",
                error_category=type(exc).__name__,
            )

    collection_health = {
        "impression": _stage_health(imp_collected, live_enabled, raw_imp_cnt, attr_query_failed),
        "click": _stage_health(clk_collected, live_enabled, raw_clk_cnt, attr_query_failed),
        "cooperation": _stage_health(coop_collected, live_enabled, raw_coop_cnt, attr_query_failed),
    }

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
        "degraded_components": degraded_components,
        "use_fact": use_fact,
        "use_turn": use_turn,
        "request_count": request_count,
        "completed_count": completed_count,
        "with_results_count": with_results_count,
        "failed_count": failed_count,
        "exposed_count": exposed_count,
        "clicked_count": clicked_count,
        "cooperation_count": cooperation_count,
        "impression_collected": imp_collected and not attr_query_failed,
        "click_collected": clk_collected and not attr_query_failed,
        "cooperation_collected": coop_collected and not attr_query_failed,
        "live_collection_enabled": live_enabled,
        "collection_status": cap_map,
        "collection_health": collection_health,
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
            "live_collection_enabled": bool(getattr(settings, "AI_FEATURE_ENABLED", True)),
            "collection_status": {
                "impression": "unavailable",
                "click": "unavailable",
                "cooperation": "unavailable",
            },
            "collection_health": {
                "impression": "unavailable",
                "click": "unavailable",
                "cooperation": "unavailable",
            },
        }

    caps = _probe_attribution_capabilities(cur)
    live_enabled = caps["live_enabled"]
    impression_collected = caps["imp_collected"]
    click_collected = caps["clk_collected"]
    coop_collected = caps["coop_collected"]
    cap_map = caps["collection_status"]

    cohort_sql, cohort_params = build_unified_cohort_cte(
        use_fact=use_fact,
        use_turn=use_turn,
        window=window,
        scene=scene,
        strategy_version=strategy_version,
        taxonomy_version=taxonomy_version,
    )

    eff_completed_pred = effective_completed_sql("c", "b.observed_at")
    ctes = build_attribution_ctes(
        cohort_sql,
        include_impressions=impression_collected,
        include_clicks=click_collected,
        include_cooperations=coop_collected,
    )

    select_cols = [
        "(SELECT COUNT(*) FROM cohort) AS requested",
        f"(SELECT COUNT(*) FROM cohort c CROSS JOIN bounds b WHERE {eff_completed_pred}) AS completed",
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

    raw_imp_cnt = int(counts.get("raw_impressions") or 0) if impression_collected else None
    raw_clk_cnt = int(counts.get("raw_clicks") or 0) if click_collected else None
    raw_coop_cnt = int(counts.get("raw_cooperations") or 0) if coop_collected else None

    collection_health = {
        "impression": _stage_health(impression_collected, live_enabled, raw_imp_cnt, False),
        "click": _stage_health(click_collected, live_enabled, raw_clk_cnt, False),
        "cooperation": _stage_health(coop_collected, live_enabled, raw_coop_cnt, False),
    }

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
        "live_collection_enabled": live_enabled,
        "collection_status": cap_map,
        "collection_health": collection_health,
        "stages": stages,
        "raw_counts": {
            "impressions": raw_imp_cnt,
            "clicks": raw_clk_cnt,
            "cooperations": raw_coop_cnt,
        },
        "data_quality": data_quality,
        "quality_issues": quality_issues,
        "cooperation_collected": coop_collected,
    }
