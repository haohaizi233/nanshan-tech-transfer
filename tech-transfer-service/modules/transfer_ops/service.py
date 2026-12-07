"""技术经理工作台、双向匹配、项目里程碑、机构画像、智能提醒门控与全链路漏斗（Phase P7 / P5-P8-R1 Batch A 加固）。"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from psycopg2.errors import UniqueViolation

from core.errors import bad_request, conflict, forbidden, not_found
from core.resource_scope import build_scope_filter
from db import get_cursor
from modules.audit.service import record as audit_record
from modules.notification.service import emit_notification
from modules.transfer_ops.authz import (
    assert_lead_access,
    assert_manager_assignable,
    assert_milestone_access,
    assert_org_writable,
    assert_project_access,
    resolve_transfer_scope,
    verify_linked_content,
    verify_linked_cooperation,
    verify_linked_lead,
)
from modules.transfer_ops.source_resolver import resolve_and_verify_lead_source

LEAD_TRANSITIONS: dict[str, set[str]] = {
    "new": {"contacted", "closed_lost"},
    "contacted": {"evaluating", "closed_lost"},
    "evaluating": {"negotiating", "closed_lost"},
    "negotiating": {"project_converted", "closed_won", "closed_lost"},
    "project_converted": {"closed_won", "closed_lost"},
    "closed_won": set(),
    "closed_lost": set(),
}

PROJECT_TRANSITIONS: dict[str, set[str]] = {
    "initiated": {"diligence", "terminated"},
    "diligence": {"contracting", "terminated"},
    "contracting": {"executing", "terminated"},
    "executing": {"completed", "terminated"},
    "completed": set(),
    "terminated": set(),
}

_VALID_PRIORITIES = {"low", "normal", "high", "urgent"}
_VALID_MILESTONE_STATUSES = {"pending", "in_progress", "completed", "blocked"}
_FUNNEL_STAGES = ("exposure", "click", "lead", "cooperation", "project", "closed_won")


def validate_lead_transition(from_stage: str, to_stage: str) -> None:
    if from_stage not in LEAD_TRANSITIONS:
        raise bad_request(f"未知线索阶段: {from_stage}")
    if to_stage not in LEAD_TRANSITIONS[from_stage]:
        raise conflict(f"线索状态不允许从 {from_stage} 流转到 {to_stage}")


def validate_project_transition(from_status: str, to_status: str) -> None:
    if from_status not in PROJECT_TRANSITIONS:
        raise bad_request(f"未知项目状态: {from_status}")
    if to_status not in PROJECT_TRANSITIONS[from_status]:
        raise conflict(f"项目状态不允许从 {from_status} 流转到 {to_status}")


def _iso(val: Any) -> Any:
    return val.isoformat() if hasattr(val, "isoformat") else val


def _format_lead(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "sourceType": row.get("source_type") or "manual",
        "sourceId": row.get("source_id"),
        "recommendationId": row.get("recommendation_id"),
        "achievementId": row.get("achievement_id"),
        "demandId": row.get("demand_id"),
        "orgId": row.get("org_id"),
        "managerUserId": row.get("manager_user_id"),
        "priority": row.get("priority") or "normal",
        "stage": row.get("stage") or "new",
        "nextFollowupAt": _iso(row.get("next_followup_at")),
        "summary": row.get("summary") or "",
        "attributionChannel": row.get("attribution_channel") or "unverified",
        "attributionVerified": bool(row.get("attribution_verified")),
        "version": int(row.get("version") or 1),
        "createdAt": _iso(row.get("created_at")),
        "updatedAt": _iso(row.get("updated_at")),
    }


def _format_project(row: dict[str, Any]) -> dict[str, Any]:
    amt = row.get("contract_amount_wan")
    return {
        "id": row["id"],
        "leadId": row.get("lead_id"),
        "cooperationIntentId": row.get("cooperation_intent_id"),
        "title": row["title"],
        "achievementId": row.get("achievement_id"),
        "demandId": row.get("demand_id"),
        "orgId": row.get("org_id"),
        "managerUserId": row.get("manager_user_id"),
        "status": row["status"],
        "contractAmountWan": float(amt) if amt is not None else None,
        "riskLevel": row.get("risk_level") or "low",
        "riskNotes": row.get("risk_notes") or "",
        "createdAt": _iso(row.get("created_at")),
        "updatedAt": _iso(row.get("updated_at")),
    }


def _format_milestone(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "projectId": row["project_id"],
        "title": row["title"],
        "dueAt": _iso(row.get("due_at")),
        "status": row["status"],
        "deliverableSummary": row.get("deliverable_summary") or "",
        "completedAt": _iso(row.get("completed_at")),
        "createdAt": _iso(row.get("created_at")),
    }


def create_lead(actor: dict[str, Any], body: dict[str, Any], request_id: str | None = None) -> dict[str, Any]:
    source_type = str(body.get("sourceType") or "manual").strip()
    if source_type not in {"cooperation_intent", "ai_recommendation", "manual", "bidirectional_match"}:
        raise bad_request("不支持的线索来源类型")
    priority = str(body.get("priority") or "normal").strip()
    if priority not in _VALID_PRIORITIES:
        raise bad_request("非法优先级")
    summary = str(body.get("summary") or "").strip()[:1000]
    if not summary:
        raise bad_request("线索摘要不能为空")

    scope = resolve_transfer_scope(actor)
    with get_cursor(commit=True) as cur:
        org_id = assert_org_writable(cur, scope, body.get("orgId"))
        manager_id = assert_manager_assignable(cur, scope, int(body.get("managerUserId") or scope.user_id), org_id)
        resolved = resolve_and_verify_lead_source(cur, scope, body, org_id=org_id)

        cur.execute(
            """
            INSERT INTO transfer_lead (
                source_type, source_id, recommendation_id, achievement_id, demand_id,
                org_id, manager_user_id, priority, stage, next_followup_at, summary,
                attribution_channel, attribution_verified
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'new', %s, %s, %s, %s)
            RETURNING *
            """,
            (
                resolved["sourceType"],
                resolved["sourceId"],
                resolved["recommendationId"],
                resolved["achievementId"],
                resolved["demandId"],
                org_id,
                manager_id,
                priority,
                body.get("nextFollowupAt"),
                summary,
                resolved["attributionChannel"],
                resolved["attributionVerified"],
            ),
        )
        row = cur.fetchone()
        audit_record(
            "transfer_lead.create",
            "transfer_lead",
            resource_id=row["id"],
            actor_user_id=scope.user_id,
            actor_user_no=actor.get("userNo", ""),
            details={
                "sourceType": resolved["sourceType"],
                "attributionChannel": resolved["attributionChannel"],
                "attributionVerified": resolved["attributionVerified"],
                "priority": priority,
                "orgId": org_id,
            },
            request_id=request_id,
            cur=cur,
        )
    return _format_lead(row)


def list_leads(args: dict[str, Any], scope_actor: dict[str, Any]) -> dict[str, Any]:
    scope = resolve_transfer_scope(scope_actor)
    page = max(1, int(args.get("page") or 1))
    page_size = max(1, min(50, int(args.get("pageSize") or 20)))

    scope_sql, scope_params = build_scope_filter(scope, "org_id", owner_column="manager_user_id")
    where = [scope_sql]
    params: list[Any] = list(scope_params)

    if args.get("stage"):
        where.append("stage = %s")
        params.append(str(args["stage"]).strip())
    if args.get("priority"):
        where.append("priority = %s")
        params.append(str(args["priority"]).strip())

    where_sql = "WHERE " + " AND ".join(where)
    with get_cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS total FROM transfer_lead {where_sql}", params)
        total = int((cur.fetchone() or {}).get("total") or 0)
        cur.execute(
            f"SELECT * FROM transfer_lead {where_sql} ORDER BY updated_at DESC, id DESC LIMIT %s OFFSET %s",
            params + [page_size, (page - 1) * page_size],
        )
        rows = [_format_lead(r) for r in (cur.fetchall() or [])]
    return {"total": total, "page": page, "pageSize": page_size, "list": rows}


def get_lead(actor: dict[str, Any], lead_id: int) -> dict[str, Any]:
    scope = resolve_transfer_scope(actor)
    with get_cursor() as cur:
        row = assert_lead_access(cur, scope, lead_id)
    return _format_lead(row)


def list_lead_followups(actor: dict[str, Any], lead_id: int) -> list[dict[str, Any]]:
    scope = resolve_transfer_scope(actor)
    with get_cursor() as cur:
        assert_lead_access(cur, scope, lead_id)
        cur.execute(
            "SELECT * FROM transfer_lead_followup WHERE lead_id = %s ORDER BY created_at DESC, id DESC",
            (int(lead_id),),
        )
        rows = cur.fetchall() or []
    return [
        {
            "id": r["id"],
            "leadId": r["lead_id"],
            "actorUserId": r["actor_user_id"],
            "note": r["note"],
            "fromStage": r.get("from_stage"),
            "toStage": r.get("to_stage"),
            "nextFollowupAt": _iso(r.get("next_followup_at")),
            "createdAt": _iso(r.get("created_at")),
        }
        for r in rows
    ]


def transition_lead(
    actor: dict[str, Any],
    lead_id: int,
    body: dict[str, Any],
    request_id: str | None = None,
) -> dict[str, Any]:
    to_stage = str(body.get("toStage") or "").strip()
    note = str(body.get("note") or "").strip()[:1000]
    version = body.get("version")
    if not to_stage or not note:
        raise bad_request("必须提供目标阶段 toStage 与跟进记录 note")
    if version is None:
        raise bad_request("必须携带 version（乐观锁）")

    scope = resolve_transfer_scope(actor)
    with get_cursor(commit=True) as cur:
        row = assert_lead_access(cur, scope, lead_id, lock_for_update=True)
        validate_lead_transition(row["stage"], to_stage)

        cur.execute(
            """
            UPDATE transfer_lead
               SET stage = %s,
                   next_followup_at = COALESCE(%s, next_followup_at),
                   version = version + 1,
                   updated_at = NOW()
             WHERE id = %s AND version = %s
            RETURNING *
            """,
            (to_stage, body.get("nextFollowupAt"), int(lead_id), int(version)),
        )
        updated = cur.fetchone()
        if not updated:
            raise conflict("线索版本冲突，请刷新后重试")

        cur.execute(
            """
            INSERT INTO transfer_lead_followup (
                lead_id, actor_user_id, note, from_stage, to_stage, next_followup_at
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (int(lead_id), scope.user_id, note, row["stage"], to_stage, body.get("nextFollowupAt")),
        )
        audit_record(
            "transfer_lead.transition",
            "transfer_lead",
            resource_id=int(lead_id),
            actor_user_id=scope.user_id,
            actor_user_no=actor.get("userNo", ""),
            details={"from": row["stage"], "to": to_stage},
            request_id=request_id,
            cur=cur,
        )
    return _format_lead(updated)


