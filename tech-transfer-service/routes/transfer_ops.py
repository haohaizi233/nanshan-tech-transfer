"""技术转移业务闭环路由（Phase P7 / E01-E07）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Request

from config import settings
from core.middleware import backend_identity
from core.response import get_request_id, success
from db import get_cursor
from modules.transfer_ops.service import (
    add_project_milestone,
    compute_transfer_funnel,
    create_lead,
    create_or_get_match_task,
    create_project,
    list_leads,
    list_overdue_leads,
    list_projects,
    transition_lead,
)

router = APIRouter(prefix=f"{settings.API_PREFIX}/admin/transfer-ops", tags=["transfer-ops"])


@router.get("/leads")
def route_list_leads(request: Request, scope: dict = Depends(backend_identity)):
    return success(list_leads(dict(request.query_params), scope))


@router.post("/leads")
def route_create_lead(body: dict[str, Any] = Body(...), scope: dict = Depends(backend_identity)):
    return success(create_lead(scope, body, get_request_id()), "线索已创建")


@router.post("/leads/{lead_id}/transition")
def route_transition_lead(
    lead_id: int,
    body: dict[str, Any] = Body(...),
    scope: dict = Depends(backend_identity),
):
    return success(transition_lead(scope, lead_id, body, get_request_id()), "线索阶段已更新")


@router.get("/leads/overdue")
def route_overdue_leads(scope: dict = Depends(backend_identity)):
    return success({"list": list_overdue_leads(scope)})


@router.post("/matches/tasks")
def route_create_match_task(body: dict[str, Any] = Body(...), scope: dict = Depends(backend_identity)):
    return success(
        create_or_get_match_task(
            scope,
            str(body.get("sourceType") or ""),
            int(body.get("sourceId") or 0),
            str(body.get("idempotencyKey") or ""),
        ),
        "匹配任务已受理",
    )


@router.get("/projects")
def route_list_projects(request: Request, scope: dict = Depends(backend_identity)):
    return success(list_projects(dict(request.query_params), scope))


@router.post("/projects")
def route_create_project(body: dict[str, Any] = Body(...), scope: dict = Depends(backend_identity)):
    return success(create_project(scope, body, get_request_id()), "转化项目已创建")


@router.post("/projects/{project_id}/milestones")
def route_add_milestone(
    project_id: int,
    body: dict[str, Any] = Body(...),
    scope: dict = Depends(backend_identity),
):
    return success(add_project_milestone(scope, project_id, body), "里程碑已添加")


@router.get("/funnel")
def route_transfer_funnel(scope: dict = Depends(backend_identity)):
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT
              (SELECT COUNT(*) FROM transfer_lead) AS leads,
              (SELECT COUNT(*) FROM transfer_lead WHERE recommendation_id IS NOT NULL) AS ai_leads,
              (SELECT COUNT(*) FROM cooperation_intent) AS cooperations,
              (SELECT COUNT(*) FROM transfer_project) AS projects,
              (SELECT COUNT(*) FROM transfer_lead WHERE stage = 'closed_won') AS won
            """
        )
        row = cur.fetchone() or {}
    return success(
        compute_transfer_funnel(
            {
                "exposure": 0,
                "click": 0,
                "lead": int(row.get("leads") or 0),
                "cooperation": int(row.get("cooperations") or 0),
                "project": int(row.get("projects") or 0),
                "closed_won": int(row.get("won") or 0),
            },
            ai_attributed_counts={"lead": int(row.get("ai_leads") or 0)},
        )
    )
