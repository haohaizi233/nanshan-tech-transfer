"""统一 AI 推荐概览与漏斗聚合查询（Phase P9-Chart-R1 Batch A/B/E/H）。"""

from __future__ import annotations

from typing import Any

from modules.recommendation_ops.statistics.cohort import (
    COMPLETED_STATUSES,
    VALID_CARD_SQL_PREDICATE,
    build_unified_cohort_cte,
    detect_cohort_sources,
    normalize_status,
)
from modules.recommendation_ops.statistics.data_quality import (
    evaluate_funnel_quality,
    evaluate_overview_quality,
)
from modules.recommendation_ops.statistics.time_window import (
    BusinessTimeWindow,
    to_business_day_key,
)


def _valid_cards_cte(cohort_cte_name: str = "cohort") -> str:
    return f"""
        SELECT DISTINCT
            c.cohort_key,
            c.recommendation_id,
            c.user_id,
            c.event_at,
            c.completed_at,
            card->>'card_type' AS target_type,
            card->>'id' AS target_id
        FROM {cohort_cte_name} c
        CROSS JOIN LATERAL jsonb_array_elements(
            CASE WHEN jsonb_typeof(c.cards) = 'array' THEN c.cards ELSE '[]'::jsonb END
        ) card
        WHERE c.raw_status IN ('completed', 'done', 'succeeded', 'success')
          AND {VALID_CARD_SQL_PREDICATE}
    """


