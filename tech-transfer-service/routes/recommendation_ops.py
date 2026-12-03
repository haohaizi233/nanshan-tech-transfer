"""AI 推荐运营中心路由（Phase P4 Batch A + C + E + F）。"""

from fastapi import APIRouter, Depends, Request

from core.middleware import admin_identity, identity, json_body
from core.request_schemas import AiCardImpressionRequest
from core.response import get_request_id, success
from modules.recommendation_ops.ops_service import (
    create_eval_sample_from_feedback,
    create_strategy_draft,
    create_taxonomy,
    delete_taxonomy,
    diff_taxonomy_draft_vs_published,
    get_ai_funnel,
    get_ai_usage,
    handle_feedback,
    list_eval_samples,
    list_feedback,
    list_lab_runs,
    list_strategies,
    list_taxonomy,
    list_taxonomy_versions,
    publish_strategy,
    publish_taxonomy_version,
    record_recommendation_impression,
    rollback_strategy,
    rollback_taxonomy_version,
    run_lab_comparison,
    run_lab_single,
    submit_recommendation_feedback,
    test_taxonomy_expansion,
    update_strategy_draft,
    update_taxonomy,
    validate_strategy,
)
from modules.recommendation_ops.service import (
    get_ai_overview,
    get_ai_recommendation_detail,
    list_ai_recommendations,
)

router = APIRouter(prefix="/api/tech-transfer/v1")


# ── 用户端曝光与反馈（Batch C/F）────────────────────────────


@router.post("/ai/recommendations/{turn_id}/impressions", tags=["ai"])
def ai_recommendation_impression(turn_id: str, body: AiCardImpressionRequest, user: dict = Depends(identity)):
    return success(record_recommendation_impression(user, turn_id, body))


@router.post("/ai/recommendations/{turn_id}/feedback", tags=["ai"])
def ai_recommendation_feedback(turn_id: str, body: dict = Depends(json_body), user: dict = Depends(identity)):
    return success(submit_recommendation_feedback(user, turn_id, body))


# ── 管理端概览、漏斗、记录与用量（Batch A/C/F）────────────────


@router.get("/admin/ai/overview", tags=["admin-ai"])
def admin_ai_overview(request: Request, admin: dict = Depends(admin_identity)):
    return success(get_ai_overview(request.query_params.get("days")))


@router.get("/admin/ai/funnel", tags=["admin-ai"])
def admin_ai_funnel(request: Request, admin: dict = Depends(admin_identity)):
    qp = request.query_params
    try:
        days = int(qp.get("days") or 7)
    except ValueError:
        days = 7
    try:
        attr_days = int(qp["attributionWindowDays"]) if qp.get("attributionWindowDays") else None
    except ValueError:
        attr_days = None
    return success(
        get_ai_funnel(
            days,
            scene=qp.get("scene") or None,
            strategy_version=qp.get("strategyVersion") or None,
            taxonomy_version=qp.get("taxonomyVersion") or None,
            attribution_window_days=attr_days,
        )
    )


@router.get("/admin/ai/usage", tags=["admin-ai"])
def admin_ai_usage(request: Request, admin: dict = Depends(admin_identity)):
    try:
        days = int(request.query_params.get("days") or 7)
    except ValueError:
        days = 7
    return success({**get_ai_usage(days), "outbox": _usage_outbox_health()})


def _usage_outbox_health() -> dict:
    import json
    import time
    from urllib.parse import urlsplit
    from urllib.request import Request as InternalRequest

    from config import settings
    from modules.ai.chat_runner import private_response
    from modules.ai.chat_runs import configuration_ready

    if not configuration_ready():
        return {"status": "unavailable"}
    agent = urlsplit(settings.AI_CHAT_STREAM_URL)
    request = InternalRequest(
        f"{agent.scheme}://{agent.netloc}/internal/ai/usage-outbox/health",
        headers={"X-AI-Service-Key": settings.AI_INTERNAL_SERVICE_KEY},
    )
    try:
        with private_response(request, time.monotonic() + 1) as response:
            data = json.loads(response.read(2048))
    except (OSError, ValueError):
        return {"status": "unavailable"}
    if not isinstance(data, dict) or data.get("status") not in ("ok", "delayed", "degraded", "unavailable"):
        return {"status": "unavailable"}
    return {
        "status": data["status"],
        **{
            key: data[key]
            for key in ("persistenceFailures", "pending", "deferred", "oldestReadySeconds", "lastSuccessAt")
            if type(data.get(key)) in (int, float)
        },
    }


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


# ── 推荐策略与行业词库（Batch E）──────────────────────────────


@router.get("/admin/ai/strategies", tags=["admin-ai"])
def admin_ai_strategies(admin: dict = Depends(admin_identity)):
    return success(list_strategies())


@router.post("/admin/ai/strategies", status_code=201, tags=["admin-ai"])
def admin_ai_strategies_create(body: dict = Depends(json_body), admin: dict = Depends(admin_identity)):
    return success(create_strategy_draft(admin, body, request_id=get_request_id()))


@router.patch("/admin/ai/strategies/{strategy_id}", tags=["admin-ai"])
def admin_ai_strategies_update(
    strategy_id: int, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)
):
    return success(update_strategy_draft(admin, strategy_id, body, request_id=get_request_id()))


