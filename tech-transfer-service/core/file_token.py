"""
L3: 文件访问短时效一次性 token（HMAC-SHA256 签名）

替代 access_token 走 URL query 的问题（token 进 Caddy/uvicorn 日志、浏览器历史、Referer）。

协议：
- POST /files/:id/token → 返回 {fileToken, expiresIn}（需要 Bearer 认证）
- GET /files/:id?file_token=<token> → 校验 HMAC 签名 + 过期时间 + file_id 匹配

token 格式：<user_id>:<file_id>:<expires_ts>:<hmac_hex>
HMAC 密钥复用 JWT_SECRET（同源信任，无需额外配置）。
"""

import hashlib
import hmac
import re
import time

from config import settings

_VALID_PURPOSE_RE = re.compile(r"^[a-zA-Z0-9_-]{1,32}$")


def _normalize_purpose(purpose: str | None) -> str:
    cleaned = str(purpose or "download").strip()
    if not _VALID_PURPOSE_RE.match(cleaned):
        return "download"
    return cleaned


def generate_file_token(
    user_id: int,
    file_id: int,
    ttl_seconds: int = 300,
    *,
    purpose: str = "download",
) -> str:
    """生成短时效、绑定 file_id 与 purpose 的文件访问 token（上限 900 秒，默认 300 秒）。"""
    ttl = max(0, min(int(ttl_seconds), 900))
    expires = int(time.time()) + ttl
    norm_purpose = _normalize_purpose(purpose)
    payload = f"v2:{user_id}:{file_id}:{norm_purpose}:{expires}"
    sig = hmac.new(
        settings.JWT_SECRET.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{payload}:{sig}"


def verify_file_token(
    token: str,
    file_id: int,
    *,
    expected_purpose: str | None = None,
) -> int | None:
    """校验文件 token，返回 user_id 或 None（无效/过期/file_id或purpose不匹配）。"""
    if not token or not token.strip():
        return None
    parts = token.strip().split(":")
    if len(parts) == 6 and parts[0] == "v2":
        _, user_id_str, file_id_str, token_purpose, expires_str, sig = parts
        if expected_purpose is not None and token_purpose != expected_purpose:
            return None
        try:
            user_id = int(user_id_str)
            token_file_id = int(file_id_str)
            expires = int(expires_str)
        except (ValueError, TypeError):
            return None
        if time.time() > expires or token_file_id != file_id:
            return None
        payload = f"v2:{user_id}:{file_id}:{token_purpose}:{expires}"
    elif len(parts) == 4:
        if expected_purpose is not None and expected_purpose != "download":
            return None
        user_id_str, file_id_str, expires_str, sig = parts
        try:
            user_id = int(user_id_str)
            token_file_id = int(file_id_str)
            expires = int(expires_str)
        except (ValueError, TypeError):
            return None
        if time.time() > expires or token_file_id != file_id:
            return None
        payload = f"{user_id}:{file_id}:{expires}"
    else:
        return None

    expected = hmac.new(
        settings.JWT_SECRET.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    return user_id
