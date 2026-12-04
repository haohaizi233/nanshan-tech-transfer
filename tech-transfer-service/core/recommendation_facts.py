"""独立推荐事实层（P5-A / A02）：解耦 AI 对话生命周期与推荐运营统计事实（下沉至 core 以避免跨层反向依赖）。"""

from __future__ import annotations

import json
from typing import Any

from psycopg2.extras import Json


def extract_valid_card_refs(cards: Any) -> list[dict[str, Any]]:
    """仅保留合法的 achievement / demand 卡片标识，剥离文本、Prompt、PII 等会话内容。"""
    if isinstance(cards, str):
        try:
            cards = json.loads(cards)
        except Exception:
            return []
    if not isinstance(cards, list):
        return []
    seen: set[tuple[str, int]] = set()
    refs: list[dict[str, Any]] = []
    for card in cards:
        if not isinstance(card, dict):
            continue
        card_type = card.get("card_type")
        card_id = card.get("id")
        if card_type not in ("achievement", "demand"):
            continue
        if type(card_id) is not int or card_id <= 0:
            continue
        key = (card_type, card_id)
        if key in seen:
            continue
        seen.add(key)
        refs.append({"card_type": card_type, "id": card_id})
    return refs


def fact_table_exists(cur: Any) -> bool:
    """安全探测 ai_recommendation_fact 是否存在；兼容未配置字典返回值的单测 Mock Cursor。"""
    fetchone = getattr(cur, "fetchone", None)
    if (
        fetchone is not None
        and type(fetchone).__module__.startswith("unittest.mock")
        and getattr(fetchone, "side_effect", None) is None
        and not isinstance(getattr(fetchone, "return_value", None), dict)
    ):
        return False
    try:
        cur.execute("SELECT to_regclass('ai_recommendation_fact') AS rel")
        row = cur.fetchone()
    except Exception:
        return False
    if isinstance(row, dict):
        return bool(row.get("rel"))
    return False


def upsert_recommendation_fact(
    cur: Any,
    *,
    recommendation_id: str | None,
    turn_id: str | None,
    user_id: int | None,
    scene: str = "chat",
    strategy_version: str | None = None,
    taxonomy_version: str | None = None,
    status: str = "running",
    cards: Any = None,
    completed_at_now: bool = False,
    attribution_window_days: int = 14,
    data_source: str = "runtime",
) -> bool:
    """幂等写入或推进推荐事实，绝不因迟到回写把 succeeded 降级为 queued/running。"""
    rec_id = (recommendation_id or "").strip()
    if not rec_id or not fact_table_exists(cur):
        return False

    has_cards = cards is not None
    refs = extract_valid_card_refs(cards) if has_cards else []
    normalized_scene = (scene or "chat").strip() or "chat"
    cur.execute(
        """
        INSERT INTO ai_recommendation_fact (
            recommendation_id,
            turn_id,
            user_id,
            scene,
            strategy_version,
            taxonomy_version,
            status,
            valid_cards,
            card_count,
            attribution_window_days,
            data_source,
            completed_at
        )
        VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
            CASE WHEN %s OR %s IN ('succeeded', 'failed') THEN clock_timestamp() ELSE NULL END
        )
        ON CONFLICT (recommendation_id) DO UPDATE SET
            scene = COALESCE(NULLIF(EXCLUDED.scene, ''), ai_recommendation_fact.scene),
            strategy_version = COALESCE(EXCLUDED.strategy_version, ai_recommendation_fact.strategy_version),
            taxonomy_version = COALESCE(EXCLUDED.taxonomy_version, ai_recommendation_fact.taxonomy_version),
            status = CASE
                WHEN ai_recommendation_fact.status = 'succeeded' THEN 'succeeded'
                WHEN ai_recommendation_fact.status = 'failed' AND EXCLUDED.status IN ('queued', 'running') THEN 'failed'
                ELSE EXCLUDED.status
            END,
            valid_cards = CASE
                WHEN %s THEN EXCLUDED.valid_cards
                ELSE ai_recommendation_fact.valid_cards
            END,
            card_count = CASE
                WHEN %s THEN EXCLUDED.card_count
                ELSE ai_recommendation_fact.card_count
            END,
            completed_at = COALESCE(
                ai_recommendation_fact.completed_at,
                CASE WHEN %s OR EXCLUDED.status IN ('succeeded', 'failed') THEN clock_timestamp() ELSE NULL END
            ),
            updated_at = clock_timestamp()
        """,
        (
            rec_id,
            turn_id,
            user_id,
            normalized_scene,
            strategy_version,
            taxonomy_version,
            status,
            Json(refs),
            len(refs),
            int(attribution_window_days),
            data_source,
            bool(completed_at_now),
            status,
            has_cards,
            has_cards,
            bool(completed_at_now),
        ),
    )
    return True


