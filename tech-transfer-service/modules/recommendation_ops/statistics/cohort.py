"""统一推荐请求群体（Cohort）选择、去重与公共归因 CTE 构造（Phase P9-Chart-R1-Hotfix）。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from modules.recommendation_ops.statistics.time_window import BusinessTimeWindow

COMPLETED_STATUSES = ("completed", "done", "succeeded", "success")
FAILED_STATUSES = ("failed", "error")
TIMEOUT_STATUSES = ("timeout",)

# 与 core.recommendation_facts.extract_valid_card_refs 严格等价的 SQL JSONB 谓词
VALID_CARD_SQL_PREDICATE = (
    "jsonb_typeof(card) = 'object' "
    "AND card->>'card_type' IN ('achievement', 'demand') "
    "AND jsonb_typeof(card->'id') = 'number' "
    "AND card->>'id' ~ '^[1-9][0-9]*$'"
)


def effective_completed_sql(alias: str = "c", observed_expr: str = "%s::timestamptz") -> str:
    """时间感知的完成状态判定谓词：
    - `completed_at <= observed_at` 且 `completed_at >= event_at`：有效完成；
    - `completed_at > observed_at`：未来完成，在当前观察快照中不得提前计为已完成；
    - `completed_at < event_at`：非法倒挂完成时间，排除；
    - `completed_at IS NULL`：历史兼容记录，保留完成语义。
    """
    completed_in_sql = ", ".join(f"'{s}'" for s in COMPLETED_STATUSES)
    return (
        f"({alias}.raw_status IN ({completed_in_sql}) "
        f"AND ({alias}.completed_at IS NULL "
        f"OR ({alias}.completed_at >= {alias}.event_at AND {alias}.completed_at <= {observed_expr})))"
    )


def normalize_status(raw_status: str | None, result_count: int) -> str:
    """将历史/当前状态字段归一化为标准推荐状态。"""
    s = (raw_status or "").strip().lower()
    if s in ("queued", "pending"):
        return "queued"
    if s == "running":
        return "running"
    if s in COMPLETED_STATUSES:
        return "completed" if result_count > 0 else "no_results"
    if s in FAILED_STATUSES:
        return "failed"
    if s in TIMEOUT_STATUSES:
        return "timeout"
    return s or "unknown"


def _regclass_exists(cur: Any, table_name: str) -> bool:
    """探测表是否存在；仅依赖标准游标接口，不识别测试框架类型。"""
    cur.execute(f"SELECT to_regclass('{table_name}') AS rel")
    row = cur.fetchone()
    if isinstance(row, dict):
        return bool(row.get("rel"))
    return False


def detect_cohort_sources(cur: Any) -> tuple[bool, bool]:
    """返回 `(has_fact_table, has_turn_table)`。"""
    use_fact = _regclass_exists(cur, "ai_recommendation_fact")
    use_turn = _regclass_exists(cur, "ai_chat_turn")
    return use_fact, use_turn


def resolve_cohort_source(use_fact: bool, use_turn: bool) -> str:
    """将双表探测结果映射为明确的数据源完整度状态。"""
    if use_fact and use_turn:
        return "complete"
    if use_fact:
        return "fact_only"
    if use_turn:
        return "legacy_only"
    return "unavailable"


def build_unified_cohort_cte(
    *,
    use_fact: bool,
    use_turn: bool,
    window: BusinessTimeWindow,
    scene: str | None = None,
    strategy_version: str | None = None,
    taxonomy_version: str | None = None,
) -> tuple[str, list[Any]]:
    """构造去重后的统一推荐请求群体 CTE SQL 及参数。

    去重优先级：
    1. 优先读取 `ai_recommendation_fact`（即使聊天记录已清空仍保留统计事实）；
    2. 补充仅存在于 `ai_chat_turn` 且在事实表中尚无对应 `recommendation_id` 的历史/在途记录；
    3. 对于无 `recommendation_id` 的极早期历史记录，生成稳定 `legacy-turn:<id>` 群体键，不与归因表误关联。
    """
    filter_parts: list[str] = []
    filter_params: list[Any] = []
    for column, value in (
        ("scene", scene),
        ("strategy_version", strategy_version),
        ("taxonomy_version", taxonomy_version),
    ):
        if value:
            filter_parts.append(f"{column} = %s")
            filter_params.append(str(value).strip())

    fact_select = ""
    fact_params: list[Any] = []
    if use_fact:
        fact_where = [
            "f.recommended_at >= %s",
            "f.recommended_at < %s",
            *(f"f.{p}" for p in filter_parts),
        ]
        fact_select = f"""
            SELECT
                f.recommendation_id AS cohort_key,
                f.recommendation_id,
                f.user_id,
                LOWER(TRIM(COALESCE(f.status, ''))) AS raw_status,
                f.valid_cards AS cards,
                f.recommended_at AS event_at,
                f.completed_at,
                NULL::timestamptz AS legacy_updated_at,
                'fact'::text AS data_source
            FROM ai_recommendation_fact f
            WHERE {" AND ".join(fact_where)}
        """
        fact_params = [window.start_at_utc, window.end_at_utc, *filter_params]

    turn_select = ""
    turn_params: list[Any] = []
    if use_turn:
        turn_where = [
            "t.created_at >= %s",
            "t.created_at < %s",
            *(f"t.{p}" for p in filter_parts),
        ]
        if use_fact:
            turn_where.append(
                "(t.recommendation_id IS NULL OR NOT EXISTS ("
                "SELECT 1 FROM ai_recommendation_fact f2 WHERE f2.recommendation_id = t.recommendation_id"
                "))"
            )
        turn_select = f"""
            SELECT
                COALESCE(t.recommendation_id, 'legacy-turn:' || t.id::text) AS cohort_key,
                t.recommendation_id,
                t.user_id,
                LOWER(TRIM(COALESCE(t.status, ''))) AS raw_status,
                t.cards,
                t.created_at AS event_at,
                t.completed_at,
                t.updated_at AS legacy_updated_at,
                'turn'::text AS data_source
            FROM ai_chat_turn t
            WHERE {" AND ".join(turn_where)}
        """
        turn_params = [window.start_at_utc, window.end_at_utc, *filter_params]

    if use_fact and use_turn:
        return f"{fact_select}\nUNION ALL\n{turn_select}", [*fact_params, *turn_params]
    if use_fact:
        return fact_select, fact_params
    if use_turn:
        return turn_select, turn_params
    return (
        """
        SELECT
            NULL::text AS cohort_key,
            NULL::text AS recommendation_id,
            NULL::bigint AS user_id,
            ''::text AS raw_status,
            '[]'::jsonb AS cards,
            NULL::timestamptz AS event_at,
            NULL::timestamptz AS completed_at,
            NULL::timestamptz AS legacy_updated_at,
            'none'::text AS data_source
        WHERE FALSE
        """,
        [],
    )


def build_attribution_ctes(
    cohort_sql: str,
    *,
    include_impressions: bool = True,
    include_clicks: bool = True,
    include_cooperations: bool = True,
) -> list[str]:
    """构造推荐概览与转化漏斗共用的归因 CTE 列表，保证严格前置事件顺序与时间边界一致。"""
    completed_pred = effective_completed_sql("c", "b.observed_at")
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
            WHERE {completed_pred}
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

    if include_impressions:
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

    if include_impressions and include_clicks:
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

    if include_impressions and include_clicks and include_cooperations:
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

    return ctes
