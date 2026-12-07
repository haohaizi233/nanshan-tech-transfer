"""技术成果转化线索来源核验与可信归因解析器（Phase P5-P8-R2 Batch B / B01）。"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from core.errors import bad_request, conflict, forbidden, not_found
from modules.transfer_ops.authz import verify_linked_content, verify_linked_cooperation

if TYPE_CHECKING:
    from core.resource_scope import ResourceScope


def _parse_optional_int(val: Any, field_name: str) -> int | None:
    if val is None or val == "":
        return None
    try:
        num = int(val)
    except (TypeError, ValueError):
        raise bad_request(f"{field_name} 必须为正整数") from None
    if num <= 0:
        raise bad_request(f"{field_name} 必须为正整数")
    return num


def _card_matches_target(cards: Any, ach_id: int | None, dmd_id: int | None) -> bool:
    if not isinstance(cards, list):
        return False
    for card in cards:
        if not isinstance(card, dict):
            continue
        ctype = str(card.get("type") or card.get("targetType") or "").strip().lower()
        raw_id = card.get("id") if card.get("id") is not None else card.get("targetId")
        try:
            cid = int(raw_id)
        except (TypeError, ValueError):
            continue
        if ach_id is not None and ctype == "achievement" and cid == ach_id:
            return True
        if dmd_id is not None and ctype == "demand" and cid == dmd_id:
            return True
    return False


def _match_results_contain(results: Any, target_type: str, target_id: int) -> bool:
    if isinstance(results, str):
        try:
            results = json.loads(results)
        except ValueError:
            return False
    if not isinstance(results, list):
        return False
    for row in results:
        if not isinstance(row, dict):
            continue
        raw_id = row.get("targetId") if row.get("targetId") is not None else row.get("id")
        raw_type = str(row.get("targetType") or target_type).strip()
        try:
            if raw_type == target_type and int(raw_id) == int(target_id):
                return True
        except (TypeError, ValueError):
            continue
    return False


def resolve_and_verify_lead_source(
    cur: Any,
    scope: ResourceScope,
    body: dict[str, Any],
    *,
    org_id: int | None,
) -> dict[str, Any]:
    """在数据库事务内校验线索来源真实性、访问权限及目标资源一致性，返回可信归因元数据。"""
    source_type = str(body.get("sourceType") or "manual").strip()
    if source_type not in {"manual", "ai_recommendation", "cooperation_intent", "bidirectional_match"}:
        raise bad_request("不支持的线索来源类型")

    ach_id = _parse_optional_int(body.get("achievementId"), "achievementId")
    dmd_id = _parse_optional_int(body.get("demandId"), "demandId")
    source_id = _parse_optional_int(body.get("sourceId"), "sourceId")
    rec_id = str(body.get("recommendationId") or "").strip()[:64] or None

    if ach_id is not None:
        verify_linked_content(cur, scope, "achievement", ach_id)
    if dmd_id is not None:
        verify_linked_content(cur, scope, "demand", dmd_id)

    if source_type == "manual":
        if rec_id is not None or source_id is not None:
            raise bad_request("人工创建线索不允许附带 recommendationId 或 sourceId")
        return {
            "sourceType": "manual",
            "sourceId": None,
            "recommendationId": None,
            "achievementId": ach_id,
            "demandId": dmd_id,
            "attributionChannel": "manual",
            "attributionVerified": True,
        }

    if source_type == "ai_recommendation":
        if not rec_id:
            raise bad_request("AI 推荐线索必须提供有效的 recommendationId")
        if ach_id is None and dmd_id is None:
            raise bad_request("AI 推荐线索必须关联具体的成果或需求")

        cur.execute(
            """
            SELECT recommendation_id, user_id, status, valid_cards, recommended_at
              FROM ai_recommendation_fact
             WHERE recommendation_id = %s
             FOR SHARE
            """,
            (rec_id,),
        )
        fact = cur.fetchone()
        if not fact:
            raise not_found("关联的 AI 推荐记录不存在")
        if fact.get("status") not in ("completed", "done", "succeeded", "ready"):
            raise conflict("关联的 AI 推荐记录尚未完成或已失效")

        rec_uid = fact.get("user_id")
        if not scope.is_platform_wide:
            if scope.data_scope == "self" and rec_uid != scope.user_id:
                raise forbidden("无权将他人 AI 推荐记录归因为本人线索")
            if scope.data_scope == "org" and rec_uid is not None and rec_uid != scope.user_id:
                if not scope.organization_ids:
                    raise forbidden("当前机构管理员未绑定有效机构")
                ph = ",".join(["%s"] * len(scope.organization_ids))
                cur.execute(
                    f"""
                    SELECT 1 FROM organization_membership
                     WHERE user_id = %s AND status = 'active' AND org_id IN ({ph})
                     LIMIT 1
                    """,
                    [rec_uid, *scope.organization_ids],
                )
                if not cur.fetchone():
                    raise forbidden("无权关联非本机构成员的 AI 推荐记录")

        if not _card_matches_target(fact.get("valid_cards"), ach_id, dmd_id):
            raise bad_request("AI 推荐记录中不包含线索指定的成果或需求")

        return {
            "sourceType": "ai_recommendation",
            "sourceId": source_id,
            "recommendationId": rec_id,
            "achievementId": ach_id,
            "demandId": dmd_id,
            "attributionChannel": "ai_recommendation",
            "attributionVerified": True,
        }

    if source_type == "cooperation_intent":
        if source_id is None:
            raise bad_request("合作意向线索必须提供有效的 sourceId")
        coop = verify_linked_cooperation(cur, scope, source_id)
        t_type = str(coop.get("target_type") or "")
        t_id = int(coop.get("target_id"))
        if t_type == "achievement":
            if ach_id is not None and ach_id != t_id:
                raise bad_request("线索关联成果与合作意向目标不一致")
            ach_id = t_id
        elif t_type == "demand":
            if dmd_id is not None and dmd_id != t_id:
                raise bad_request("线索关联需求与合作意向目标不一致")
            dmd_id = t_id

        cur.execute(
            "SELECT recommendation_id FROM ai_cooperation_attribution WHERE cooperation_id = %s LIMIT 1",
            (source_id,),
        )
        attr = cur.fetchone()
        if attr and attr.get("recommendation_id"):
            resolved_rec = str(attr["recommendation_id"])
            channel = "ai_recommendation"
        else:
            if rec_id is not None:
                raise bad_request("该合作意向未记录 AI 推荐归因，禁止伪造 recommendationId")
            resolved_rec = None
            channel = "organic"

        return {
            "sourceType": "cooperation_intent",
            "sourceId": source_id,
            "recommendationId": resolved_rec,
            "achievementId": ach_id,
            "demandId": dmd_id,
            "attributionChannel": channel,
            "attributionVerified": True,
        }

    # bidirectional_match
    if source_id is None:
        raise bad_request("双向智能匹配线索必须提供有效的匹配任务 sourceId")
    if rec_id is not None:
        raise bad_request("双向智能匹配线索不允许附带 recommendationId")

    cur.execute("SELECT * FROM bidirectional_match_task WHERE id = %s FOR SHARE", (source_id,))
    task = cur.fetchone()
    if not task:
        raise not_found("关联的双向匹配任务不存在")
    if task.get("status") != "completed":
        raise conflict("仅已完成的双向匹配任务允许转化为线索")

    if not scope.is_platform_wide:
        t_org = task.get("org_id")
        if scope.data_scope == "org":
            if t_org is None or int(t_org) not in scope.organization_ids:
                raise forbidden("无权访问其他机构的双向匹配任务")
        elif task.get("actor_user_id") != scope.user_id:
            raise forbidden("无权访问他人的双向匹配任务")

    task_src_type = str(task.get("source_type") or "")
    task_src_id = int(task.get("source_id"))
    if task_src_type == "achievement":
        if ach_id is not None and ach_id != task_src_id:
            raise bad_request("线索关联成果与双向匹配任务源成果不一致")
        ach_id = task_src_id
        if dmd_id is None or not _match_results_contain(task.get("results_json"), "demand", dmd_id):
            raise bad_request("双向匹配任务结果中不包含指定需求")
    elif task_src_type == "demand":
        if dmd_id is not None and dmd_id != task_src_id:
            raise bad_request("线索关联需求与双向匹配任务源需求不一致")
        dmd_id = task_src_id
        if ach_id is None or not _match_results_contain(task.get("results_json"), "achievement", ach_id):
            raise bad_request("双向匹配任务结果中不包含指定成果")

    return {
        "sourceType": "bidirectional_match",
        "sourceId": source_id,
        "recommendationId": None,
        "achievementId": ach_id,
        "demandId": dmd_id,
        "attributionChannel": "bidirectional_match",
        "attributionVerified": True,
    }
