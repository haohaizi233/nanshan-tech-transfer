"""技术经理工作台、双向匹配、项目里程碑、机构画像、智能提醒门控与全链路漏斗（Phase P7 / E01-E07）。"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from core.errors import bad_request, conflict, not_found
from db import get_cursor

from modules.audit.service import record as audit_record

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
    allowed = LEAD_TRANSITIONS[from_stage]
    if to_stage not in allowed:
        raise conflict(f"线索状态不允许从 {from_stage} 流转到 {to_stage}")


def validate_project_transition(from_status: str, to_status: str) -> None:
    if from_status not in PROJECT_TRANSITIONS:
        raise bad_request(f"未知项目状态: {from_status}")
    if to_status not in PROJECT_TRANSITIONS[from_status]:
        raise conflict(f"项目状态不允许从 {from_status} 流转到 {to_status}")


def _scope_org_ids(scope: dict[str, Any] | None) -> list[int]:
    if not scope or scope.get("isPlatformAdmin"):
        return []
    raw = scope.get("orgIds")
    if raw:
        return [int(x) for x in raw]
    if scope.get("orgId") is not None:
        return [int(scope["orgId"])]
    return []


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
        "nextFollowupAt": row["next_followup_at"].isoformat() if hasattr(row.get("next_followup_at"), "isoformat") else row.get("next_followup_at"),
        "summary": row.get("summary") or "",
        "version": int(row.get("version") or 1),
        "createdAt": row["created_at"].isoformat() if hasattr(row.get("created_at"), "isoformat") else None,
        "updatedAt": row["updated_at"].isoformat() if hasattr(row.get("updated_at"), "isoformat") else None,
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

    org_id = body.get("orgId")
    if not actor.get("isPlatformAdmin"):
        allowed_orgs = _scope_org_ids(actor)
        if org_id is not None and allowed_orgs and int(org_id) not in allowed_orgs:
            raise conflict("无权跨机构创建线索")
        if org_id is None and allowed_orgs:
            org_id = allowed_orgs[0]

    with get_cursor(commit=True) as cur:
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
                body.get("achievementId"),
                body.get("demandId"),
                org_id,
                body.get("managerUserId") or actor.get("userId"),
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
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"sourceType": source_type, "priority": priority},
            request_id=request_id,
            cur=cur,
        )
    return _format_lead(row)


def list_leads(args: dict[str, Any], scope: dict[str, Any]) -> dict[str, Any]:
    page = max(1, int(args.get("page") or 1))
    page_size = max(1, min(50, int(args.get("pageSize") or 20)))
    where: list[str] = []
    params: list[Any] = []

    org_ids = _scope_org_ids(scope)
    if org_ids:
        ph = ",".join(["%s"] * len(org_ids))
        where.append(f"org_id IN ({ph})")
        params.extend(org_ids)
    if args.get("stage"):
        where.append("stage = %s")
        params.append(str(args["stage"]).strip())
    if args.get("priority"):
        where.append("priority = %s")
        params.append(str(args["priority"]).strip())

    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    with get_cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS total FROM transfer_lead {where_sql}", params)
        total = int((cur.fetchone() or {}).get("total") or 0)
        cur.execute(
            f"SELECT * FROM transfer_lead {where_sql} ORDER BY updated_at DESC, id DESC LIMIT %s OFFSET %s",
            params + [page_size, (page - 1) * page_size],
        )
        rows = [_format_lead(r) for r in (cur.fetchall() or [])]
    return {"total": total, "page": page, "pageSize": page_size, "list": rows}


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

    with get_cursor(commit=True) as cur:
        cur.execute("SELECT * FROM transfer_lead WHERE id = %s", (lead_id,))
        row = cur.fetchone()
        if not row:
            raise not_found("线索不存在")
        org_ids = _scope_org_ids(actor)
        if org_ids and row.get("org_id") not in org_ids:
            raise conflict("无权操作其他机构线索")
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
            (to_stage, body.get("nextFollowupAt"), lead_id, int(version)),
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
            (lead_id, actor["userId"], note, row["stage"], to_stage, body.get("nextFollowupAt")),
        )
        audit_record(
            "transfer_lead.transition",
            "transfer_lead",
            resource_id=lead_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"from": row["stage"], "to": to_stage},
            request_id=request_id,
            cur=cur,
        )
    return _format_lead(updated)


def list_overdue_leads(scope: dict[str, Any], *, now: datetime | None = None) -> list[dict[str, Any]]:
    cutoff = now or datetime.now(UTC)
    where = ["stage NOT IN ('closed_won', 'closed_lost')", "next_followup_at IS NOT NULL", "next_followup_at < %s"]
    params: list[Any] = [cutoff]
    org_ids = _scope_org_ids(scope)
    if org_ids:
        ph = ",".join(["%s"] * len(org_ids))
        where.append(f"org_id IN ({ph})")
        params.extend(org_ids)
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
    src_text = " ".join(
        str(source_item.get(k) or "")
        for k in ("title", "tech_intro", "description", "region")
    )
    src_tokens = _tokenize_zh_en(src_text)
    if not src_tokens:
        return []

    matches: list[dict[str, Any]] = []
    for cand in candidates:
        if cand.get("status") != "published" or cand.get("deleted_at") is not None:
            continue
        if source_owner is not None and cand.get("owner_user_id") == source_owner:
            continue
        cand_text = " ".join(
            str(cand.get(k) or "")
            for k in ("title", "tech_intro", "description", "region")
        )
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


def create_or_get_match_task(
    actor: dict[str, Any],
    source_type: str,
    source_id: int,
    idempotency_key: str,
) -> dict[str, Any]:
    if source_type not in {"achievement", "demand"}:
        raise bad_request("source_type 必须为 achievement 或 demand")
    key = str(idempotency_key or "").strip()[:96]
    if not key:
        raise bad_request("idempotencyKey 不能为空")

    with get_cursor(commit=True) as cur:
        cur.execute("SELECT * FROM bidirectional_match_task WHERE idempotency_key = %s", (key,))
        existing = cur.fetchone()
        if existing:
            return {
                "id": existing["id"],
                "idempotencyKey": existing["idempotency_key"],
                "sourceType": existing["source_type"],
                "sourceId": existing["source_id"],
                "status": existing["status"],
                "matchedCount": int(existing.get("matched_count") or 0),
                "reused": True,
            }
        cur.execute(
            """
            INSERT INTO bidirectional_match_task (idempotency_key, source_type, source_id, status)
            VALUES (%s, %s, %s, 'queued')
            RETURNING *
            """,
            (key, source_type, int(source_id)),
        )
        created = cur.fetchone()
    return {
        "id": created["id"],
        "idempotencyKey": created["idempotency_key"],
        "sourceType": created["source_type"],
        "sourceId": created["source_id"],
        "status": created["status"],
        "matchedCount": 0,
        "reused": False,
    }


def create_project(actor: dict[str, Any], body: dict[str, Any], request_id: str | None = None) -> dict[str, Any]:
    title = str(body.get("title") or "").strip()[:200]
    if not title:
        raise bad_request("项目名称不能为空")
    with get_cursor(commit=True) as cur:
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
                body.get("leadId"),
                body.get("cooperationIntentId"),
                title,
                body.get("achievementId"),
                body.get("demandId"),
                body.get("orgId"),
                body.get("managerUserId") or actor.get("userId"),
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
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"title": title},
            request_id=request_id,
            cur=cur,
        )
    return {
        "id": row["id"],
        "title": row["title"],
        "status": row["status"],
        "leadId": row.get("lead_id"),
        "riskLevel": row.get("risk_level") or "low",
    }


def list_projects(args: dict[str, Any], scope: dict[str, Any]) -> dict[str, Any]:
    page = max(1, int(args.get("page") or 1))
    page_size = max(1, min(50, int(args.get("pageSize") or 20)))
    where: list[str] = []
    params: list[Any] = []
    org_ids = _scope_org_ids(scope)
    if org_ids:
        ph = ",".join(["%s"] * len(org_ids))
        where.append(f"org_id IN ({ph})")
        params.extend(org_ids)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    with get_cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS total FROM transfer_project {where_sql}", params)
        total = int((cur.fetchone() or {}).get("total") or 0)
        cur.execute(
            f"SELECT * FROM transfer_project {where_sql} ORDER BY updated_at DESC, id DESC LIMIT %s OFFSET %s",
            params + [page_size, (page - 1) * page_size],
        )
        rows = [
            {
                "id": r["id"],
                "title": r["title"],
                "status": r["status"],
                "leadId": r.get("lead_id"),
                "riskLevel": r.get("risk_level") or "low",
            }
            for r in (cur.fetchall() or [])
        ]
    return {"total": total, "page": page, "pageSize": page_size, "list": rows}


def add_project_milestone(actor: dict[str, Any], project_id: int, body: dict[str, Any]) -> dict[str, Any]:
    title = str(body.get("title") or "").strip()[:200]
    if not title:
        raise bad_request("里程碑标题不能为空")
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT id FROM transfer_project WHERE id = %s", (project_id,))
        if not cur.fetchone():
            raise not_found("转化项目不存在")
        cur.execute(
            """
            INSERT INTO transfer_project_milestone (project_id, title, due_at, status, deliverable_summary)
            VALUES (%s, %s, %s, 'pending', %s)
            RETURNING *
            """,
            (project_id, title, body.get("dueAt"), str(body.get("deliverableSummary") or "")[:1000]),
        )
        row = cur.fetchone()
    return {
        "id": row["id"],
        "projectId": row["project_id"],
        "title": row["title"],
        "status": row["status"],
    }


def update_milestone_status(
    milestone_id: int,
    status: str,
    deliverable_summary: str | None = None,
) -> dict[str, Any]:
    if status not in _VALID_MILESTONE_STATUSES:
        raise bad_request(f"非法里程碑状态: {status}")
    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            UPDATE transfer_project_milestone
               SET status = %s,
                   deliverable_summary = COALESCE(%s, deliverable_summary),
                   completed_at = CASE WHEN %s = 'completed' THEN NOW() ELSE completed_at END
             WHERE id = %s
            RETURNING *
            """,
            (status, deliverable_summary, status, milestone_id),
        )
        row = cur.fetchone()
        if not row:
            raise not_found("里程碑不存在")
    return {"id": row["id"], "projectId": row["project_id"], "status": row["status"]}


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
