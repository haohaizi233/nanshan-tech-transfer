"""
FastAPI 依赖：认证（identity）与请求体解析（json_body）

- identity 等价于 Flask 版 auth_required 装饰器
- json_body 等价于 request.get_json(silent=True) or {}

鉴权查询走 core.auth_cache 的 30s 短 TTL 缓存（M8），把每请求 2-3 次
DB 往返降为偶发一次；角色/状态写路径通过 auth_cache.invalidate_user() 即时失效。
会话状态（app_user.status / deleted_at / session_version / auth_session.sid）统一经由
modules.security.session_guard 执行 Fail-Closed 校验，确保跨 Worker 即时失效。
"""

from typing import Any

import jwt
from fastapi import Request

from core import auth_cache
from core.errors import TT_COMMON_40101, TT_COMMON_40102, BizError
from core.jwt_utils import decode_token
from modules.security.session_guard import (
    SessionValidationState,
    parse_strict_sid,
    raise_for_session_state,
    validate_session_state,
)


def _payload_to_actor(payload: dict[str, Any]) -> dict[str, Any]:
    """Build the actor dict from a decoded JWT payload.

    Centralizes the mapping so identity() and identity_from_access_token()
    stay consistent. Caller must guarantee payload is a dict.
    """
    return {
        "userId": int(payload["sub"]),
        "userNo": payload.get("userNo", ""),
        "roles": payload.get("roles", ["user"]),
    }


def _user_is_active(user_id: int) -> bool:
    """Lightweight DB check: app_user.status must be 'active' and not soft-deleted.

    M8: 结果进 core.auth_cache 的 30s 短 TTL 缓存，重复请求不再每请求查库；
    数据库异常绝不降级放行，直接抛出 503（且不进缓存）。
    """
    from db import get_cursor

    def _query() -> bool:
        try:
            with get_cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM app_user WHERE id = %s AND status = 'active' AND deleted_at IS NULL",
                    (user_id,),
                )
                return cur.fetchone() is not None
        except BizError:
            raise
        except Exception:
            raise BizError("TT_COMMON_50301", "认证服务暂时不可用", 503) from None

    return bool(auth_cache.cached(("user_active", user_id), _query))


def _user_session_version(user_id: int) -> int:
    """Check app_user.session_version for instant JWT access token revocation.

    Read the database on every request so revocation crosses workers immediately.
    Missing user returns 401; missing schema/DB failure fails closed with 503.
    """
    from db import get_cursor

    try:
        with get_cursor() as cur:
            cur.execute(
                "SELECT status, deleted_at, session_version FROM app_user WHERE id = %s",
                (user_id,),
            )
            row = cur.fetchone()
    except Exception:
        raise BizError("TT_COMMON_50301", "认证服务暂时不可用", 503) from None

    if not row:
        raise BizError(*TT_COMMON_40102)
    if not isinstance(row, dict) or row.get("session_version") is None:
        raise BizError("TT_COMMON_50301", "认证服务暂时不可用", 503)
    if row.get("deleted_at") is not None or row.get("status") != "active":
        raise BizError(*TT_COMMON_40102)
    return int(row["session_version"])


def _session_is_active(user_id: int, sid: str) -> bool:
    """Check server-side auth_session status for logical session `sid` (strictly Fail-Closed)."""
    result = validate_session_state(user_id, sid, None)
    if result.state == SessionValidationState.UNAVAILABLE:
        raise BizError("TT_COMMON_50301", "认证服务暂时不可用", 503)
    return result.state == SessionValidationState.ACTIVE


_ORIG_USER_IS_ACTIVE = _user_is_active
_ORIG_USER_SESSION_VERSION = _user_session_version
_ORIG_SESSION_IS_ACTIVE = _session_is_active


def _is_admin_role(user_id: int) -> bool:
    """实时授权判定（优先 admin_user_role，仅无新授权记录时兼容旧 user_role='admin'）。"""
    from core.rbac_enforcer import resolve_authorization_context

    return resolve_authorization_context(user_id) is not None


def _org_admin_info(user_id: int) -> tuple[list[int], bool]:
    """(机构管理员 org_id 列表, 是否系统 admin)。M8: 30s TTL 缓存。"""
    from db import get_cursor

    def _query() -> tuple[list[int], bool]:
        with get_cursor() as cur:
            cur.execute(
                """
                SELECT m.org_id
                FROM organization_membership m
                JOIN institution i ON i.id = m.org_id AND i.status = 'active'
                WHERE m.user_id = %s AND m.role = 'admin' AND m.status = 'active'
                ORDER BY m.org_id
                """,
                (user_id,),
            )
            org_ids = [int(row["org_id"]) for row in (cur.fetchall() or [])]
            cur.execute(
                "SELECT 1 FROM user_role WHERE user_id = %s AND role_code = 'admin'",
                (user_id,),
            )
            is_system_admin = bool(cur.fetchone())
        return org_ids, is_system_admin

    org_ids, is_system_admin = auth_cache.cached(("org_admin", user_id), _query)
    return list(org_ids), bool(is_system_admin)