@router.post("/admin/ai/strategies/{strategy_id}/validate", tags=["admin-ai"])
def admin_ai_strategies_validate(strategy_id: int, admin: dict = Depends(admin_identity)):
    return success(validate_strategy(strategy_id))


@router.post("/admin/ai/strategies/{strategy_id}/publish", tags=["admin-ai"])
def admin_ai_strategies_publish(
    strategy_id: int, request: Request, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)
):
    return success(
        publish_strategy(
            admin, strategy_id, body.get("reason") or "", request_id=get_request_id(), request=request, body=body
        )
    )


@router.post("/admin/ai/strategies/{strategy_id}/rollback", tags=["admin-ai"])
def admin_ai_strategies_rollback(
    strategy_id: int, request: Request, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)
):
    return success(
        rollback_strategy(
            admin, strategy_id, body.get("reason") or "", request_id=get_request_id(), request=request, body=body
        )
    )


@router.get("/admin/ai/taxonomy", tags=["admin-ai"])
def admin_ai_taxonomy_list(request: Request, admin: dict = Depends(admin_identity)):
    return success(list_taxonomy(request.query_params.get("keyword") or ""))


@router.post("/admin/ai/taxonomy", status_code=201, tags=["admin-ai"])
def admin_ai_taxonomy_create(body: dict = Depends(json_body), admin: dict = Depends(admin_identity)):
    return success(create_taxonomy(admin, body, request_id=get_request_id()))


@router.patch("/admin/ai/taxonomy/{term_id}", tags=["admin-ai"])
def admin_ai_taxonomy_update(term_id: int, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)):
    return success(update_taxonomy(admin, term_id, body, request_id=get_request_id()))


@router.delete("/admin/ai/taxonomy/{term_id}", tags=["admin-ai"])
def admin_ai_taxonomy_delete(term_id: int, admin: dict = Depends(admin_identity)):
    return success(delete_taxonomy(admin, term_id, request_id=get_request_id()))


@router.post("/admin/ai/taxonomy/test", tags=["admin-ai"])
def admin_ai_taxonomy_test(body: dict = Depends(json_body), admin: dict = Depends(admin_identity)):
    return success(test_taxonomy_expansion(body.get("query") or "", body.get("maxExpanded") or 4))


@router.post("/admin/ai/taxonomy/publish", tags=["admin-ai"])
def admin_ai_taxonomy_publish(
    request: Request,
    body: dict = Depends(json_body),
    admin: dict = Depends(admin_identity),
):
    return success(
        publish_taxonomy_version(
            admin,
            body.get("reason") or "",
            request_id=get_request_id(),
            expected_active_version=body.get("expectedActiveVersion"),
            request=request,
            body=body,
        )
    )


@router.get("/admin/ai/taxonomy/versions", tags=["admin-ai"])
def admin_ai_taxonomy_versions(admin: dict = Depends(admin_identity)):
    return success(list_taxonomy_versions())


@router.get("/admin/ai/taxonomy/diff", tags=["admin-ai"])
def admin_ai_taxonomy_diff(admin: dict = Depends(admin_identity)):
    return success(diff_taxonomy_draft_vs_published())


@router.post("/admin/ai/taxonomy/versions/{version_id}/rollback", tags=["admin-ai"])
def admin_ai_taxonomy_rollback(
    version_id: int,
    request: Request,
    body: dict = Depends(json_body),
    admin: dict = Depends(admin_identity),
):
    return success(
        rollback_taxonomy_version(
            admin,
            version_id,
            body.get("reason") or "",
            request_id=get_request_id(),
            request=request,
            body=body,
        )
    )


# ── 推荐实验室（Batch E）──────────────────────────────────────


@router.get("/admin/ai/lab/runs", tags=["admin-ai"])
def admin_ai_lab_runs(admin: dict = Depends(admin_identity)):
    return success(list_lab_runs())


@router.post("/admin/ai/lab/runs", tags=["admin-ai"])
def admin_ai_lab_run_single(body: dict = Depends(json_body), admin: dict = Depends(admin_identity)):
    return success(run_lab_single(admin, body, request_id=get_request_id()))


@router.post("/admin/ai/lab/comparisons", tags=["admin-ai"])
def admin_ai_lab_compare(body: dict = Depends(json_body), admin: dict = Depends(admin_identity)):
    return success(run_lab_comparison(admin, body, request_id=get_request_id()))


# ── 反馈与评测样本（Batch F）──────────────────────────────────


@router.get("/admin/ai/feedback", tags=["admin-ai"])
def admin_ai_feedback_list(request: Request, admin: dict = Depends(admin_identity)):
    qp = request.query_params
    return success(list_feedback(qp.get("status") or "", qp.get("feedbackType") or ""))


@router.post("/admin/ai/feedback/{fb_id}/handle", tags=["admin-ai"])
def admin_ai_feedback_handle(fb_id: int, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)):
    return success(handle_feedback(admin, fb_id, body, request_id=get_request_id()))


@router.post("/admin/ai/feedback/{fb_id}/create-sample", status_code=201, tags=["admin-ai"])
def admin_ai_feedback_to_sample(fb_id: int, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)):
    return success(create_eval_sample_from_feedback(admin, fb_id, body, request_id=get_request_id()))


@router.get("/admin/ai/samples", tags=["admin-ai"])
def admin_ai_samples_list(admin: dict = Depends(admin_identity)):
    return success(list_eval_samples())