def list_overdue_leads(scope_actor: dict[str, Any], *, now: datetime | None = None) -> list[dict[str, Any]]:
    scope = resolve_transfer_scope(scope_actor)
    cutoff = now or datetime.now(UTC)
    scope_sql, scope_params = build_scope_filter(scope, "org_id", owner_column="manager_user_id")
    where = [
        scope_sql,
        "stage NOT IN ('closed_won', 'closed_lost')",
        "next_followup_at IS NOT NULL",
        "next_followup_at < %s",
    ]
    params: list[Any] = [*scope_params, cutoff]
    with get_cursor() as cur:
        cur.execute(
            f"SELECT * FROM transfer_lead WHERE {' AND '.join(where)} ORDER BY next_followup_at ASC LIMIT 100",
            params,
        )
        return [_format_lead(r) for r in (cur.fetchall() or [])]


def _tokenize_zh_en(text: str) -> set[str]:
    cleaned = str(text or "").lower()
    words = set(re.findall(r"[a-z0-9]{2,}", cleaned))
    zh_runs = re.findall(r"[\u4e00-\u9fff]{2,}", cleaned)
    for run in zh_runs:
        for i in range(len(run) - 1):
            words.add(run[i : i + 2])
    return words


def _price_budget_compatible(
    source_type: str,
    source_item: dict[str, Any],
    cand: dict[str, Any],
) -> tuple[bool, float, str | None]:
    ach = source_item if source_type == "achievement" else cand
    dem = cand if source_type == "achievement" else source_item
    p_min = ach.get("price_min_wan")
    p_max = ach.get("price_max_wan")
    b_min = dem.get("budget_min_wan")
    b_max = dem.get("budget_max_wan")
    try:
        p_lo = float(p_min) if p_min is not None else None
        p_hi = float(p_max) if p_max is not None else p_lo
        b_lo = float(b_min) if b_min is not None else None
        b_hi = float(b_max) if b_max is not None else b_lo
    except (TypeError, ValueError):
        return True, 0.0, None
    if p_lo is None or b_hi is None:
        return True, 0.0, None
    if p_lo > 0 and b_hi > 0 and p_lo > b_hi * 1.5:
        return False, 0.0, "price_exceeds_budget"
    if b_lo is not None and p_hi is not None and b_lo > 0 and p_hi > 0 and p_hi < b_lo * 0.4:
        return False, 0.0, "price_far_below_budget"
    if (p_hi is None or b_lo is None or p_hi >= b_lo) and p_lo <= b_hi:
        return True, 0.15, "报价与预算区间匹配"
    return True, 0.05, "报价与预算区间接近"