def query_ai_overview_aggregates(
    cur: Any,
    window: BusinessTimeWindow,
    *,
    tz_obj: Any,
) -> dict[str, Any]:
    """查询统一推荐请求群体的每日趋势、KPI、P95 耗时及合作归因率。"""
    use_fact, use_turn = detect_cohort_sources(cur)
    if not use_fact and not use_turn:
        return {"core_ok": False, "unavailable_reason": "table_missing"}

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
                    WHEN c.raw_status IN ('completed', 'done', 'succeeded', 'success')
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
        [*cohort_params, window.timezone],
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

    # 耗时统计：优先使用 completed_at，仅对无 completed_at 的历史 turn 回退 legacy_updated_at；
    # 排除负耗时（脏数据），保留合法 0ms 样本。
    avg_latency: float | None = None
    p95_latency: float | None = None
    cur.execute(
        f"""
        WITH cohort AS (
            {cohort_sql}
        ),
        durations AS (
            SELECT
                EXTRACT(EPOCH FROM (COALESCE(c.completed_at, c.legacy_updated_at) - c.event_at)) * 1000.0 AS delta_ms
            FROM cohort c
            WHERE c.raw_status IN ('completed', 'done', 'succeeded', 'success')
              AND COALESCE(c.completed_at, c.legacy_updated_at) IS NOT NULL
              AND COALESCE(c.completed_at, c.legacy_updated_at) >= c.event_at
        )
        SELECT
            ROUND(AVG(delta_ms)::numeric, 1) AS avg_latency_ms,
            ROUND((percentile_disc(0.95) WITHIN GROUP (ORDER BY delta_ms))::numeric, 1) AS p95_latency_ms
        FROM durations
        """,
        cohort_params,
    )
    lat_row = cur.fetchone() or {}
    if lat_row.get("avg_latency_ms") is not None:
        avg_latency = float(lat_row["avg_latency_ms"])
    if lat_row.get("p95_latency_ms") is not None:
        p95_latency = float(lat_row["p95_latency_ms"])

    # 同群体合作归因计数（与漏斗共用同一请求群体与闭环归因条件）
    cur.execute(
        """
        SELECT to_regclass('ai_recommendation_impression') AS imp,
               to_regclass('product_event') AS evt,
               to_regclass('ai_cooperation_attribution') AS attr,
               to_regclass('cooperation_intent') AS coop
        """
    )
    rel_row = cur.fetchone() or {}
    if isinstance(rel_row, dict) and "attr" in rel_row:
        coop_collected = bool(rel_row.get("imp") and rel_row.get("evt") and rel_row.get("attr") and rel_row.get("coop"))
    else:
        coop_collected = False
    cooperation_count: int | None = None
    if coop_collected:
        cur.execute(
            f"""
            WITH bounds AS (
                SELECT make_interval(days => %s) AS duration, %s::timestamptz AS observed_at
            ),
            cohort AS (
                {cohort_sql}
            ),
            valid_cards AS (
                SELECT DISTINCT
                    c.recommendation_id,
                    c.user_id,
                    GREATEST(c.event_at, COALESCE(c.completed_at, c.event_at)) AS starts_at,
                    LEAST(
                        GREATEST(c.event_at, COALESCE(c.completed_at, c.event_at)) + b.duration,
                        b.observed_at
                    ) AS ends_at,
                    card->>'card_type' AS target_type,
                    card->>'id' AS target_id
                FROM cohort c
                CROSS JOIN bounds b
                CROSS JOIN LATERAL jsonb_array_elements(
                    CASE WHEN jsonb_typeof(c.cards) = 'array' THEN c.cards ELSE '[]'::jsonb END
                ) card
                WHERE c.recommendation_id IS NOT NULL
                  AND c.user_id IS NOT NULL
                  AND c.raw_status IN ('completed', 'done', 'succeeded', 'success')
                  AND {VALID_CARD_SQL_PREDICATE}
            ),
            impressions AS (
                SELECT i.recommendation_id, i.user_id, i.target_type, i.target_id::text AS target_id, i.created_at
                FROM valid_cards v
                JOIN ai_recommendation_impression i
                  ON i.recommendation_id = v.recommendation_id
                 AND i.user_id = v.user_id
                 AND i.target_type = v.target_type
                 AND i.target_id::text = v.target_id
                 AND i.created_at BETWEEN v.starts_at AND v.ends_at
            ),
            strict_clicks AS (
                SELECT v.recommendation_id, v.user_id, e.target_type, e.target_id::text AS target_id, e.created_at
                FROM valid_cards v
                JOIN product_event e
                  ON e.metadata->>'recommendationId' = v.recommendation_id
                 AND e.actor_user_id = v.user_id
                 AND e.target_type = v.target_type
                 AND e.target_id::text = v.target_id
                 AND e.created_at BETWEEN v.starts_at AND v.ends_at
                WHERE e.event_name = 'ai_result_clicked'
                  AND e.metadata->>'source' = 'api'
                  AND EXISTS (
                      SELECT 1 FROM impressions i
                      WHERE i.recommendation_id = v.recommendation_id
                        AND i.user_id = v.user_id
                        AND i.target_type = e.target_type
                        AND i.target_id = e.target_id::text
                        AND i.created_at <= e.created_at
                  )
            )
            SELECT COUNT(DISTINCT a.recommendation_id) AS coop_cnt
            FROM valid_cards v
            JOIN ai_cooperation_attribution a
              ON a.recommendation_id = v.recommendation_id
             AND a.user_id = v.user_id
             AND a.result_type = v.target_type
             AND a.result_id::text = v.target_id
             AND a.attributed_at BETWEEN v.starts_at AND v.ends_at
            JOIN cooperation_intent ci
              ON ci.id = a.cooperation_id
             AND ci.initiator_user_id = a.user_id
             AND ci.target_type = a.result_type
             AND ci.target_id = a.result_id
            WHERE a.attribution_type = 'direct'
              AND EXISTS (
                  SELECT 1 FROM strict_clicks sc
                  WHERE sc.recommendation_id = a.recommendation_id
                    AND sc.user_id = a.user_id
                    AND sc.target_type = a.result_type
                    AND sc.target_id = a.result_id::text
                    AND sc.created_at <= a.attributed_at
              )
            """,
            [window.window_days, window.observed_at_utc, *cohort_params],
        )
        coop_row = cur.fetchone() or {}
        cooperation_count = int(coop_row.get("coop_cnt") or 0)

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
        daily_series=daily_series,
    )

    return {
        "core_ok": True,
        "unavailable_reason": None,
        "use_fact": use_fact,
        "use_turn": use_turn,
        "request_count": request_count,
        "completed_count": completed_count,
        "with_results_count": with_results_count,
        "failed_count": failed_count,
        "avg_latency": avg_latency,
        "p95_latency": p95_latency,
        "cooperation_collected": cooperation_count is not None and coop_collected,
        "cooperation_count": cooperation_count,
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
    """查询同口径推荐请求群体在独立归因窗口内的递进转化漏斗。"""
    use_fact, use_turn = detect_cohort_sources(cur)
    if not use_fact and not use_turn:
        return {
            "data_status": "unavailable",
            "unavailable_reason": "table_missing",
            "stages": [],
            "raw_counts": None,
            "data_quality": "unavailable",
            "quality_issues": [],
        }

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
        has_impression = bool(rel_row.get("imp"))
        has_product_event = bool(rel_row.get("evt"))
        has_coop_attr = bool(rel_row.get("attr"))
        has_coop_intent = bool(rel_row.get("coop"))
    else:
        has_impression = has_product_event = has_coop_attr = has_coop_intent = True

    impression_collected = has_impression
    click_collected = has_impression and has_product_event
    coop_collected = has_impression and has_product_event and has_coop_attr and has_coop_intent

    cohort_sql, cohort_params = build_unified_cohort_cte(
        use_fact=use_fact,
        use_turn=use_turn,
        window=window,
        scene=scene,
        strategy_version=strategy_version,
        taxonomy_version=taxonomy_version,
    )

    completed_in_sql = ", ".join(f"'{s}'" for s in COMPLETED_STATUSES)

    ctes = [
        "bounds AS (SELECT make_interval(days => %s) AS duration, %s::timestamptz AS observed_at)",
        f"cohort AS ({cohort_sql})",
        f"""
        valid_cards_all AS (
            SELECT DISTINCT
                c.cohort_key,
                c.recommendation_id,
                c.user_id,
                GREATEST(c.event_at, COALESCE(c.completed_at, c.event_at)) AS starts_at,
                LEAST(
                    GREATEST(c.event_at, COALESCE(c.completed_at, c.event_at)) + b.duration,
                    b.observed_at
                ) AS ends_at,
                card->>'card_type' AS target_type,
                card->>'id' AS target_id
            FROM cohort c
            CROSS JOIN bounds b
            CROSS JOIN LATERAL jsonb_array_elements(
                CASE WHEN jsonb_typeof(c.cards) = 'array' THEN c.cards ELSE '[]'::jsonb END
            ) card
            WHERE c.raw_status IN ({completed_in_sql})
              AND {VALID_CARD_SQL_PREDICATE}
        )
        """,
        """
        valid_cards AS (
            SELECT * FROM valid_cards_all
            WHERE recommendation_id IS NOT NULL AND user_id IS NOT NULL
        )
        """,
    ]
    select_cols = [
        "(SELECT COUNT(*) FROM cohort) AS requested",
        f"(SELECT COUNT(*) FROM cohort WHERE raw_status IN ({completed_in_sql})) AS completed",
        "(SELECT COUNT(DISTINCT cohort_key) FROM valid_cards_all) AS with_results",
    ]

    if impression_collected:
        ctes.append(
            """
            impressions AS (
                SELECT i.recommendation_id, i.user_id, i.target_type, i.target_id::text AS target_id, i.created_at
                FROM valid_cards v
                JOIN ai_recommendation_impression i
                  ON i.recommendation_id = v.recommendation_id
                 AND i.user_id = v.user_id
                 AND i.target_type = v.target_type
                 AND i.target_id::text = v.target_id
                 AND i.created_at BETWEEN v.starts_at AND v.ends_at
            )
            """
        )
        select_cols.extend(
            [
                "(SELECT COUNT(DISTINCT recommendation_id) FROM impressions) AS impressions",
                "(SELECT COUNT(*) FROM impressions) AS raw_impressions",
            ]
        )
    else:
        select_cols.extend(["NULL::bigint AS impressions", "NULL::bigint AS raw_impressions"])

    if click_collected:
        ctes.append(
            """
            clicks AS (
                SELECT v.recommendation_id, v.user_id, e.target_type, e.target_id::text AS target_id, e.created_at
                FROM valid_cards v
                JOIN product_event e
                  ON e.metadata->>'recommendationId' = v.recommendation_id
                 AND e.actor_user_id = v.user_id
                 AND e.target_type = v.target_type
                 AND e.target_id::text = v.target_id
                 AND e.created_at BETWEEN v.starts_at AND v.ends_at
                WHERE e.event_name = 'ai_result_clicked'
                  AND e.metadata->>'source' = 'api'
            ),
            strict_clicks AS (
                SELECT c.*
                FROM clicks c
                WHERE EXISTS (
                    SELECT 1 FROM impressions i
                    WHERE i.recommendation_id = c.recommendation_id
                      AND i.user_id = c.user_id
                      AND i.target_type = c.target_type
                      AND i.target_id = c.target_id
                      AND i.created_at <= c.created_at
                )
            )
            """
        )
        select_cols.extend(
            [
                "(SELECT COUNT(DISTINCT recommendation_id) FROM strict_clicks) AS clicks",
                "(SELECT COUNT(*) FROM clicks) AS raw_clicks",
            ]
        )
    else:
        select_cols.extend(["NULL::bigint AS clicks", "NULL::bigint AS raw_clicks"])

    if coop_collected:
        ctes.append(
            """
            cooperations AS (
                SELECT a.cooperation_id, a.recommendation_id, a.user_id, a.result_type, a.result_id, a.attributed_at
                FROM valid_cards v
                JOIN ai_cooperation_attribution a
                  ON a.recommendation_id = v.recommendation_id
                 AND a.user_id = v.user_id
                 AND a.result_type = v.target_type
                 AND a.result_id::text = v.target_id
                 AND a.attributed_at BETWEEN v.starts_at AND v.ends_at
                JOIN cooperation_intent ci
                  ON ci.id = a.cooperation_id
                 AND ci.initiator_user_id = a.user_id
                 AND ci.target_type = a.result_type
                 AND ci.target_id = a.result_id
                WHERE a.attribution_type = 'direct'
            )
            """
        )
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
    requested_total = stages[0]["count"] or 0
    if not (impression_collected and click_collected and coop_collected):
        data_status = "partial"
    elif requested_total == 0:
        data_status = "empty"
    else:
        data_status = "ok"

    return {
        "data_status": data_status,
        "unavailable_reason": None,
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
