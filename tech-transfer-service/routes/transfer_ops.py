"""技术转移业务闭环路由（Phase P7 / P5-P8-R1 Batch A 资源授权加固）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Request

from config import settings
from core.middleware import transfer_ops_identity
from core.resource_scope import build_scope_filter, resolve_resource_scope
from core.response import get_request_id, success
from db import get_cursor
from modules.transfer_ops.service import (
    add_project_milestone,
    assign_project_manager,
    compute_transfer_funnel,
    create_lead,
    create_or_get_match_task,
    create_project,
    delete_milestone,
    get_lead,
    get_project,
    list_lead_followups,
    list_leads,
    list_overdue_leads,
    list_project_milestones,
    list_projects,
    transition_lead,
    update_milestone_status,
    update_project_status,
)

router = APIRouter(prefix=f"{settings.API_PREFIX}/admin/transfer-ops", tags=["transfer-ops"])


@router.get("/leads")
def route_list_leads(request: Request, scope: dict = Depends(transfer_ops_identity)):
    return success(list_leads(dict(request.query_params), scope))


@router.post("/leads")
def route_create_lead(body: dict[str, Any] = Body(...), scope: dict = Depends(transfer_ops_identity)):
    return success(create_lead(scope, body, get_request_id()), "线索已创建")


@router.get("/leads/overdue")
def route_overdue_leads(scope: dict = Depends(transfer_ops_identity)):
    return success({"list": list_overdue_leads(scope)})


@router.get("/leads/{lead_id}")
def route_get_lead(lead_id: int, scope: dict = Depends(transfer_ops_identity)):
    return success(get_lead(scope, lead_id))


@router.get("/leads/{lead_id}/followups")
def route_list_lead_followups(lead_id: int, scope: dict = Depends(transfer_ops_identity)):
    return success({"list": list_lead_followups(scope, lead_id)})


@router.post("/leads/{lead_id}/transition")
def route_transition_lead(
    lead_id: int,
    body: dict[str, Any] = Body(...),
    scope: dict = Depends(transfer_ops_identity),
):
    return success(transition_lead(scope, lead_id, body, get_request_id()), "线索阶段已更新")


@router.post("/matches/tasks")
def route_create_match_task(body: dict[str, Any] = Body(...), scope: dict = Depends(transfer_ops_identity)):
    return success(
        create_or_get_match_task(
            scope,
            str(body.get("sourceType") or ""),
            int(body.get("sourceId") or 0),
            str(body.get("idempotencyKey") or ""),
            get_request_id(),
        ),
        "匹配任务已受理",
    )


@router.get("/projects")
def route_list_projects(request: Request, scope: dict = Depends(transfer_ops_identity)):
    return success(list_projects(dict(request.query_params), scope))


@router.post("/projects")
def route_create_project(body: dict[str, Any] = Body(...), scope: dict = Depends(transfer_ops_identity)):
    return success(create_project(scope, body, get_request_id()), "转化项目已创建")


@router.get("/projects/{project_id}")
def route_get_project(project_id: int, scope: dict = Depends(transfer_ops_identity)):
    return success(get_project(scope, project_id))


@router.post("/projects/{project_id}/status")
def route_update_project_status(
    project_id: int,
    body: dict[str, Any] = Body(...),
    scope: dict = Depends(transfer_ops_identity),
):
    return success(update_project_status(scope, project_id, body, get_request_id()), "项目状态已更新")


@router.post("/projects/{project_id}/manager")
def route_assign_project_manager(
    project_id: int,
    body: dict[str, Any] = Body(...),
    scope: dict = Depends(transfer_ops_identity),
):
    return success(assign_project_manager(scope, project_id, body, get_request_id()), "项目负责人已更新")


@router.get("/projects/{project_id}/milestones")
def route_list_milestones(project_id: int, scope: dict = Depends(transfer_ops_identity)):
    return success({"list": list_project_milestones(scope, project_id)})


@router.post("/projects/{project_id}/milestones")
def route_add_milestone(
    project_id: int,
    body: dict[str, Any] = Body(...),
    scope: dict = Depends(transfer_ops_identity),
):
    return success(add_project_milestone(scope, project_id, body, get_request_id()), "里程碑已添加")


@router.patch("/milestones/{milestone_id}")
def route_update_milestone(
    milestone_id: int,
    body: dict[str, Any] = Body(...),
    scope: dict = Depends(transfer_ops_identity),
):
    return success(
        update_milestone_status(
            scope,
            milestone_id,
            str(body.get("status") or ""),
            body.get("deliverableSummary"),
            get_request_id(),
        ),
        "里程碑已更新",
    )


@router.delete("/milestones/{milestone_id}")
def route_delete_milestone(milestone_id: int, scope: dict = Depends(transfer_ops_identity)):
    return success(delete_milestone(scope, milestone_id, get_request_id()), "里程碑已删除")


@router.get("/funnel")
def route_transfer_funnel(scope: dict = Depends(transfer_ops_identity)):
    res_scope = resolve_resource_scope(scope)
    lead_sql, lead_params = build_scope_filter(res_scope, "org_id", owner_column="manager_user_id")
    proj_sql, proj_params = build_scope_filter(res_scope, "org_id", owner_column="manager_user_id")
    with get_cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS c FROM transfer_lead WHERE {lead_sql}", lead_params)
        leads = int((cur.fetchone() or {}).get("c") or 0)
        cur.execute(
            f"SELECT COUNT(*) AS c FROM transfer_lead WHERE {lead_sql} AND recommendation_id IS NOT NULL",
            lead_params,
        )
        ai_leads = int((cur.fetchone() or {}).get("c") or 0)
        cur.execute(
            f"SELECT COUNT(*) AS c FROM transfer_lead WHERE {lead_sql} AND stage = 'closed_won'",
            lead_params,
        )
        won = int((cur.fetchone() or {}).get("c") or 0)
        cur.execute(f"SELECT COUNT(*) AS c FROM transfer_project WHERE {proj_sql}", proj_params)
        projects = int((cur.fetchone() or {}).get("c") or 0)
        cur.execute("SELECT COUNT(*) AS c FROM cooperation_intent")
        cooperations = int((cur.fetchone() or {}).get("c") or 0)
    return success(
        compute_transfer_funnel(
            {
                "exposure": 0,
                "click": 0,
                "lead": leads,
                "cooperation": cooperations,
                "project": projects,
                "closed_won": won,
            },
            ai_attributed_counts={"lead": ai_leads},
        )
    )