def compute_bidirectional_matches(
    source_type: str,
    source_item: dict[str, Any],
    candidates: list[dict[str, Any]],
    *,
    min_score: float = 0.15,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """成果→需求 / 需求→成果 双向匹配（内置硬约束过滤、多信号融合评分与可解释依据）。"""
    if source_type not in {"achievement", "demand"}:
        raise bad_request("source_type 必须为 achievement 或 demand")

    source_owner = source_item.get("owner_user_id")
    src_fields = [
        str(source_item.get(k) or "")
        for k in ("title", "tech_intro", "description", "region")
    ]
    for list_key in ("application_fields", "innovation_points", "coop_mode"):
        val = source_item.get(list_key)
        if isinstance(val, (list, tuple)):
            src_fields.append(" ".join(str(x) for x in val if x))
    src_text = " ".join(src_fields)
    src_tokens = _tokenize_zh_en(src_text)
    if not src_tokens:
        return []

    matches: list[dict[str, Any]] = []
    for cand in candidates:
        if cand.get("status") != "published" or cand.get("deleted_at") is not None:
            continue
        if source_owner is not None and cand.get("owner_user_id") == source_owner:
            continue
        budget_ok, budget_bonus, budget_reason = _price_budget_compatible(source_type, source_item, cand)
        if not budget_ok:
            continue

        cand_fields = [
            str(cand.get(k) or "")
            for k in ("title", "tech_intro", "description", "region")
        ]
        for list_key in ("application_fields", "innovation_points", "coop_mode"):
            val = cand.get(list_key)
            if isinstance(val, (list, tuple)):
                cand_fields.append(" ".join(str(x) for x in val if x))
        cand_text = " ".join(cand_fields)
        cand_tokens = _tokenize_zh_en(cand_text)
        overlap = src_tokens & cand_tokens
        vec_sim = float(cand.get("_vector_similarity") or 0.0)
        if not overlap and vec_sim < 0.25:
            continue

        text_score = len(overlap) / max(1, min(len(src_tokens), len(cand_tokens))) if overlap else 0.0
        combined = text_score * 0.75 + max(0.0, vec_sim) * 0.25 + budget_bonus
        score = round(min(1.0, combined), 4)
        if score < min_score:
            continue

        reasons: list[str] = []
        if overlap:
            reasons.append(f"关键词重合({len(overlap)}项)")
        if vec_sim >= 0.25:
            reasons.append(f"语义向量相似度({vec_sim:.2f})")
        if budget_reason:
            reasons.append(budget_reason)

        matches.append(
            {
                "targetType": "demand" if source_type == "achievement" else "achievement",
                "targetId": int(cand["id"]),
                "title": cand.get("title") or "",
                "score": score,
                "matchedTerms": sorted(overlap)[:8],
                "reasons": reasons,
                "matchSignals": {
                    "textScore": round(text_score, 4),
                    "vectorSimilarity": round(vec_sim, 4),
                    "budgetBonus": round(budget_bonus, 4),
                },
            }
        )
    matches.sort(key=lambda x: (-x["score"], x["targetId"]))
    return matches[: max(1, int(limit))]


def _match_task_digest(source_type: str, source_id: int, org_id: int | None) -> str:
    payload = json.dumps(
        {"sourceType": source_type, "sourceId": int(source_id), "orgId": org_id},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def create_or_get_match_task(
    actor: dict[str, Any],
    source_type: str,
    source_id: int,
    idempotency_key: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    if source_type not in {"achievement", "demand"}:
        raise bad_request("source_type 必须为 achievement 或 demand")
    if int(source_id or 0) <= 0:
        raise bad_request("sourceId 必须为正整数")
    key = str(idempotency_key or "").strip()[:96]
    if not key:
        raise bad_request("idempotencyKey 不能为空")

    scope = resolve_transfer_scope(actor)
    with get_cursor(commit=True) as cur:
        src_row = verify_linked_content(cur, scope, source_type, int(source_id))
        resolved_org = src_row.get("org_id")
        if resolved_org is None and scope.organization_ids:
            resolved_org = scope.organization_ids[0]
        idem_scope = f"u:{scope.user_id}:o:{int(resolved_org) if resolved_org is not None else 0}"
        digest = _match_task_digest(
            source_type, int(source_id), int(resolved_org) if resolved_org is not None else None
        )

        cur.execute(
            "SELECT * FROM bidirectional_match_task WHERE idempotency_scope = %s AND idempotency_key = %s",
            (idem_scope, key),
        )
        existing = cur.fetchone()
        if existing:
            if existing.get("request_digest") and existing["request_digest"] != digest:
                raise conflict("幂等键冲突：请求参数与已创建匹配任务不一致")
            return {
                "id": existing["id"],
                "idempotencyKey": existing["idempotency_key"],
                "sourceType": existing["source_type"],
                "sourceId": existing["source_id"],
                "orgId": existing.get("org_id"),
                "status": existing["status"],
                "matchedCount": int(existing.get("matched_count") or 0),
                "reused": True,
            }

        cur.execute(
            """
            INSERT INTO bidirectional_match_task (
                idempotency_scope, idempotency_key, actor_user_id, org_id,
                request_digest, source_type, source_id, status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'queued')
            ON CONFLICT (idempotency_scope, idempotency_key) DO NOTHING
            RETURNING *
            """,
            (idem_scope, key, scope.user_id, resolved_org, digest, source_type, int(source_id)),
        )
        created = cur.fetchone()
        if not created:
            cur.execute(
                "SELECT * FROM bidirectional_match_task WHERE idempotency_scope = %s AND idempotency_key = %s",
                (idem_scope, key),
            )
            existing = cur.fetchone()
            if not existing or (existing.get("request_digest") and existing["request_digest"] != digest):
                raise conflict("幂等键冲突：并发请求参数不一致")
            return {
                "id": existing["id"],
                "idempotencyKey": existing["idempotency_key"],
                "sourceType": existing["source_type"],
                "sourceId": existing["source_id"],
                "orgId": existing.get("org_id"),
                "status": existing["status"],
                "matchedCount": int(existing.get("matched_count") or 0),
                "reused": True,
            }

        audit_record(
            "transfer_match_task.create",
            "bidirectional_match_task",
            resource_id=created["id"],
            actor_user_id=scope.user_id,
            actor_user_no=actor.get("userNo", ""),
            details={"sourceType": source_type, "sourceId": int(source_id), "orgId": resolved_org},
            request_id=request_id,
            cur=cur,
        )
    return {
        "id": created["id"],
        "idempotencyKey": created["idempotency_key"],
        "sourceType": created["source_type"],
        "sourceId": created["source_id"],
        "orgId": created.get("org_id"),
        "status": created["status"],
        "matchedCount": 0,
        "reused": False,
    }


def _format_match_task(row: dict[str, Any], *, include_results: bool = True) -> dict[str, Any]:
    results = row.get("results_json")
    if isinstance(results, str):
        try:
            results = json.loads(results)
        except Exception:
            results = []
    if not isinstance(results, list):
        results = []
    payload = {
        "id": row["id"],
        "idempotencyKey": row["idempotency_key"],
        "sourceType": row["source_type"],
        "sourceId": row["source_id"],
        "orgId": row.get("org_id"),
        "actorUserId": row.get("actor_user_id"),
        "status": row["status"],
        "matchedCount": int(row.get("matched_count") or 0),
        "attempts": int(row.get("attempts") or 0),
        "maxAttempts": int(row.get("max_attempts") or 3),
        "workerId": row.get("worker_id"),
        "errorMessage": row.get("error_message"),
        "startedAt": _iso(row.get("started_at")),
        "completedAt": _iso(row.get("completed_at")),
        "cancelledAt": _iso(row.get("cancelled_at")),
        "createdAt": _iso(row.get("created_at")),
        "updatedAt": _iso(row.get("updated_at")),
    }
    if include_results:
        payload["results"] = results
    return payload


def list_match_tasks(args: dict[str, Any], scope_actor: dict[str, Any]) -> dict[str, Any]:
    scope = resolve_transfer_scope(scope_actor)
    page = max(1, int(args.get("page") or 1))
    page_size = max(1, min(50, int(args.get("pageSize") or 20)))
    scope_sql, scope_params = build_scope_filter(scope, "org_id", owner_column="actor_user_id")
    where = [scope_sql]
    params: list[Any] = list(scope_params)
    if args.get("status"):
        where.append("status = %s")
        params.append(str(args["status"]).strip())
    if args.get("sourceType"):
        where.append("source_type = %s")
        params.append(str(args["sourceType"]).strip())
    where_sql = "WHERE " + " AND ".join(where)
    with get_cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS total FROM bidirectional_match_task {where_sql}", params)
        total = int((cur.fetchone() or {}).get("total") or 0)
        cur.execute(
            f"SELECT * FROM bidirectional_match_task {where_sql} ORDER BY id DESC LIMIT %s OFFSET %s",
            params + [page_size, (page - 1) * page_size],
        )
        rows = [_format_match_task(r) for r in (cur.fetchall() or [])]
    return {"total": total, "page": page, "pageSize": page_size, "list": rows}


def _assert_match_task_access(cur: Any, scope: Any, task_id: int, *, lock_for_update: bool = False) -> dict[str, Any]:
    lock_sql = " FOR UPDATE" if lock_for_update else " FOR SHARE"
    cur.execute(f"SELECT * FROM bidirectional_match_task WHERE id = %s{lock_sql}", (int(task_id),))
    row = cur.fetchone()
    if not row:
        raise not_found("匹配任务不存在")
    if scope.is_platform_wide:
        return row
    if scope.data_scope == "org":
        if row.get("org_id") is None or int(row["org_id"]) not in scope.organization_ids:
            raise forbidden("无权访问或操作其他机构的匹配任务")
        return row
    if row.get("actor_user_id") != scope.user_id:
        raise forbidden("仅可访问或操作本人发起的匹配任务")
    return row


def get_match_task(actor: dict[str, Any], task_id: int) -> dict[str, Any]:
    scope = resolve_transfer_scope(actor)
    with get_cursor() as cur:
        row = _assert_match_task_access(cur, scope, task_id)
    return _format_match_task(row)


def retry_match_task(actor: dict[str, Any], task_id: int, request_id: str | None = None) -> dict[str, Any]:
    scope = resolve_transfer_scope(actor)
    with get_cursor(commit=True) as cur:
        row = _assert_match_task_access(cur, scope, task_id, lock_for_update=True)
        if row["status"] == "running":
            raise conflict("任务正在执行中，暂不可重试")
        if row["status"] == "queued":
            return _format_match_task(row)
        cur.execute(
            """
            UPDATE bidirectional_match_task
               SET status = 'queued',
                   attempts = 0,
                   next_retry_at = NULL,
                   lease_expires_at = NULL,
                   worker_id = NULL,
                   error_message = NULL,
                   cancelled_at = NULL,
                   updated_at = NOW()
             WHERE id = %s
            RETURNING *
            """,
            (int(task_id),),
        )
        updated = cur.fetchone()
        audit_record(
            "transfer_match_task.retry",
            "bidirectional_match_task",
            resource_id=int(task_id),
            actor_user_id=scope.user_id,
            actor_user_no=actor.get("userNo", ""),
            details={"from": row["status"], "to": "queued"},
            request_id=request_id,
            cur=cur,
        )
    return _format_match_task(updated)


def cancel_match_task(actor: dict[str, Any], task_id: int, request_id: str | None = None) -> dict[str, Any]:
    scope = resolve_transfer_scope(actor)
    with get_cursor(commit=True) as cur:
        row = _assert_match_task_access(cur, scope, task_id, lock_for_update=True)
        if row["status"] in ("completed", "cancelled"):
            raise conflict(f"当前状态 {row['status']} 不可取消")
        cur.execute(
            """
            UPDATE bidirectional_match_task
               SET status = 'cancelled',
                   lease_expires_at = NULL,
                   next_retry_at = NULL,
                   cancelled_at = NOW(),
                   updated_at = NOW()
             WHERE id = %s
            RETURNING *
            """,
            (int(task_id),),
        )
        updated = cur.fetchone()
        audit_record(
            "transfer_match_task.cancel",
            "bidirectional_match_task",
            resource_id=int(task_id),
            actor_user_id=scope.user_id,
            actor_user_no=actor.get("userNo", ""),
            details={"from": row["status"], "to": "cancelled"},
            request_id=request_id,
            cur=cur,
        )
    return _format_match_task(updated)


def assign_lead_manager(
    actor: dict[str, Any],
    lead_id: int,
    body: dict[str, Any],
    request_id: str | None = None,
) -> dict[str, Any]:
    if body.get("managerUserId") is None:
        raise bad_request("必须提供 managerUserId")
    scope = resolve_transfer_scope(actor)
    with get_cursor(commit=True) as cur:
        row = assert_lead_access(cur, scope, lead_id, lock_for_update=True)
        manager_id = assert_manager_assignable(cur, scope, int(body["managerUserId"]), row.get("org_id"))
        cur.execute(
            """
            UPDATE transfer_lead
               SET manager_user_id = %s,
                   version = version + 1,
                   updated_at = NOW()
             WHERE id = %s
            RETURNING *
            """,
            (manager_id, int(lead_id)),
        )
        updated = cur.fetchone()
        cur.execute(
            """
            INSERT INTO transfer_lead_followup (
                lead_id, actor_user_id, note, from_stage, to_stage
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                int(lead_id),
                scope.user_id,
                f"指派技术经理人 #{manager_id}",
                row["stage"],
                row["stage"],
            ),
        )
        audit_record(
            "transfer_lead.assign_manager",
            "transfer_lead",
            resource_id=int(lead_id),
            actor_user_id=scope.user_id,
            actor_user_no=actor.get("userNo", ""),
            details={"fromManager": row.get("manager_user_id"), "toManager": manager_id},
            request_id=request_id,
            cur=cur,
        )
        dispatch_transfer_notification(
            cur,
            manager_id,
            alert_category="followup_reminder",
            event_type="transfer_lead.assigned",
            source_type="transfer_lead",
            source_id=int(lead_id),
            title="您有新的转化线索待跟进",
            body=str(row.get("summary") or f"线索 #{lead_id}")[:200],
            target_path="/admin/transfer-workbench",
            event_key=f"transfer_lead.assigned:{lead_id}:{manager_id}:{updated['version']}",
        )
    return _format_lead(updated)


def _create_project_in_tx(
    cur: Any,
    actor: dict[str, Any],
    scope: Any,
    body: dict[str, Any],
    *,
    lead_row: dict[str, Any] | None = None,
    is_conversion: bool = False,
    request_id: str | None = None,
) -> dict[str, Any]:
    """统一转化项目创建领域服务：convert_lead_to_project 与 create_project 共享所有权限、一致性与幂等校验。"""
    lead_id = (
        int(lead_row["id"])
        if lead_row is not None
        else (int(body["leadId"]) if body.get("leadId") is not None else None)
    )
    default_title = f"线索 #{lead_id} 转化项目" if lead_id is not None else ""
    title = str(body.get("title") or (lead_row.get("summary") if lead_row else "") or default_title).strip()[:200]
    if not title:
        raise bad_request("项目名称不能为空")

    if lead_row is not None:
        if lead_row["stage"] in ("closed_lost", "closed_won"):
            raise conflict(f"已终结线索（{lead_row['stage']}）不可转为转化项目")
        target_org_id = lead_row.get("org_id")
        if body.get("orgId") is not None:
            requested_org_id = assert_org_writable(cur, scope, body.get("orgId"))
            if target_org_id is not None and int(target_org_id) != int(requested_org_id):
                raise forbidden("项目所属机构与关联线索机构不一致")
            target_org_id = requested_org_id
        elif target_org_id is None and scope.data_scope == "org" and scope.organization_ids:
            target_org_id = scope.organization_ids[0]
        elif target_org_id is not None:
            target_org_id = assert_org_writable(cur, scope, target_org_id)
    else:
        target_org_id = assert_org_writable(cur, scope, body.get("orgId"))
        if lead_id is not None:
            lead_row = verify_linked_lead(cur, scope, lead_id, target_org_id)
            if lead_row["stage"] in ("closed_lost", "closed_won"):
                raise conflict(f"已终结线索（{lead_row['stage']}）不可转为转化项目")

    default_mgr = (lead_row.get("manager_user_id") if lead_row else None) or scope.user_id
    manager_id = assert_manager_assignable(
        cur,
        scope,
        int(body.get("managerUserId") or default_mgr),
        target_org_id,
    )

    if lead_id is not None:
        cur.execute(
            "SELECT id FROM transfer_project WHERE lead_id = %s AND status <> 'terminated' LIMIT 1",
            (lead_id,),
        )
        if cur.fetchone():
            raise conflict("该线索已转化为项目，请勿重复转化")

    coop_id = body.get("cooperationIntentId")
    if (
        coop_id is None
        and lead_row
        and lead_row.get("source_type") == "cooperation_intent"
        and lead_row.get("source_id")
    ):
        coop_id = int(lead_row["source_id"])
    coop_row = verify_linked_cooperation(cur, scope, int(coop_id)) if coop_id is not None else None

    ach_id = body.get("achievementId")
    dmd_id = body.get("demandId")

    if lead_row:
        if lead_row.get("achievement_id") is not None:
            if ach_id is not None and int(lead_row["achievement_id"]) != int(ach_id):
                raise bad_request("项目关联成果与线索记录不一致")
            ach_id = int(lead_row["achievement_id"])
        if lead_row.get("demand_id") is not None:
            if dmd_id is not None and int(lead_row["demand_id"]) != int(dmd_id):
                raise bad_request("项目关联需求与线索记录不一致")
            dmd_id = int(lead_row["demand_id"])

    if coop_row:
        c_type = coop_row.get("target_type")
        c_tid = coop_row.get("target_id")
        if c_type == "achievement" and c_tid is not None:
            if ach_id is not None and int(ach_id) != int(c_tid):
                raise bad_request("项目关联成果与合作意向目标不一致")
            ach_id = int(c_tid)
        elif c_type == "demand" and c_tid is not None:
            if dmd_id is not None and int(dmd_id) != int(c_tid):
                raise bad_request("项目关联需求与合作意向目标不一致")
            dmd_id = int(c_tid)

    if ach_id is not None:
        verify_linked_content(cur, scope, "achievement", int(ach_id))
    if dmd_id is not None:
        verify_linked_content(cur, scope, "demand", int(dmd_id))

    cur.execute("SAVEPOINT sp_transfer_project_insert")
    try:
        cur.execute(
            """
            INSERT INTO transfer_project (
                lead_id, cooperation_intent_id, title, achievement_id, demand_id,
                org_id, manager_user_id, status, contract_amount_wan, risk_level, risk_notes
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'initiated', %s, %s, %s)
            RETURNING *
            """,
            (
                lead_id,
                coop_id,
                title,
                ach_id,
                dmd_id,
                target_org_id,
                manager_id,
                body.get("contractAmountWan"),
                str(body.get("riskLevel") or "low"),
                str(body.get("riskNotes") or "")[:1000],
            ),
        )
        proj = cur.fetchone()
        cur.execute("RELEASE SAVEPOINT sp_transfer_project_insert")
    except UniqueViolation:
        cur.execute("ROLLBACK TO SAVEPOINT sp_transfer_project_insert")
        raise conflict("该线索已转化为项目，请勿重复转化") from None

    if is_conversion and lead_row is not None and lead_row["stage"] != "project_converted":
        cur.execute(
            """
            UPDATE transfer_lead
               SET stage = 'project_converted',
                   version = version + 1,
                   updated_at = NOW()
             WHERE id = %s
            """,
            (lead_id,),
        )
        cur.execute(
            """
            INSERT INTO transfer_lead_followup (
                lead_id, actor_user_id, note, from_stage, to_stage
            )
            VALUES (%s, %s, %s, %s, 'project_converted')
            """,
            (lead_id, scope.user_id, f"已立项转化为项目 #{proj['id']}：{title}", lead_row["stage"]),
        )

    audit_action = "transfer_lead.convert_project" if is_conversion else "transfer_project.create"
    audit_details = (
        {"leadId": lead_id, "projectId": proj["id"], "title": title, "orgId": target_org_id}
        if is_conversion
        else {"title": title, "orgId": target_org_id, "managerUserId": manager_id, "leadId": lead_id}
    )
    audit_record(
        audit_action,
        "transfer_project",
        resource_id=proj["id"],
        actor_user_id=scope.user_id,
        actor_user_no=actor.get("userNo", ""),
        details=audit_details,
        request_id=request_id,
        cur=cur,
    )
    if is_conversion or lead_id is not None:
        dispatch_transfer_notification(
            cur,
            manager_id,
            alert_category="followup_reminder",
            event_type="transfer_project.created",
            source_type="transfer_project",
            source_id=int(proj["id"]),
            title="线索已转为转化项目",
            body=title[:200],
            target_path="/admin/transfer-workbench",
            event_key=f"transfer_project.created:{proj['id']}:{manager_id}",
        )
    return _format_project(proj)


def convert_lead_to_project(
    actor: dict[str, Any],
    lead_id: int,
    body: dict[str, Any],
    request_id: str | None = None,
) -> dict[str, Any]:
    scope = resolve_transfer_scope(actor)
    with get_cursor(commit=True) as cur:
        lead = assert_lead_access(cur, scope, lead_id, lock_for_update=True)
        return _create_project_in_tx(
            cur,
            actor,
            scope,
            body,
            lead_row=lead,
            is_conversion=True,
            request_id=request_id,
        )


def create_project(actor: dict[str, Any], body: dict[str, Any], request_id: str | None = None) -> dict[str, Any]:
    scope = resolve_transfer_scope(actor)
    with get_cursor(commit=True) as cur:
        return _create_project_in_tx(
            cur,
            actor,
            scope,
            body,
            lead_row=None,
            is_conversion=False,
            request_id=request_id,
        )


def list_projects(args: dict[str, Any], scope_actor: dict[str, Any]) -> dict[str, Any]:
    scope = resolve_transfer_scope(scope_actor)
    page = max(1, int(args.get("page") or 1))
    page_size = max(1, min(50, int(args.get("pageSize") or 20)))

    scope_sql, scope_params = build_scope_filter(scope, "org_id", owner_column="manager_user_id")
    where = [scope_sql]
    params: list[Any] = list(scope_params)
    if args.get("status"):
        where.append("status = %s")
        params.append(str(args["status"]).strip())

    where_sql = "WHERE " + " AND ".join(where)
    with get_cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS total FROM transfer_project {where_sql}", params)
        total = int((cur.fetchone() or {}).get("total") or 0)
        cur.execute(
            f"SELECT * FROM transfer_project {where_sql} ORDER BY updated_at DESC, id DESC LIMIT %s OFFSET %s",
            params + [page_size, (page - 1) * page_size],
        )
        rows = [_format_project(r) for r in (cur.fetchall() or [])]
    return {"total": total, "page": page, "pageSize": page_size, "list": rows}


def get_project(actor: dict[str, Any], project_id: int) -> dict[str, Any]:
    scope = resolve_transfer_scope(actor)
    with get_cursor() as cur:
        row = assert_project_access(cur, scope, project_id)
    return _format_project(row)


def update_project_status(
    actor: dict[str, Any],
    project_id: int,
    body: dict[str, Any],
    request_id: str | None = None,
) -> dict[str, Any]:
    to_status = str(body.get("status") or "").strip()
    if not to_status:
        raise bad_request("必须提供目标状态 status")
    scope = resolve_transfer_scope(actor)
    with get_cursor(commit=True) as cur:
        row = assert_project_access(cur, scope, project_id, lock_for_update=True)
        validate_project_transition(row["status"], to_status)
        cur.execute(
            "UPDATE transfer_project SET status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (to_status, int(project_id)),
        )
        updated = cur.fetchone()
        audit_record(
            "transfer_project.status",
            "transfer_project",
            resource_id=int(project_id),
            actor_user_id=scope.user_id,
            actor_user_no=actor.get("userNo", ""),
            details={"from": row["status"], "to": to_status},
            request_id=request_id,
            cur=cur,
        )
        if updated.get("manager_user_id"):
            dispatch_transfer_notification(
                cur,
                int(updated["manager_user_id"]),
                alert_category="followup_reminder",
                event_type="transfer_project.status",
                source_type="transfer_project",
                source_id=int(project_id),
                title="转化项目状态已更新",
                body=f"{updated['title']} 状态流转为 {to_status}"[:200],
                target_path="/admin/transfer-workbench",
                event_key=f"transfer_project.status:{project_id}:{to_status}",
            )
        from modules.knowledge_graph.service import sync_entity_kg_edges

        sync_entity_kg_edges(cur, "transfer_project", int(project_id))
    return _format_project(updated)


def assign_project_manager(
    actor: dict[str, Any],
    project_id: int,
    body: dict[str, Any],
    request_id: str | None = None,
) -> dict[str, Any]:
    if body.get("managerUserId") is None:
        raise bad_request("必须提供 managerUserId")
    scope = resolve_transfer_scope(actor)
    with get_cursor(commit=True) as cur:
        row = assert_project_access(cur, scope, project_id, lock_for_update=True)
        manager_id = assert_manager_assignable(cur, scope, int(body["managerUserId"]), row.get("org_id"))
        cur.execute(
            "UPDATE transfer_project SET manager_user_id = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (manager_id, int(project_id)),
        )
        updated = cur.fetchone()
        audit_record(
            "transfer_project.assign_manager",
            "transfer_project",
            resource_id=int(project_id),
            actor_user_id=scope.user_id,
            actor_user_no=actor.get("userNo", ""),
            details={"managerUserId": manager_id},
            request_id=request_id,
            cur=cur,
        )
    return _format_project(updated)


def list_project_milestones(actor: dict[str, Any], project_id: int) -> list[dict[str, Any]]:
    scope = resolve_transfer_scope(actor)
    with get_cursor() as cur:
        assert_project_access(cur, scope, project_id)
        cur.execute(
            "SELECT * FROM transfer_project_milestone WHERE project_id = %s ORDER BY id ASC",
            (int(project_id),),
        )
        rows = cur.fetchall() or []
    return [_format_milestone(r) for r in rows]


def add_project_milestone(
    actor: dict[str, Any],
    project_id: int,
    body: dict[str, Any],
    request_id: str | None = None,
) -> dict[str, Any]:
    title = str(body.get("title") or "").strip()[:200]
    if not title:
        raise bad_request("里程碑标题不能为空")
    scope = resolve_transfer_scope(actor)
    with get_cursor(commit=True) as cur:
        assert_project_access(cur, scope, project_id, lock_for_update=True)
        cur.execute(
            """
            INSERT INTO transfer_project_milestone (project_id, title, due_at, status, deliverable_summary)
            VALUES (%s, %s, %s, 'pending', %s)
            RETURNING *
            """,
            (int(project_id), title, body.get("dueAt"), str(body.get("deliverableSummary") or "")[:1000]),
        )
        row = cur.fetchone()
        audit_record(
            "transfer_project_milestone.create",
            "transfer_project_milestone",
            resource_id=row["id"],
            actor_user_id=scope.user_id,
            actor_user_no=actor.get("userNo", ""),
            details={"projectId": int(project_id), "title": title},
            request_id=request_id,
            cur=cur,
        )
    return _format_milestone(row)


def update_milestone_status(
    actor: dict[str, Any],
    milestone_id: int,
    status: str,
    deliverable_summary: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    if status not in _VALID_MILESTONE_STATUSES:
        raise bad_request(f"非法里程碑状态: {status}")
    scope = resolve_transfer_scope(actor)
    with get_cursor(commit=True) as cur:
        existing = assert_milestone_access(cur, scope, milestone_id, lock_for_update=True)
        cur.execute(
            """
            UPDATE transfer_project_milestone
               SET status = %s,
                   deliverable_summary = COALESCE(%s, deliverable_summary),
                   completed_at = CASE WHEN %s = 'completed' THEN NOW() ELSE completed_at END
             WHERE id = %s
            RETURNING *
            """,
            (status, deliverable_summary, status, int(milestone_id)),
        )
        row = cur.fetchone()
        audit_record(
            "transfer_project_milestone.update",
            "transfer_project_milestone",
            resource_id=int(milestone_id),
            actor_user_id=scope.user_id,
            actor_user_no=actor.get("userNo", ""),
            details={"projectId": existing["project_id"], "status": status},
            request_id=request_id,
            cur=cur,
        )
    return _format_milestone(row)


def delete_milestone(
    actor: dict[str, Any],
    milestone_id: int,
    request_id: str | None = None,
) -> dict[str, Any]:
    scope = resolve_transfer_scope(actor)
    with get_cursor(commit=True) as cur:
        existing = assert_milestone_access(cur, scope, milestone_id, lock_for_update=True)
        cur.execute("DELETE FROM transfer_project_milestone WHERE id = %s", (int(milestone_id),))
        audit_record(
            "transfer_project_milestone.delete",
            "transfer_project_milestone",
            resource_id=int(milestone_id),
            actor_user_id=scope.user_id,
            actor_user_no=actor.get("userNo", ""),
            details={"projectId": existing["project_id"]},
            request_id=request_id,
            cur=cur,
        )
    return {"deleted": True, "id": int(milestone_id)}


def build_organization_profile(
    org_row: dict[str, Any],
    stats: dict[str, Any],
    ai_tags: list[str] | None = None,
) -> dict[str, Any]:
    """区分平台核验事实（verifiedFacts）与 AI 推断标签（aiInferredTags）。"""
    return {
        "orgId": org_row["id"],
        "name": org_row.get("name") or "",
        "kind": org_row.get("kind") or "",
        "verifiedFacts": {
            "status": org_row.get("status") or "unknown",
            "publishedAchievements": int(stats.get("publishedAchievements") or 0),
            "publishedDemands": int(stats.get("publishedDemands") or 0),
            "completedCooperations": int(stats.get("completedCooperations") or 0),
            "verified": True,
        },
        "aiInferredTags": [
            {"tag": str(t).strip(), "source": "ai_inferred", "verified": False}
            for t in (ai_tags or [])
            if str(t).strip()
        ],
    }


def should_dispatch_notification(
    pref: dict[str, Any],
    *,
    category: str,
    sent_today: int,
    dedup_keys: set[str],
    event_key: str,
    current_hour: int | None = None,
) -> tuple[bool, str]:
    """智能提醒门控：校验订阅偏好、勿扰时段、每日上限与事件去重。"""
    if category == "match_alert" and not pref.get("allow_match_alerts", True):
        return False, "opted_out_match_alerts"
    if category == "followup_reminder" and not pref.get("allow_followup_reminders", True):
        return False, "opted_out_followup_reminders"

    if event_key in dedup_keys:
        return False, "duplicate_event"

    cap = max(0, int(pref.get("daily_cap", 10)))
    if sent_today >= cap:
        return False, "daily_cap_reached"

    start_h = pref.get("quiet_hours_start")
    end_h = pref.get("quiet_hours_end")
    if current_hour is not None and start_h is not None and end_h is not None:
        s_h, e_h, cur_h = int(start_h), int(end_h), int(current_hour)
        if (s_h <= e_h and s_h <= cur_h < e_h) or (s_h > e_h and (cur_h >= s_h or cur_h < e_h)):
            return False, "quiet_hours"

    return True, "allowed"


def dispatch_transfer_notification(
    cur: Any,
    recipient_user_id: int,
    *,
    alert_category: str,
    event_type: str,
    source_type: str,
    source_id: int,
    title: str,
    body: str | None = None,
    target_path: str | None = None,
    event_key: str,
    current_hour: int | None = None,
) -> tuple[bool, str]:
    """真实业务提醒入口：读取通知偏好、当日发送量与去重键，通过门控后写入站内通知箱。"""
    uid = int(recipient_user_id)
    cur.execute(
        """
        SELECT allow_match_alerts, allow_followup_reminders, daily_cap, quiet_hours_start, quiet_hours_end
          FROM notification_preference
         WHERE user_id = %s
        """,
        (uid,),
    )
    pref_row = cur.fetchone()
    pref: dict[str, Any] = (
        dict(pref_row)
        if pref_row
        else {
            "allow_match_alerts": True,
            "allow_followup_reminders": True,
            "daily_cap": 10,
            "quiet_hours_start": None,
            "quiet_hours_end": None,
        }
    )

    now_biz = datetime.now(ZoneInfo("Asia/Shanghai"))
    quota_date = now_biz.date()
    hour = current_hour if current_hour is not None else now_biz.hour
    daily_cap = max(0, int(pref.get("daily_cap") if pref.get("daily_cap") is not None else 10))

    cur.execute(
        "SELECT 1 FROM notification_inbox WHERE dedupe_key = %s LIMIT 1",
        (event_key,),
    )
    dedup_keys = {event_key} if cur.fetchone() else set()

    allowed, reason = should_dispatch_notification(
        pref,
        category=alert_category,
        sent_today=0,
        dedup_keys=dedup_keys,
        event_key=event_key,
        current_hour=hour,
    )
    if not allowed:
        return False, reason

    if daily_cap <= 0:
        return False, "daily_cap_reached"

    cur.execute("SAVEPOINT sp_notif_quota")
    cur.execute(
        """
        INSERT INTO notification_daily_quota (user_id, quota_date, sent_count)
        VALUES (%s, %s, 1)
        ON CONFLICT (user_id, quota_date) DO UPDATE
           SET sent_count = notification_daily_quota.sent_count + 1,
               updated_at = NOW()
         WHERE notification_daily_quota.sent_count < %s
        RETURNING sent_count
        """,
        (uid, quota_date, daily_cap),
    )
    if not cur.fetchone():
        cur.execute("ROLLBACK TO SAVEPOINT sp_notif_quota")
        return False, "daily_cap_reached"

    res = emit_notification(
        cur,
        recipient_user_id=uid,
        category="cooperation",
        event_type=event_type,
        source_type=source_type,
        source_id=int(source_id),
        title=title,
        body=body,
        target_path=target_path,
        dedupe_key=event_key,
    )
    if res.get("created"):
        cur.execute("RELEASE SAVEPOINT sp_notif_quota")
        return True, "dispatched"
    cur.execute("ROLLBACK TO SAVEPOINT sp_notif_quota")
    return False, "duplicate_event"


def _format_notification_preference(user_id: int, row: dict[str, Any] | None) -> dict[str, Any]:
    if not row:
        return {
            "userId": int(user_id),
            "allowMatchAlerts": True,
            "allowFollowupReminders": True,
            "dailyCap": 10,
            "quietHoursStart": None,
            "quietHoursEnd": None,
            "updatedAt": None,
        }
    return {
        "userId": int(row["user_id"]),
        "allowMatchAlerts": bool(row.get("allow_match_alerts", True)),
        "allowFollowupReminders": bool(row.get("allow_followup_reminders", True)),
        "dailyCap": int(row.get("daily_cap") if row.get("daily_cap") is not None else 10),
        "quietHoursStart": row.get("quiet_hours_start"),
        "quietHoursEnd": row.get("quiet_hours_end"),
        "updatedAt": _iso(row.get("updated_at")),
    }


def get_notification_preference(actor: dict[str, Any]) -> dict[str, Any]:
    scope = resolve_transfer_scope(actor)
    with get_cursor() as cur:
        cur.execute("SELECT * FROM notification_preference WHERE user_id = %s", (scope.user_id,))
        row = cur.fetchone()
    return _format_notification_preference(scope.user_id, row)


def update_notification_preference(actor: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    scope = resolve_transfer_scope(actor)
    allow_match = bool(body.get("allowMatchAlerts", True))
    allow_followup = bool(body.get("allowFollowupReminders", True))
    daily_cap = max(0, min(200, int(body.get("dailyCap") if body.get("dailyCap") is not None else 10)))
    q_start = body.get("quietHoursStart")
    q_end = body.get("quietHoursEnd")
    if q_start is not None:
        q_start = int(q_start)
        if not (0 <= q_start <= 23):
            raise bad_request("quietHoursStart 必须在 0-23 之间")
    if q_end is not None:
        q_end = int(q_end)
        if not (0 <= q_end <= 23):
            raise bad_request("quietHoursEnd 必须在 0-23 之间")

    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO notification_preference (
                user_id, allow_match_alerts, allow_followup_reminders,
                daily_cap, quiet_hours_start, quiet_hours_end, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, NOW())
            ON CONFLICT (user_id) DO UPDATE SET
                allow_match_alerts = EXCLUDED.allow_match_alerts,
                allow_followup_reminders = EXCLUDED.allow_followup_reminders,
                daily_cap = EXCLUDED.daily_cap,
                quiet_hours_start = EXCLUDED.quiet_hours_start,
                quiet_hours_end = EXCLUDED.quiet_hours_end,
                updated_at = NOW()
            RETURNING *
            """,
            (scope.user_id, allow_match, allow_followup, daily_cap, q_start, q_end),
        )
        row = cur.fetchone()
    return _format_notification_preference(scope.user_id, row)


def _table_available(cur: Any, table_name: str) -> bool:
    cur.execute("SELECT to_regclass(%s) AS rel", (table_name,))
    row = cur.fetchone()
    return bool(row and row.get("rel"))


def get_transfer_funnel(scope_actor: dict[str, Any]) -> dict[str, Any]:
    """真实数据库查询全链路转化漏斗（曝光→点击→线索→合作意向→项目→成单），无占位零值。"""
    scope = resolve_transfer_scope(scope_actor)
    lead_sql, lead_params = build_scope_filter(scope, "org_id", owner_column="manager_user_id")
    proj_sql, proj_params = build_scope_filter(scope, "org_id", owner_column="manager_user_id")

    data_sources: dict[str, str] = {}
    exposures = 0
    ai_exposures = 0
    clicks = 0
    ai_clicks = 0
    cooperations = 0
    ai_cooperations = 0

    with get_cursor() as cur:
        # 1. 曝光：ai_recommendation_impression
        if _table_available(cur, "ai_recommendation_impression"):
            data_sources["exposure"] = "available"
            if scope.is_platform_wide:
                cur.execute("SELECT COUNT(*) AS c FROM ai_recommendation_impression")
                exposures = int((cur.fetchone() or {}).get("c") or 0)
            elif scope.data_scope == "org" and scope.organization_ids:
                cur.execute(
                    """
                    SELECT COUNT(*) AS c
                      FROM ai_recommendation_impression i
                      LEFT JOIN achievement a ON i.target_type = 'achievement' AND i.target_id = a.id
                      LEFT JOIN demand d ON i.target_type = 'demand' AND i.target_id = d.id
                     WHERE COALESCE(a.org_id, d.org_id) = ANY(%s)
                    """,
                    (list(scope.organization_ids),),
                )
                exposures = int((cur.fetchone() or {}).get("c") or 0)
            else:
                cur.execute(
                    "SELECT COUNT(*) AS c FROM ai_recommendation_impression WHERE user_id = %s",
                    (scope.user_id,),
                )
                exposures = int((cur.fetchone() or {}).get("c") or 0)
            ai_exposures = exposures
        else:
            data_sources["exposure"] = "unavailable"

        # 2. 点击：product_event (event_name = 'ai_result_clicked')
        if _table_available(cur, "product_event"):
            data_sources["click"] = "available"
            if scope.is_platform_wide:
                cur.execute("SELECT COUNT(*) AS c FROM product_event WHERE event_name = 'ai_result_clicked'")
                clicks = int((cur.fetchone() or {}).get("c") or 0)
            elif scope.data_scope == "org" and scope.organization_ids:
                cur.execute(
                    """
                    SELECT COUNT(*) AS c
                      FROM product_event e
                      LEFT JOIN achievement a ON e.target_type = 'achievement' AND e.target_id = a.id
                      LEFT JOIN demand d ON e.target_type = 'demand' AND e.target_id = d.id
                     WHERE e.event_name = 'ai_result_clicked'
                       AND COALESCE(a.org_id, d.org_id) = ANY(%s)
                    """,
                    (list(scope.organization_ids),),
                )
                clicks = int((cur.fetchone() or {}).get("c") or 0)
            else:
                cur.execute(
                    "SELECT COUNT(*) AS c FROM product_event WHERE event_name = 'ai_result_clicked' AND actor_user_id = %s",
                    (scope.user_id,),
                )
                clicks = int((cur.fetchone() or {}).get("c") or 0)
            ai_clicks = clicks
        else:
            data_sources["click"] = "unavailable"

        # 3. 线索：transfer_lead（严格基于已核验归因字段 attribution_verified + attribution_channel）
        data_sources["lead"] = "available"
        cur.execute(f"SELECT COUNT(*) AS c FROM transfer_lead WHERE {lead_sql}", lead_params)
        leads = int((cur.fetchone() or {}).get("c") or 0)
        cur.execute(
            f"""
            SELECT COUNT(*) AS c FROM transfer_lead
             WHERE {lead_sql}
               AND attribution_verified = TRUE
               AND attribution_channel = 'ai_recommendation'
            """,
            lead_params,
        )
        ai_leads = int((cur.fetchone() or {}).get("c") or 0)
        cur.execute(
            f"SELECT COUNT(*) AS c FROM transfer_lead WHERE {lead_sql} AND stage = 'closed_won'",
            lead_params,
        )
        won = int((cur.fetchone() or {}).get("c") or 0)
        cur.execute(
            f"""
            SELECT COUNT(*) AS c FROM transfer_lead
             WHERE {lead_sql}
               AND stage = 'closed_won'
               AND attribution_verified = TRUE
               AND attribution_channel = 'ai_recommendation'
            """,
            lead_params,
        )
        ai_won = int((cur.fetchone() or {}).get("c") or 0)

        cur.execute(
            f"""
            SELECT CASE
                       WHEN attribution_verified = TRUE
                            AND attribution_channel IN ('ai_recommendation', 'bidirectional_match', 'organic', 'manual')
                       THEN attribution_channel
                       ELSE 'unverified'
                   END AS channel_bucket,
                   COUNT(*) AS c
              FROM transfer_lead
             WHERE {lead_sql}
             GROUP BY channel_bucket
            """,
            lead_params,
        )
        attribution_breakdown = {
            "ai_recommendation": 0,
            "bidirectional_match": 0,
            "organic": 0,
            "manual": 0,
            "unverified": 0,
        }
        for b_row in cur.fetchall() or []:
            key = str(b_row.get("channel_bucket") or "unverified")
            attribution_breakdown[key] = int(b_row.get("c") or 0)

        # 4. 合作意向：cooperation_intent
        data_sources["cooperation"] = "available"
        has_attr = _table_available(cur, "ai_cooperation_attribution")
        attr_join = "LEFT JOIN ai_cooperation_attribution aca ON aca.cooperation_id = ci.id" if has_attr else ""
        attr_sel = "COUNT(DISTINCT aca.cooperation_id) AS ai_c" if has_attr else "0 AS ai_c"
        if scope.is_platform_wide:
            cur.execute(f"SELECT COUNT(*) AS c, {attr_sel} FROM cooperation_intent ci {attr_join}")
        elif scope.data_scope == "org" and scope.organization_ids:
            cur.execute(
                f"""
                SELECT COUNT(*) AS c, {attr_sel}
                  FROM cooperation_intent ci
                  LEFT JOIN achievement a ON ci.target_type = 'achievement' AND ci.target_id = a.id
                  LEFT JOIN demand d ON ci.target_type = 'demand' AND ci.target_id = d.id
                  {attr_join}
                 WHERE COALESCE(ci.target_org_id, a.org_id, d.org_id) = ANY(%s)
                """,
                (list(scope.organization_ids),),
            )
        else:
            cur.execute(
                f"""
                SELECT COUNT(*) AS c, {attr_sel}
                  FROM cooperation_intent ci
                  {attr_join}
                 WHERE ci.initiator_user_id = %s
                    OR ci.target_owner_user_id = %s
                    OR ci.handled_by_user_id = %s
                """,
                (scope.user_id, scope.user_id, scope.user_id),
            )
        coop_row = cur.fetchone() or {}
        cooperations = int(coop_row.get("c") or 0)
        ai_cooperations = int(coop_row.get("ai_c") or 0)

        # 5. 转化项目：transfer_project
        data_sources["project"] = "available"
        cur.execute(f"SELECT COUNT(*) AS c FROM transfer_project WHERE {proj_sql}", proj_params)
        projects = int((cur.fetchone() or {}).get("c") or 0)
        cur.execute(
            f"""
            SELECT COUNT(*) AS c
              FROM transfer_project p
              JOIN transfer_lead l ON l.id = p.lead_id
             WHERE ({proj_sql})
               AND l.attribution_verified = TRUE
               AND l.attribution_channel = 'ai_recommendation'
            """.replace("org_id", "p.org_id").replace("manager_user_id", "p.manager_user_id"),
            proj_params,
        )
        ai_projects = int((cur.fetchone() or {}).get("c") or 0)

    funnel = compute_transfer_funnel(
        {
            "exposure": exposures,
            "click": clicks,
            "lead": leads,
            "cooperation": cooperations,
            "project": projects,
            "closed_won": won,
        },
        ai_attributed_counts={
            "exposure": ai_exposures,
            "click": ai_clicks,
            "lead": ai_leads,
            "cooperation": ai_cooperations,
            "project": ai_projects,
            "closed_won": ai_won,
        },
    )
    funnel["dataSources"] = data_sources
    funnel["attributionBreakdown"] = attribution_breakdown
    return funnel


def compute_transfer_funnel(
    counts_by_stage: dict[str, int],
    *,
    ai_attributed_counts: dict[str, int] | None = None,
) -> dict[str, Any]:
    """全链路漏斗统计：区分自然流量（organic）与 AI 归因（aiAttributed）。"""
    total_stages: dict[str, int] = {}
    ai_stages: dict[str, int] = {}
    organic_stages: dict[str, int] = {}
    ai_src = ai_attributed_counts or {}

    for st in _FUNNEL_STAGES:
        tot = max(0, int(counts_by_stage.get(st) or 0))
        ai_val = max(0, min(tot, int(ai_src.get(st) or 0)))
        total_stages[st] = tot
        ai_stages[st] = ai_val
        organic_stages[st] = tot - ai_val

    exposures = total_stages["exposure"]
    leads = total_stages["lead"]
    won = total_stages["closed_won"]
    return {
        "stages": list(_FUNNEL_STAGES),
        "total": total_stages,
        "aiAttributed": ai_stages,
        "organic": organic_stages,
        "rates": {
            "exposureToLeadRate": round(leads / exposures, 4) if exposures > 0 else 0.0,
            "leadToWonRate": round(won / leads, 4) if leads > 0 else 0.0,
            "aiShareOfLeads": round(ai_stages["lead"] / leads, 4) if leads > 0 else 0.0,
        },
    }
