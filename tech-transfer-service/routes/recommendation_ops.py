"""AI 推荐运营中心路由（Phase P4 Batch A）。"""

from fastapi import APIRouter, Depends, Request

from core.middleware import admin_identity
from core.response import success
from modules.recommendation_ops.service import (
    get_ai_overview,
    get_ai_recommendation_detail,
    list_ai_recommendations,
)

router = APIRouter(prefix="/api/tech-transfer/v1")


@router.get("/admin/ai/overview", tags=["admin-ai"])
def admin_ai_overview(request: Request, admin: dict = Depends(admin_identity)):
    return success(get_ai_overview(request.query_params.get("days")))


@router.get("/admin/ai/recommendations", tags=["admin-ai"])
def admin_ai_recommendations(request: Request, admin: dict = Depends(admin_identity)):
    qp = request.query_params
    try:
        page = int(qp.get("page") or 1)
    except ValueError:
        page = 1
    try:
        page_size = int(qp.get("pageSize") or 10)
    except ValueError:
        page_size = 10
    return success(
        list_ai_recommendations(
            page=page,
            page_size=page_size,
            status=qp.get("status") or "",
            keyword=qp.get("keyword") or "",
        )
    )


@router.get("/admin/ai/recommendations/{turn_id}", tags=["admin-ai"])
def admin_ai_recommendation_detail(turn_id: str, admin: dict = Depends(admin_identity)):
    return success(get_ai_recommendation_detail(turn_id))
