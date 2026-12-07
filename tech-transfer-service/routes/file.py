"""
file routes — 文件代理路由

Architecture source: 06-api-design.md §uploads
Source: extracted from app.py inline code (Phase A)

错误契约（T008）：FileProxyError 在路由层翻译为 BizError，
走全局统一异常处理器，不再输出 {"code":1,"msg":...} 并行格式。
"""

import re

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse

from config import settings
from core import middleware as _middleware
from core.errors import TT_FILE_40001, TT_FILE_40401, TT_FILE_50201, BizError
from core.file_token import generate_file_token, verify_file_token
from core.middleware import identity, identity_from_access_token, optional_identity
from core.observability import metrics
from core.response import success
from modules.file.service import (
    FileProxyError,
    create_uploaded_file,
    delete_uploaded_file,
    get_uploaded_file,
    get_uploaded_thumbnail,
    proxy_file,
)

router = APIRouter(tags=["file"])

# FileProxyError.http_status → 统一错误码（HTTP 语义保持不变）
_FILE_ERROR_MAP = {
    400: TT_FILE_40001,
    404: TT_FILE_40401,
    413: TT_FILE_40001,
    502: TT_FILE_50201,
}


@router.get("/api/file/{file_id}")
def get_file(file_id: str, request: Request):
    try:
        path, mime = proxy_file(file_id)
    except FileProxyError as e:
        code, _msg, status = _FILE_ERROR_MAP.get(e.http_status, TT_FILE_50201)
        raise BizError(code, e.msg, status)
    import logging

    logging.getLogger("nanshan.deprecation").warning(
        "legacy file route called path=%s ua=%s",
        request.url.path,
        request.headers.get("user-agent", "")[:80],
    )
    resp = FileResponse(path, media_type=mime)
    resp.headers["Deprecation"] = "true"
    resp.headers["Link"] = '</api/tech-transfer/v1/files/{file_id}>; rel="successor-version"'
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return resp


@router.post("/api/tech-transfer/v1/files", status_code=201, summary="上传成果/需求媒体")
async def upload_file(file: UploadFile = File(...), user: dict = Depends(identity)):
    # M5: 按用户日配额（50 个/天）+ 突发频控（20 次/5 分钟），防磁盘耗尽
    from core.rate_limit import check_user_daily_quota, check_user_rate

    check_user_rate(user["userId"], "file_upload", limit=20, window_s=300)
    check_user_daily_quota(user["userId"], "file_upload", limit=50)
    # E3: Content-Type 白名单校验，防止上传可执行文件/XSS
    _ALLOWED_CONTENT_TYPES = {
        "image/jpeg",
        "image/png",
        "image/gif",
        "image/webp",
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/msword",
        "application/vnd.ms-excel",
        "application/vnd.ms-powerpoint",
        "video/mp4",
        "video/quicktime",
        "audio/mpeg",
        "audio/wav",
        "text/plain",
    }
    content_type = (file.content_type or "").split(";")[0].strip().lower()
    if content_type not in _ALLOWED_CONTENT_TYPES:
        from core.errors import bad_request

        raise bad_request(f"不支持的文件类型: {content_type}")
    # UploadFile 不调用 read() 无上限后直接落盘，先受限读取，拒绝大文件以防内存耗尽。
    max_bytes = __import__("config").settings.MAX_UPLOAD_BYTES
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        from core.errors import bad_request

        raise bad_request(f"文件不能超过 {max_bytes // 1024 // 1024}MB")
    result = create_uploaded_file(user["userId"], file.filename or "upload", file.content_type or "", data)
    return success(result, "上传成功")


def _can_review_import_media(actor_id: int | None) -> bool:
    """实时查 user_role 表判定平台管理员，不信任 JWT roles 快照。"""
    if actor_id is None:
        return False
    from db import get_cursor

    with get_cursor() as cur:
        cur.execute(
            "SELECT 1 FROM user_role WHERE user_id = %s AND role_code = 'admin'",
            (actor_id,),
        )
        return cur.fetchone() is not None


def _sanitize_download_filename(name: str | None) -> str:
    raw = str(name or "file")
    cleaned = re.sub(r'[\x00-\x1f\x7f"\\;]+', "_", raw).strip()
    return (cleaned[:180] or "file")


@router.get("/api/tech-transfer/v1/files/{file_id}", summary="读取已授权上传文件")
def get_uploaded(request: Request, file_id: int, variant: str = "", user: dict = Depends(optional_identity)):
    actor = user
    used_legacy_query_token = False
    if actor.get("userId") is None:
        # L3: 优先校验短时效 file_token（HMAC 签名，5 分钟过期，不进日志）
        file_token = request.query_params.get("file_token") or ""
        token_user_id = verify_file_token(file_token, file_id) if file_token else None
        if token_user_id is not None and _middleware._user_is_active(token_user_id):
            actor = {"userId": token_user_id, "userNo": "", "roles": ["user"]}
        elif getattr(settings, "ALLOW_LEGACY_QUERY_ACCESS_TOKEN", True):
            # 向后兼容：旧版 access_token query（逐步废弃；不记录 token 值）
            raw_query_tok = request.query_params.get("access_token") or ""
            if raw_query_tok:
                import logging

                metrics.record_legacy_query_access_token()
                logging.getLogger("nanshan.deprecation").warning(
                    "legacy query access_token used on path=%s", request.url.path
                )
            queried = identity_from_access_token(raw_query_tok)
            if queried:
                actor = queried
                used_legacy_query_token = True
    actor_id = actor.get("userId")
    can_review_import_media = _can_review_import_media(actor_id)
    path, mime, name = get_uploaded_file(
        file_id,
        actor["userId"],
        can_review_import_media=can_review_import_media,
    )
    if variant:
        if variant not in ("thumbnail", "card-preview"):
            from core.errors import bad_request

            raise bad_request("不支持的文件变体")
        if variant == "card-preview":
            path, mime = get_uploaded_thumbnail(path, mime, file_id, card_preview=True)
        else:
            path, mime = get_uploaded_thumbnail(path, mime, file_id)
    response = FileResponse(
        path,
        media_type=mime,
        filename=_sanitize_download_filename(name),
        content_disposition_type="inline",
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if used_legacy_query_token:
        response.headers["Deprecation"] = "true"
    return response


@router.delete("/api/tech-transfer/v1/files/{file_id}", summary="删除未被引用的上传文件")
def delete_uploaded(file_id: int, user: dict = Depends(identity)):
    delete_uploaded_file(file_id, user["userId"])
    return success(None, "已删除")


@router.post("/api/tech-transfer/v1/files/{file_id}/token", summary="生成短时效文件访问 token（L3）")
def create_file_token(file_id: int, purpose: str = "download", user: dict = Depends(identity)):
    """生成 5 分钟有效的 HMAC 签名 token，用于 <image> 等无法设置请求头的场景。
    签发前必须验证当前用户对该文件的读取权限，避免为未授权文件签发凭据。"""
    can_review = _can_review_import_media(user["userId"])
    get_uploaded_file(file_id, user["userId"], can_review_import_media=can_review)
    token = generate_file_token(user["userId"], file_id, ttl_seconds=300, purpose=purpose)
    return success({"fileToken": token, "expiresIn": 300}, "ok")
