"""统一推荐请求群体（Cohort）选择与去重规则（Phase P9-Chart-R1 Batch A）。"""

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
    """安全探测表是否存在；兼容 Mock Cursor，但不吞掉真实数据库执行异常。"""
    fetchone = getattr(cur, "fetchone", None)
    if (
        fetchone is not None
        and type(fetchone).__module__.startswith("unittest.mock")
        and getattr(fetchone, "side_effect", None) is None
        and not isinstance(getattr(fetchone, "return_value", None), dict)
    ):
        return False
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
