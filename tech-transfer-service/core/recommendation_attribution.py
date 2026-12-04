"""Verify recommendation evidence before recording customer activity."""

from typing import Any

from core.errors import bad_request, not_found
from modules.ai.recommendation_facts import fact_table_exists


def resolve_recommendation(cur: Any, user_id: int, ref_id: str | None) -> dict[str, Any]:
    ref = (ref_id or "").strip()
    if not ref:
        raise bad_request("缺少有效的推荐标识")
    rows: list[dict[str, Any]] = []
    if fact_table_exists(cur):
        cur.execute(
            """
            SELECT NULL::bigint AS id, turn_id, recommendation_id, valid_cards AS cards, scene, status
            FROM ai_recommendation_fact
            WHERE user_id = %s AND (recommendation_id = %s OR turn_id = %s)
            LIMIT 2
            """,
            (user_id, ref, ref),
        )
        rows = cur.fetchall() or []
    if not rows:
        cur.execute(
            """
            SELECT id, turn_id, recommendation_id, cards, scene, status
            FROM ai_chat_turn
            WHERE user_id = %s AND (turn_id = %s OR recommendation_id = %s)
            LIMIT 2
            """,
            (user_id, ref, ref),
        )
        rows = cur.fetchall() or []
    if not rows:
        raise not_found("推荐记录不存在或无权归因")
    if len(rows) != 1:
        raise bad_request("推荐标识不唯一")
    row = rows[0]
    if row["status"] != "succeeded" or not row.get("recommendation_id"):
        raise bad_request("推荐记录缺少有效的完成证据")
    return dict(row)


def recommendation_cards(row: dict[str, Any]) -> set[tuple[str, int]]:
    cards = row.get("cards")
    if not isinstance(cards, list):
        return set()
    return {
        (card["card_type"], card["id"])
        for card in cards
        if isinstance(card, dict)
        and card.get("card_type") in ("achievement", "demand")
        and type(card.get("id")) is int
        and card["id"] > 0
    }


def require_recommendation_card(
    cur: Any,
    user_id: int,
    ref_id: str | None,
    target_type: str,
    target_id: int,
    *,
    turn_id: str | None = None,
) -> dict[str, Any]:
    row = resolve_recommendation(cur, user_id, ref_id or turn_id)
    if ref_id and (ref_id.strip() != row["recommendation_id"] and turn_id):
        raise bad_request("推荐标识与对话回合不一致")
    if turn_id and turn_id.strip() != row["turn_id"]:
        raise bad_request("推荐标识与对话回合不一致")
    if (target_type, target_id) not in recommendation_cards(row):
        raise bad_request("目标卡片不属于当前推荐结果")
    return row


def insert_card_impression(
    cur: Any,
    row: dict[str, Any],
    user_id: int,
    target_type: str,
    target_id: int,
    position: int,
    client_source: str,
) -> None:
    cur.execute(
        """INSERT INTO ai_recommendation_impression
           (recommendation_id, user_id, target_type, target_id, position, scene, client_source)
           VALUES (%s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (recommendation_id, user_id, target_type, target_id) DO NOTHING""",
        (
            row["recommendation_id"],
            user_id,
            target_type,
            target_id,
            position,
            row.get("scene") or "chat",
            client_source,
        ),
    )
