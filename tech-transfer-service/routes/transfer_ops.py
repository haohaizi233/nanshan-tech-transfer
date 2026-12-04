"""技术转移业务闭环路由（Phase P7 / P5-P8-R1 Batch A 资源授权加固）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Request

from config import settings
from core.middleware import transfer_ops_identity
from core.response import get_request_id, success
from modules.transfer_ops.service import (
    add_project_milestone,
    assign_lead_manager,
    assign_project_manager,
    cancel_match_task,
    convert_lead_to_project,
    create_lead,
    create_or_get_match_task,
    create_project,
    delete_milestone,
    get_lead,
    get_match_task,
    get_notification_preference,
    get_project,
    get_transfer_funnel,
    list_lead_followups,
    list_leads,
    list_match_tasks,
    list_overdue_leads,
    list_project_milestones,
    list_projects,
    retry_match_task,
    transition_lead,
    update_milestone_status,
    update_notification_preference,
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


@router.post("/leads/{lead_id}/assign")
def route_assign_lead_manager(
    lead_id: int,
    body: dict[str, Any] = Body(...),
    scope: dict = Depends(transfer_ops_identity),
):
    return success(assign_lead_manager(scope, lead_id, body, get_request_id()), "线索负责人已更新")


@router.post("/leads/{lead_id}/convert-project")
def route_convert_lead_to_project(
    lead_id: int,
    body: dict[str, Any] = Body(default={}),
    scope: dict = Depends(transfer_ops_identity),
):
    return success(convert_lead_to_project(scope, lead_id, body, get_request_id()), "线索已转为转化项目")


@router.get("/matches/tasks")
def route_list_match_tasks(request: Request, scope: dict = Depends(transfer_ops_identity)):
    return success(list_match_tasks(dict(request.query_params), scope))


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


@router.get("/matches/tasks/{task_id}")
def route_get_match_task(task_id: int, scope: dict = Depends(transfer_ops_identity)):
    return success(get_match_task(scope, task_id))


@router.post("/matches/tasks/{task_id}/retry")
def route_retry_match_task(task_id: int, scope: dict = Depends(transfer_ops_identity)):
    return success(retry_match_task(scope, task_id, get_request_id()), "匹配任务已重新入队")


@router.post("/matches/tasks/{task_id}/cancel")
def route_cancel_match_task(task_id: int, scope: dict = Depends(transfer_ops_identity)):
    return success(cancel_match_task(scope, task_id, get_request_id()), "匹配任务已取消")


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


@router.get("/notification-preferences")
def route_get_notification_preference(scope: dict = Depends(transfer_ops_identity)):
    return success(get_notification_preference(scope))


@router.put("/notification-preferences")
def route_update_notification_preference(
    body: dict[str, Any] = Body(...),
    scope: dict = Depends(transfer_ops_identity),
):
    return success(update_notification_preference(scope, body), "提醒偏好已保存")


@router.get("/funnel")
def route_transfer_funnel(scope: dict = Depends(transfer_ops_identity)):
    return success(get_transfer_funnel(scope))