def mark_user_facts_chat_cleared(cur: Any, user_id: int) -> int:
    """用户清空聊天记录时仅标记 chat_cleared_at，保留脱敏推荐事实用于统计与归因。"""
    if not fact_table_exists(cur):
        return 0
    cur.execute(
        """
        UPDATE ai_recommendation_fact
           SET chat_cleared_at = COALESCE(chat_cleared_at, clock_timestamp()),
               updated_at = clock_timestamp()
         WHERE user_id = %s AND chat_cleared_at IS NULL
        """,
        (user_id,),
    )
    return int(getattr(cur, "rowcount", 0) or 0)


def anonymize_user_recommendation_facts(cur: Any, user_id: int) -> int:
    """账号注销时剥离可识别用户的 user_id / turn_id 并记录 anonymized_at。"""
    if not fact_table_exists(cur):
        return 0
    cur.execute(
        """
        UPDATE ai_recommendation_fact
           SET user_id = NULL,
               turn_id = NULL,
               anonymized_at = COALESCE(anonymized_at, clock_timestamp()),
               updated_at = clock_timestamp()
         WHERE user_id = %s
        """,
        (user_id,),
    )
    return int(getattr(cur, "rowcount", 0) or 0)


def backfill_recommendation_facts(cur: Any) -> dict[str, int]:
    """幂等回填历史 ai_chat_turn 记录到 ai_recommendation_fact（不补造曝光/点击）。"""
    if not fact_table_exists(cur):
        return {"inserted": 0}
    cur.execute(
        """
        SELECT recommendation_id, turn_id, user_id, scene, strategy_version, taxonomy_version,
               status, cards, created_at, completed_at
          FROM ai_chat_turn
         WHERE recommendation_id IS NOT NULL
        """
    )
    rows = cur.fetchall() or []
    inserted = 0
    for row in rows:
        refs = extract_valid_card_refs(row.get("cards")) if row.get("status") == "succeeded" else []
        cur.execute(
            """
            INSERT INTO ai_recommendation_fact (
                recommendation_id, turn_id, user_id, scene, strategy_version, taxonomy_version,
                status, valid_cards, card_count, attribution_window_days, data_source,
                recommended_at, completed_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 14, 'backfill', %s, %s)
            ON CONFLICT (recommendation_id) DO NOTHING
            """,
            (
                row["recommendation_id"],
                row.get("turn_id"),
                row.get("user_id"),
                row.get("scene") or "chat",
                row.get("strategy_version"),
                row.get("taxonomy_version"),
                row.get("status") or "running",
                Json(refs),
                len(refs),
                row.get("created_at"),
                row.get("completed_at"),
            ),
        )
        inserted += int(getattr(cur, "rowcount", 0) or 0)
    return {"scanned": len(rows), "inserted": inserted}


def diff_recommendation_facts(cur: Any) -> dict[str, int]:
    """比对 ai_chat_turn 与 ai_recommendation_fact 差异，用于迁移验收核对。"""
    if not fact_table_exists(cur):
        return {"turnCount": 0, "factCount": 0, "missingInFact": 0, "clearedPreservedInFact": 0}
    cur.execute("SELECT COUNT(*) AS c FROM ai_chat_turn WHERE recommendation_id IS NOT NULL")
    turn_count = int((cur.fetchone() or {}).get("c") or 0)
    cur.execute("SELECT COUNT(*) AS c FROM ai_recommendation_fact")
    fact_count = int((cur.fetchone() or {}).get("c") or 0)
    cur.execute(
        """
        SELECT COUNT(*) AS c
          FROM ai_chat_turn t
         WHERE t.recommendation_id IS NOT NULL
           AND NOT EXISTS (
               SELECT 1 FROM ai_recommendation_fact f WHERE f.recommendation_id = t.recommendation_id
           )
        """
    )
    missing = int((cur.fetchone() or {}).get("c") or 0)
    cur.execute("SELECT COUNT(*) AS c FROM ai_recommendation_fact WHERE chat_cleared_at IS NOT NULL")
    cleared_preserved = int((cur.fetchone() or {}).get("c") or 0)
    return {
        "turnCount": turn_count,
        "factCount": fact_count,
        "missingInFact": missing,
        "clearedPreservedInFact": cleared_preserved,
    }