def _hooks_patched() -> bool:
    return (
        _user_is_active is not _ORIG_USER_IS_ACTIVE
        or _user_session_version is not _ORIG_USER_SESSION_VERSION
        or _session_is_active is not _ORIG_SESSION_IS_ACTIVE
    )


def identity(request: Request) -> dict[str, Any]:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        code, message, status = TT_COMMON_40101
        raise BizError(code, message, status)
    token = auth_header[7:]
    try:
        payload = decode_token(token)
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError):
        code, message, status = TT_COMMON_40102
        raise BizError(code, message, status)
    # Reject refresh tokens used as access tokens: a stolen 14-day refresh
    # token must not grant API access as a Bearer credential.
    if payload.get("type") != "access":
        code, message, status = TT_COMMON_40102
        raise BizError(code, message, status)
    try:
        actor = _payload_to_actor(payload)
    except (KeyError, TypeError, ValueError):
        code, message, status = TT_COMMON_40102
        raise BizError(code, message, status)

    valid_sid_fmt, parsed_sid = parse_strict_sid(payload.get("sid"))
    if not valid_sid_fmt:
        code, message, status = TT_COMMON_40102
        raise BizError(code, message, status)

    if _hooks_patched():
        if not _user_is_active(actor["userId"]):
            code, message, status = TT_COMMON_40102
            raise BizError(code, message, status)
        token_ver = payload.get("ver")
        current_ver = _user_session_version(actor["userId"])
        if token_ver is not None:
            if int(token_ver) != current_ver:
                code, message, status = TT_COMMON_40102
                raise BizError(code, "登录已失效，请重新登录", status)
        else:
            # 兼容过渡期：无 ver 的存量 Token 仅在 session_version == 1 时放行
            if current_ver > 1:
                code, message, status = TT_COMMON_40102
                raise BizError(code, "登录已失效，请重新登录", status)

        if parsed_sid is not None and not _session_is_active(actor["userId"], parsed_sid):
            code, message, status = TT_COMMON_40102
            raise BizError(code, "登录已失效，请重新登录", status)
        return actor

    result = validate_session_state(actor["userId"], parsed_sid, payload.get("ver"))
    raise_for_session_state(result)
    return actor


def identity_from_access_token(token: str) -> dict[str, Any] | None:
    """Decode a bearer token without requiring the Authorization header.

    WeChat <image> cannot send headers; GET /files/:id therefore accepts
    access_token as a query parameter for the owner of unpublished media.
    Invalid tokens return None so published files still remain publicly readable;
    database unavailability fails closed with 503.
    """
    value = (token or "").strip()
    if not value:
        return None
    try:
        payload = decode_token(value)
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        return None
    if payload.get("type") != "access":
        return None
    try:
        actor = _payload_to_actor(payload)
    except (KeyError, TypeError, ValueError):
        return None

    valid_sid_fmt, parsed_sid = parse_strict_sid(payload.get("sid"))
    if not valid_sid_fmt:
        return None

    if _hooks_patched():
        try:
            if not _user_is_active(actor["userId"]):
                return None
            token_ver = payload.get("ver")
            current_ver = _user_session_version(actor["userId"])
        except BizError as exc:
            if exc.http_status >= 500:
                raise
            return None
        if token_ver is not None:
            if int(token_ver) != current_ver:
                return None
        else:
            if current_ver > 1:
                return None

        if parsed_sid is not None and not _session_is_active(actor["userId"], parsed_sid):
            return None
        return actor

    result = validate_session_state(actor["userId"], parsed_sid, payload.get("ver"))
    if result.state == SessionValidationState.UNAVAILABLE:
        raise BizError("TT_COMMON_50301", "认证服务暂时不可用", 503)
    if not result.is_usable_normal:
        return None
    return actor


def optional_identity(request: Request) -> dict[str, Any]:
    """公开详情的可选身份：无 token 是游客；有 token 仍严格校验。"""
    if not request.headers.get("Authorization", ""):
        return {"userId": None, "userNo": "", "roles": []}
    return identity(request)


async def json_body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception:
        return {}
    return body if isinstance(body, dict) else {}


