"""内容生态治理路由 —— 关键词过滤 / 自动审核记录 / 举报人工复核。

用户端：POST /reports、GET /me/reports
管理端：GET /admin/moderation/*、GET|POST|PATCH|DELETE /admin/moderation/sensitive-words、
        GET /admin/reports、POST /admin/reports/{id}/handle
"""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from core.middleware import admin_identity, identity
from core.request_schemas import (
    ContentReportRequest,
    ReportHandleRequest,
    SensitiveWordCreateRequest,
    SensitiveWordUpdateRequest,
    TextModerationRequest,
)
from core.response import get_request_id, success
from modules.moderation.service import (
    add_sensitive_word,
    create_report,
    delete_sensitive_word,
    handle_report,
    list_moderation_records,
    list_my_reports,
    list_reports,
    list_sensitive_words,
    moderate_text,
    moderation_summary,
    update_sensitive_word,
)

router = APIRouter(prefix="/api/tech-transfer/v1", tags=["content-governance"])


# ── 用户端：举报入口 ─────────────────────────────────────────


@router.post("/reports", status_code=201)
def report_create(body: ContentReportRequest, user: dict = Depends(identity)):
    data = create_report(user, body.as_dict(), request_id=get_request_id())
    return JSONResponse(status_code=201, content=success(data, "举报已提交，感谢你的反馈"))


@router.get("/me/reports")
def report_mine(request: Request, user: dict = Depends(identity)):
    return success(list_my_reports(user["userId"], request.query_params))


# ── 管理端：自动审核 ─────────────────────────────────────────


@router.get("/admin/moderation/summary")
def admin_moderation_summary(admin: dict = Depends(admin_identity)):
    return success(moderation_summary())


@router.get("/admin/moderation/records")
def admin_moderation_records(request: Request, admin: dict = Depends(admin_identity)):
    return success(list_moderation_records(request.query_params))


@router.post("/admin/moderation/check")
def admin_moderation_check(body: TextModerationRequest, admin: dict = Depends(admin_identity)):
    """运营自测：输入一段文本即时查看关键词命中与处置级别（同时留痕）。"""
    result = moderate_text(
        body.text,
        target_type="manual_probe",
        user_id=admin.get("userId"),
        request_id=get_request_id(),
        source="admin_probe",
    )
    return success(result)


# ── 管理端：关键词库 ─────────────────────────────────────────


@router.get("/admin/moderation/sensitive-words")
def admin_words_list(request: Request, admin: dict = Depends(admin_identity)):
    return success(list_sensitive_words(request.query_params))


@router.post("/admin/moderation/sensitive-words", status_code=201)
def admin_words_create(body: SensitiveWordCreateRequest, admin: dict = Depends(admin_identity)):
    data = add_sensitive_word(admin, body.as_dict(), request_id=get_request_id())
    return JSONResponse(status_code=201, content=success(data, "关键词已添加"))


@router.patch("/admin/moderation/sensitive-words/{word_id}")
def admin_words_update(
    word_id: int, body: SensitiveWordUpdateRequest, admin: dict = Depends(admin_identity)
):
    return success(update_sensitive_word(admin, word_id, body.as_dict(), request_id=get_request_id()))


@router.delete("/admin/moderation/sensitive-words/{word_id}")
def admin_words_delete(word_id: int, admin: dict = Depends(admin_identity)):
    return success(delete_sensitive_word(admin, word_id, request_id=get_request_id()))


# ── 管理端：举报人工复核 ─────────────────────────────────────


@router.get("/admin/reports")
def admin_reports_list(request: Request, admin: dict = Depends(admin_identity)):
    return success(list_reports(request.query_params))


@router.post("/admin/reports/{report_id}/handle")
def admin_reports_handle(
    report_id: int, body: ReportHandleRequest, admin: dict = Depends(admin_identity)
):
    data = handle_report(admin, report_id, body.as_dict(), request_id=get_request_id())
    return success(data, "复核完成")
