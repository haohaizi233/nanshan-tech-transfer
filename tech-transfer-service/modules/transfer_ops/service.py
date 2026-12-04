"""技术经理工作台、双向匹配、项目里程碑、机构画像、智能提醒门控与全链路漏斗（Phase P7 / P5-P8-R1 Batch A 加固）。"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any

from psycopg2.errors import UniqueViolation

from core.errors import bad_request, conflict
from core.resource_scope import build_scope_filter
from db import get_cursor
from modules.audit.service import record as audit_record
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
        ach_id = body.get("achievementId")
        dmd_id = body.get("demandId")
        if ach_id is not None:
            verify_linked_content(cur, scope, "achievement", int(ach_id))
        if dmd_id is not None:
            verify_linked_content(cur, scope, "demand", int(dmd_id))

        cur.execute(
            """
            INSERT INTO transfer_lead (
                source_type, source_id, recommendation_id, achievement_id, demand_id,
                org_id, manager_user_id, priority, stage, next_followup_at, summary
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'new', %s, %s)
            RETURNING *
            """,
            (
                source_type,
                body.get("sourceId"),
                body.get("recommendationId"),
                ach_id,
                dmd_id,
                org_id,
                manager_id,
                priority,
                body.get("nextFollowupAt"),
                summary,
            ),
        )
        row = cur.fetchone()
        audit_record(
            "transfer_lead.create",
            "transfer_lead",
            resource_id=row["id"],
            actor_user_id=scope.user_id,
            actor_user_no=actor.get("userNo", ""),
            details={"sourceType": source_type, "priority": priority, "orgId": org_id},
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


def compute_bidirectional_matches(
    source_type: str,
    source_item: dict[str, Any],
    candidates: list[dict[str, Any]],
    *,
    min_score: float = 0.15,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """成果→需求 / 需求→成果 双向匹配（内置未发布/同主过滤与可解释依据）。"""
    if source_type not in {"achievement", "demand"}:
        raise bad_request("source_type 必须为 achievement 或 demand")

    source_owner = source_item.get("owner_user_id")
    src_text = " ".join(str(source_item.get(k) or "") for k in ("title", "tech_intro", "description", "region"))
    src_tokens = _tokenize_zh_en(src_text)
    if not src_tokens:
        return []

    matches: list[dict[str, Any]] = []
    for cand in candidates:
        if cand.get("status") != "published" or cand.get("deleted_at") is not None:
            continue
        if source_owner is not None and cand.get("owner_user_id") == source_owner:
            continue
        cand_text = " ".join(str(cand.get(k) or "") for k in ("title", "tech_intro", "description", "region"))
        cand_tokens = _tokenize_zh_en(cand_text)
        overlap = src_tokens & cand_tokens
        if not overlap:
            continue
        score = len(overlap) / max(1, min(len(src_tokens), len(cand_tokens)))
        score = round(min(1.0, score), 4)
        if score < min_score:
            continue
        matches.append(
            {
                "targetType": "demand" if source_type == "achievement" else "achievement",
                "targetId": int(cand["id"]),
                "title": cand.get("title") or "",
                "score": score,
                "matchedTerms": sorted(overlap)[:8],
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

        try:
            cur.execute(
                """
                INSERT INTO bidirectional_match_task (
                    idempotency_scope, idempotency_key, actor_user_id, org_id,
                    request_digest, source_type, source_id, status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'queued')
                RETURNING *
                """,
                (idem_scope, key, scope.user_id, resolved_org, digest, source_type, int(source_id)),
            )
            created = cur.fetchone()
        except UniqueViolation:
            cur.execute(
                "SELECT * FROM bidirectional_match_task WHERE idempotency_scope = %s AND idempotency_key = %s",
                (idem_scope, key),
            )
            existing = cur.fetchone()
            if not existing or (existing.get("request_digest") and existing["request_digest"] != digest):
                raise conflict("幂等键冲突：并发请求参数不一致") from None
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


def create_project(actor: dict[str, Any], body: dict[str, Any], request_id: str | None = None) -> dict[str, Any]:
    title = str(body.get("title") or "").strip()[:200]
    if not title:
        raise bad_request("项目名称不能为空")

    scope = resolve_transfer_scope(actor)
    lead_id = body.get("leadId")
    coop_id = body.get("cooperationIntentId")
    ach_id = body.get("achievementId")
    dmd_id = body.get("demandId")

    with get_cursor(commit=True) as cur:
        target_org_id = assert_org_writable(cur, scope, body.get("orgId"))
        manager_id = assert_manager_assignable(
            cur,
            scope,
            int(body.get("managerUserId") or scope.user_id),
            target_org_id,
        )

        lead_row = verify_linked_lead(cur, scope, int(lead_id), target_org_id) if lead_id is not None else None
        coop_row = verify_linked_cooperation(cur, scope, int(coop_id)) if coop_id is not None else None

        if ach_id is not None:
            verify_linked_content(cur, scope, "achievement", int(ach_id))
        if dmd_id is not None:
            verify_linked_content(cur, scope, "demand", int(dmd_id))

        # 业务一致性校验：线索/合作意向与成果/需求之间不能指向冲突资源
        if lead_row:
            if lead_row.get("achievement_id") and ach_id is not None and int(lead_row["achievement_id"]) != int(ach_id):
                raise bad_request("项目关联成果与线索记录不一致")
            if lead_row.get("demand_id") and dmd_id is not None and int(lead_row["demand_id"]) != int(dmd_id):
                raise bad_request("项目关联需求与线索记录不一致")
            if ach_id is None and lead_row.get("achievement_id"):
                ach_id = lead_row["achievement_id"]
            if dmd_id is None and lead_row.get("demand_id"):
                dmd_id = lead_row["demand_id"]

        if coop_row:
            c_type = coop_row.get("target_type")
            c_tid = coop_row.get("target_id")
            if c_type == "achievement":
                if ach_id is not None and int(ach_id) != int(c_tid):
                    raise bad_request("项目关联成果与合作意向目标不一致")
                if ach_id is None:
                    ach_id = c_tid
            elif c_type == "demand":
                if dmd_id is not None and int(dmd_id) != int(c_tid):
                    raise bad_request("项目关联需求与合作意向目标不一致")
                if dmd_id is None:
                    dmd_id = c_tid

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
        row = cur.fetchone()
        audit_record(
            "transfer_project.create",
            "transfer_project",
            resource_id=row["id"],
            actor_user_id=scope.user_id,
            actor_user_no=actor.get("userNo", ""),
            details={"title": title, "orgId": target_org_id, "managerUserId": manager_id},
            request_id=request_id,
            cur=cur,
        )
    return _format_project(row)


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
