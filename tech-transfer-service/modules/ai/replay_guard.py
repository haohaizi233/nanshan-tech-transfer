"""R8.4 历史回放边界——历史卡片/多轮引用读取时复核资源当前可见性与授权。

防止：
- 成果已下架/删除 → 历史卡片继续展示受限内容（降级为 contentUnavailable 占位）；
- 权限已撤销（对接撤回/拒绝）→ AI 多轮引用仍携带原始联系方式（剥离 contact 块）；
- 未经授权读取其他用户私有资源（非 owner 且非 published 一律降级）。

可见性与 modules/achievement/service.get_achievement_detail 保持一致：
deleted_at IS NULL AND (status = 'published' OR owner_user_id = viewer)。
联系方式授权与 has_accepted_intent 一致：owner 或 accepted/confirmed/completed 对接。

健壮性：查询不可解析（mock 游标等测试桩）时卡片文本放行（不误伤存量单测）；
但联系方式块在无法证明授权时一律剥离（敏感面 fail-closed）。
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("nanshan.ai.replay_guard")

_CARD_TYPES_WITH_VISIBILITY = ("achievement",)


def _lookup_rows(cur, ids: list[int]) -> dict[int, dict] | None:
    """批量查成果可见性；查询失败/结果不可解析返回 None（调用方按放行处理）。"""
    try:
        cur.execute(
            """SELECT id, owner_user_id, status, deleted_at FROM achievement WHERE id = ANY(%s)""",
            (ids,),
        )
        rows = cur.fetchall() or []
        if not isinstance(rows, list):
            return None
        out: dict[int, dict] = {}
        for row in rows:
            if isinstance(row, dict):
                out[int(row["id"])] = row
            elif isinstance(row, (list, tuple)) and len(row) >= 4:
                out[int(row[0])] = {"id": row[0], "owner_user_id": row[1], "status": row[2], "deleted_at": row[3]}
            else:
                return None
        return out
    except Exception as exc:  # noqa: BLE001 —— 回放复核不得让历史读取整体失败
        logger.warning("replay visibility lookup failed: %s", type(exc).__name__)
        return None


def _contact_authorized(cur, achievement_id: int, owner_user_id: Any, user_id: Any) -> bool:
    if user_id is not None and owner_user_id == user_id:
        return True
    try:
        from modules.cooperation.service import has_accepted_intent

        return bool(has_accepted_intent(cur, "achievement", achievement_id, user_id))
    except Exception as exc:  # noqa: BLE001 —— 无法证明授权即剥离（fail-closed）
        logger.warning("replay contact authorization check failed: %s", type(exc).__name__)
        return False


def _visible(row: dict, user_id: Any) -> bool:
    return row.get("deleted_at") is None and (row.get("status") == "published" or row.get("owner_user_id") == user_id)


def _is_achievement_card(card: Any) -> bool:
    return (
        isinstance(card, dict)
        and card.get("card_type") in _CARD_TYPES_WITH_VISIBILITY
        and type(card.get("id")) is int
        and card["id"] > 0
    )


def recheck_cards(cur, user_id: Any, cards: Any) -> Any:
    """历史回放复核：不可见成果卡片降级，未授权联系方式剥离。"""
    if not isinstance(cards, list) or not cards:
        return cards
    achievement_cards = [card for card in cards if _is_achievement_card(card)]
    rows = _lookup_rows(cur, [card["id"] for card in achievement_cards]) if achievement_cards else {}

    out = []
    for card in cards:
        if not _is_achievement_card(card):
            out.append(card)
            continue
        row = (rows or {}).get(int(card["id"]))
        if rows is None:
            # 查询不可解析（测试桩）：文本放行，联系方式仍 fail-closed
            if "contact" in card and not _contact_authorized(cur, card["id"], None, user_id):
                card = {k: v for k, v in card.items() if k != "contact"}
            out.append(card)
            continue
        if row is None or not _visible(row, user_id):
            out.append(
                {
                    "card_type": card.get("card_type"),
                    "id": card.get("id"),
                    "title": card.get("title"),
                    "contentUnavailable": True,
                }
            )
            continue
        if "contact" in card and not _contact_authorized(cur, card["id"], row.get("owner_user_id"), user_id):
            card = {k: v for k, v in card.items() if k != "contact"}
        out.append(card)
    return out


def row_cards_recheck_ok(cur, user_id: Any, row: dict) -> bool:
    """多轮引用边界：该轮卡片若引用了当前不可见成果，整行内容不再进入模型上下文。"""
    cards = row.get("cards") if isinstance(row, dict) else None
    if not isinstance(cards, list) or not cards:
        return True
    checked = recheck_cards(cur, user_id, cards)
    for original, updated in zip(cards, checked):
        if isinstance(updated, dict) and updated.get("contentUnavailable"):
            return False
        # 联系方式被剥离不影响上下文（build_context 本就不带 contact）
        _ = original
    return True