def admin_identity(request: Request) -> dict[str, Any]:
    """管理端依赖：登录 + 统一 RBAC 授权上下文 + 全量路由权限门禁。"""
    from core.errors import TT_ADMIN_40301
    from core.rbac_enforcer import enforce_route_permission, resolve_authorization_context

    user = identity(request)
    ctx = resolve_authorization_context(user["userId"])
    if ctx is None:
        code, message, status = TT_ADMIN_40301
        raise BizError(code, message, status)

    route = request.scope.get("route")
    path_template = getattr(route, "path", None)
    if (path_template or request.url.path).startswith("/api/tech-transfer/v1/admin/"):
        enforce_route_permission(ctx, request.method, path_template or "")

    return {
        **user,
        "roleCode": ctx.role_code,
        "permissions": sorted(ctx.permissions),
        "dataScope": ctx.data_scope,
        "isSuperAdmin": ctx.is_super_admin,
        "authorizationVersion": ctx.authorization_version,
        "organizationIds": list(ctx.organization_ids),
    }


def org_admin_identity(request: Request) -> dict[str, Any]:
    """Authenticate using current organization-admin rows, never JWT role snapshots.

    System Admins may enter organization-admin flows, but every resource operation
    must still call ``assert_org_admin_for`` with the resource's canonical org id.
    """
    user = identity(request)
    from core.errors import TT_ADMIN_40301

    org_ids, is_system_admin = _org_admin_info(user["userId"])
    if not org_ids and not is_system_admin:
        code, _message, status = TT_ADMIN_40301
        raise BizError(code, "非机构管理员", status)

    return {
        **user,
        "organizationAdminOrgIds": org_ids,
        "isSystemAdmin": is_system_admin,
    }


def backend_identity(request: Request) -> dict[str, Any]:
    """后台内容管理访问身份（admin 路由 scope 契约 + RBAC 权限门禁）。"""
    from core.errors import TT_ADMIN_40301
    from core.rbac_enforcer import AuthorizationContext, enforce_route_permission, resolve_authorization_context

    user = identity(request)
    ctx = resolve_authorization_context(user["userId"])
    route = request.scope.get("route")
    path_template = getattr(route, "path", None)
    is_admin_route = (path_template or request.url.path).startswith("/api/tech-transfer/v1/admin/")
    if ctx is not None:
        if is_admin_route:
            enforce_route_permission(ctx, request.method, path_template or "")
        if ctx.data_scope == "all":
            return {
                **user,
                "isPlatformAdmin": True,
                "orgId": None,
                "roleCode": ctx.role_code,
                "permissions": sorted(ctx.permissions),
                "dataScope": ctx.data_scope,
                "isSuperAdmin": ctx.is_super_admin,
            }
        if ctx.data_scope == "org":
            if not ctx.organization_ids:
                code, _msg, status = TT_ADMIN_40301
                raise BizError(code, "当前机构范围授权无效：未绑定活跃机构", status)
            return {
                **user,
                "isPlatformAdmin": False,
                "orgId": ctx.organization_ids[0],
                "orgIds": list(ctx.organization_ids),
                "roleCode": ctx.role_code,
                "permissions": sorted(ctx.permissions),
                "dataScope": ctx.data_scope,
                "isSuperAdmin": False,
            }
        code, _msg, status = TT_ADMIN_40301
        raise BizError(code, "仅个人范围授权禁止访问机构/平台内容管理", status)

    org_ids, _is_system_admin = _org_admin_info(user["userId"])
    if org_ids:
        if is_admin_route:
            legacy_org_context = AuthorizationContext(
                user_id=user["userId"],
                role_code="org_admin",
                permissions=frozenset({"business.read", "business.write"}),
                data_scope="org",
                organization_ids=tuple(org_ids),
                is_super_admin=False,
            )
            enforce_route_permission(legacy_org_context, request.method, path_template or "")
        return {
            **user,
            "isPlatformAdmin": False,
            "orgId": org_ids[0],
            "orgIds": org_ids,
            "dataScope": "org",
        }

    code, message, status = TT_ADMIN_40301
    raise BizError(code, message, status)


def transfer_ops_identity(request: Request) -> dict[str, Any]:
    """转化工作台访问身份：支持平台(all)、机构(org)与技术经理人(self)三类数据范围。"""
    from core.rbac_enforcer import enforce_route_permission, resolve_authorization_context

    user = identity(request)
    ctx = resolve_authorization_context(user["userId"])
    route = request.scope.get("route")
    path_template = getattr(route, "path", None)
    if ctx is not None:
        enforce_route_permission(ctx, request.method, path_template or "")
        if ctx.data_scope == "self":
            return {
                **user,
                "isPlatformAdmin": False,
                "orgId": None,
                "orgIds": [],
                "roleCode": ctx.role_code,
                "permissions": sorted(ctx.permissions),
                "dataScope": "self",
                "isSuperAdmin": False,
            }
    return backend_identity(request)
