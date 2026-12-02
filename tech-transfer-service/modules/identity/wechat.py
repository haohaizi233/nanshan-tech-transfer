import contextlib
import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from threading import Event, Lock
from typing import Any

from psycopg2 import IntegrityError
from pydantic import BaseModel

from config import settings
from core.contact_validation import validate_phone
from core.errors import (
    TT_AUTH_40106,
    TT_AUTH_40902,
    TT_AUTH_40903,
    TT_AUTH_40904,
    BizError,
    bad_request,
    forbidden,
)
from db import get_cursor
from modules.audit.service import record as audit_record
from modules.identity.service import (
    _get_roles,
    _issue_session,
    build_user_response,
)

_token_lock = Lock()
_token_cache = {}

_HEALTH_COOLDOWN_SECONDS = 30.0
_HEALTH_CACHE_TTL_SECONDS = 120.0
_health_lock = Lock()
_health_inflight_event: Event | None = None
_last_health_snapshot: dict[str, Any] | None = None
_last_health_key: tuple[bool, str, str] | None = None
_last_health_at: float = 0.0


class WeChatMiniAppConfigStatus(BaseModel):
    """微信小程序服务端统一配置状态（绝不暴露 AppSecret）。"""

    configured: bool
    enabled: bool
    appid_configured: bool
    secret_configured: bool
    appid_masked: str | None = None


def _mask_appid(appid: str) -> str | None:
    raw = (appid or "").strip()
    if not raw:
        return None
    if len(raw) <= 8:
        return raw[:2] + "*" * max(2, len(raw) - 4) + raw[-2:]
    return raw[:4] + "*" * (len(raw) - 8) + raw[-4:]


def get_wechat_miniapp_config_status() -> WeChatMiniAppConfigStatus:
    appid = str(getattr(settings, "WECHAT_APPID", "") or "").strip()
    secret = str(getattr(settings, "WECHAT_APP_SECRET", "") or "").strip()
    configured = bool(appid and secret)
    enabled = bool(getattr(settings, "WECHAT_LOGIN_ENABLED", False) and configured)
    return WeChatMiniAppConfigStatus(
        configured=configured,
        enabled=enabled,
        appid_configured=bool(appid),
        secret_configured=bool(secret),
        appid_masked=_mask_appid(appid),
    )


def get_wechat_web_config_status() -> dict[str, bool]:
    open_appid = str(getattr(settings, "WECHAT_OPEN_APPID", "") or "").strip()
    open_secret = str(getattr(settings, "WECHAT_OPEN_APP_SECRET", "") or "").strip()
    configured = bool(open_appid and open_secret)
    enabled = bool(getattr(settings, "WECHAT_OPEN_ENABLED", False) and configured)
    return {"configured": configured, "enabled": enabled}


def wechat_login_enabled() -> bool:
    return get_wechat_miniapp_config_status().enabled


_WECHAT_ERROR_META: dict[str, tuple[str, str, str]] = {
    "NOT_CONFIGURED": (
        "not_configured",
        "微信小程序凭证未配置",
        "请在服务端环境变量中配置 WECHAT_APPID 与 WECHAT_APP_SECRET",
    ),
    "DISABLED": ("disabled", "微信小程序登录未启用", "凭证已就绪，如需开启请在服务端设置 WECHAT_LOGIN_ENABLED=true"),
    "INVALID_APPID": ("unavailable", "小程序 AppID 无效", "请核对服务端 WECHAT_APPID 是否与微信公众平台一致"),
    "INVALID_SECRET": (
        "unavailable",
        "小程序 AppSecret 无效或已重置",
        "请在微信公众平台核对 AppSecret 并更新服务端配置",
    ),
    "IP_NOT_ALLOWED": (
        "unavailable",
        "服务端出口 IP 未获授权",
        "请将当前服务器公网出口 IP 加入微信公众平台开发设置 IP 白名单",
    ),
    "RATE_LIMITED": ("degraded", "微信接口调用频率受限", "请稍后再试，避免高频重复触发凭证检测"),
    "NETWORK_ERROR": ("unavailable", "无法连接微信服务器", "请检查服务器出网连通性与 DNS 解析是否正常"),
    "TIMEOUT": ("unavailable", "微信接口请求超时", "请检查服务器至 api.weixin.qq.com 的网络延迟"),
    "UPSTREAM_ERROR": ("unavailable", "微信服务响应异常", "微信官方接口返回异常响应，请稍后重试"),
    "UNKNOWN_ERROR": ("unavailable", "未知认证服务异常", "请结合 Request ID 查看脱敏后端日志进一步排查"),
}

_WECHAT_ERRCODE_MAP: dict[int, str] = {
    40013: "INVALID_APPID",
    40125: "INVALID_SECRET",
    40001: "INVALID_SECRET",
    40164: "IP_NOT_ALLOWED",
    45009: "RATE_LIMITED",
    45011: "RATE_LIMITED",
    -1: "UPSTREAM_ERROR",
}


def get_last_wechat_health_snapshot() -> dict[str, Any]:
    """只读最近一次微信凭证检测快照，绝不触发外部网络请求。"""
    cfg = get_wechat_miniapp_config_status()
    if not cfg.configured:
        return {
            "status": "not_configured",
            "lastCheckedAt": None,
            "latencyMs": None,
            "errorCode": "NOT_CONFIGURED",
            "upstreamErrCode": None,
            "message": _WECHAT_ERROR_META["NOT_CONFIGURED"][1],
            "suggestion": _WECHAT_ERROR_META["NOT_CONFIGURED"][2],
        }
    if not cfg.enabled:
        return {
            "status": "disabled",
            "lastCheckedAt": None,
            "latencyMs": None,
            "errorCode": "DISABLED",
            "upstreamErrCode": None,
            "message": _WECHAT_ERROR_META["DISABLED"][1],
            "suggestion": _WECHAT_ERROR_META["DISABLED"][2],
        }

    key = (
        cfg.enabled,
        str(getattr(settings, "WECHAT_APPID", "") or ""),
        str(getattr(settings, "WECHAT_APP_SECRET", "") or ""),
    )
    with _health_lock:
        if (
            _last_health_snapshot is not None
            and _last_health_key == key
            and (time.monotonic() - _last_health_at) <= _HEALTH_CACHE_TTL_SECONDS
        ):
            return dict(_last_health_snapshot)

    return {
        "status": "unverified",
        "lastCheckedAt": None,
        "latencyMs": None,
        "errorCode": None,
        "upstreamErrCode": None,
        "message": "凭证已配置且已启用，尚未执行连接检测",
        "suggestion": "点击「连接检测」验证服务端凭证与微信官方接口连通性",
    }


def _build_health_result(
    error_code: str | None,
    *,
    success: bool,
    latency_ms: int | None,
    checked_at: str,
    request_id: str | None = None,
    upstream_errcode: int | None = None,
    cached: bool = False,
    custom_message: str | None = None,
) -> dict[str, Any]:
    if success:
        return {
            "status": "healthy",
            "success": True,
            "message": custom_message or "微信小程序服务端凭证验证通过",
            "errorCode": None,
            "upstreamErrCode": 0,
            "suggestion": None,
            "latencyMs": latency_ms,
            "checkedAt": checked_at,
            "lastCheckedAt": checked_at,
            "cached": cached,
            "requestId": request_id,
        }
    code = error_code or "UNKNOWN_ERROR"
    status_val, default_msg, suggestion = _WECHAT_ERROR_META.get(code, _WECHAT_ERROR_META["UNKNOWN_ERROR"])
    return {
        "status": status_val,
        "success": False,
        "message": custom_message or default_msg,
        "errorCode": code,
        "upstreamErrCode": upstream_errcode,
        "suggestion": suggestion,
        "latencyMs": latency_ms,
        "checkedAt": checked_at,
        "lastCheckedAt": checked_at,
        "cached": cached,
        "requestId": request_id,
    }


def _probe_wechat_stable_token(appid: str, secret: str) -> tuple[bool, str | None, int | None, int]:
    """调用微信 stable_token 接口校验 AppID/AppSecret，仅返回脱敏结果，绝不返回 token。"""
    t0 = time.monotonic()
    body_bytes = json.dumps(
        {
            "grant_type": "client_credential",
            "appid": appid,
            "secret": secret,
            "force_refresh": False,
        }
    ).encode("utf-8")

    last_err: tuple[str, int | None] = ("UNKNOWN_ERROR", None)
    for attempt in range(2):
        if time.monotonic() - t0 >= 9.0:
            break
        req = urllib.request.Request(
            "https://api.weixin.qq.com/cgi-bin/stable_token",
            data=body_bytes,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=4.0) as resp:
                http_status = getattr(resp, "status", 200) or 200
                raw = resp.read(65537)
            latency_ms = max(1, round((time.monotonic() - t0) * 1000))
            if http_status >= 500:
                last_err = ("UPSTREAM_ERROR", None)
                continue
            try:
                data = json.loads(raw)
            except (ValueError, UnicodeDecodeError):
                return False, "UPSTREAM_ERROR", None, latency_ms
            if not isinstance(data, dict):
                return False, "UPSTREAM_ERROR", None, latency_ms

            errcode = data.get("errcode", 0)
            if errcode not in (0, None):
                try:
                    code_int = int(errcode)
                except (TypeError, ValueError):
                    code_int = None
                mapped = (
                    _WECHAT_ERRCODE_MAP.get(code_int, "UPSTREAM_ERROR") if code_int is not None else "UPSTREAM_ERROR"
                )
                return False, mapped, code_int, latency_ms

            token = data.get("access_token")
            expires = data.get("expires_in")
            if not isinstance(token, str) or not token or type(expires) is not int or expires <= 0:
                return False, "UPSTREAM_ERROR", None, latency_ms

            # 复用项目现有 _token_cache，避免业务侧重复请求
            with _token_lock:
                _token_cache.clear()
                _token_cache[(appid, secret)] = (token, time.monotonic() + max(0, expires - 120))
            return True, None, 0, latency_ms
        except urllib.error.HTTPError as exc:
            latency_ms = max(1, round((time.monotonic() - t0) * 1000))
            if exc.code >= 500 and attempt == 0:
                last_err = ("UPSTREAM_ERROR", None)
                continue
            return False, "UPSTREAM_ERROR", None, latency_ms
        except TimeoutError:
            last_err = ("TIMEOUT", None)
            if attempt == 0 and (time.monotonic() - t0) < 4.5:
                continue
            break
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", None)
            if isinstance(reason, TimeoutError | socket.timeout):
                last_err = ("TIMEOUT", None)
            else:
                last_err = ("NETWORK_ERROR", None)
            if attempt == 0 and (time.monotonic() - t0) < 4.5:
                continue
            break
        except OSError:
            last_err = ("NETWORK_ERROR", None)
            if attempt == 0 and (time.monotonic() - t0) < 4.5:
                continue
            break

    latency_ms = max(1, round((time.monotonic() - t0) * 1000))
    return False, last_err[0], last_err[1], latency_ms


def check_wechat_miniapp_health(request_id: str | None = None, *, force: bool = False) -> dict[str, Any]:
    """主动检测微信小程序服务端凭证与官方 API 连通性（带 30s 冷却与 single-flight 防并发）。"""
    global _health_inflight_event, _last_health_snapshot, _last_health_key, _last_health_at

    cfg = get_wechat_miniapp_config_status()
    now_iso = datetime.now(UTC).isoformat()
    if not cfg.configured:
        return _build_health_result(
            "NOT_CONFIGURED", success=False, latency_ms=None, checked_at=now_iso, request_id=request_id
        )
    if not cfg.enabled:
        return _build_health_result(
            "DISABLED", success=False, latency_ms=None, checked_at=now_iso, request_id=request_id
        )

    appid = str(getattr(settings, "WECHAT_APPID", "") or "").strip()
    secret = str(getattr(settings, "WECHAT_APP_SECRET", "") or "").strip()
    key = (cfg.enabled, appid, secret)

    wait_event: Event | None = None
    is_leader = False
    with _health_lock:
        if (
            not force
            and _last_health_snapshot is not None
            and _last_health_key == key
            and (time.monotonic() - _last_health_at) < _HEALTH_COOLDOWN_SECONDS
        ):
            cached_res = dict(_last_health_snapshot)
            cached_res["cached"] = True
            cached_res["requestId"] = request_id
            return cached_res
        if _health_inflight_event is not None:
            wait_event = _health_inflight_event
        else:
            _health_inflight_event = Event()
            is_leader = True

    if not is_leader and wait_event is not None:
        wait_event.wait(timeout=10.5)
        with _health_lock:
            if _last_health_snapshot is not None and _last_health_key == key:
                shared_res = dict(_last_health_snapshot)
                shared_res["cached"] = True
                shared_res["requestId"] = request_id
                return shared_res
        return _build_health_result(
            "TIMEOUT", success=False, latency_ms=None, checked_at=now_iso, request_id=request_id
        )

    try:
        ok, err_code, upstream_code, latency_ms = _probe_wechat_stable_token(appid, secret)
        checked_at = datetime.now(UTC).isoformat()
        res = _build_health_result(
            err_code,
            success=ok,
            latency_ms=latency_ms,
            checked_at=checked_at,
            request_id=request_id,
            upstream_errcode=upstream_code,
            cached=False,
        )
        with _health_lock:
            _last_health_snapshot = dict(res)
            _last_health_key = key
            _last_health_at = time.monotonic()
        return res
    finally:
        with _health_lock:
            if _health_inflight_event is not None:
                _health_inflight_event.set()
                _health_inflight_event = None


def _require_enabled():
    if not wechat_login_enabled():
        raise BizError("TT_COMMON_50301", "微信登录暂未配置，请使用手机号密码登录", 503)


def _wechat_json(path: str, *, query=None, body=None) -> dict:
    url = "https://api.weixin.qq.com/" + path
    if query:
        url += "?" + urllib.parse.urlencode(query)
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            data = json.loads(response.read(65537))
    except (urllib.error.URLError, OSError, ValueError):
        raise BizError("TT_COMMON_50301", "微信服务暂不可用，请稍后重试", 503) from None
    if not isinstance(data, dict) or data.get("errcode", 0) != 0:
        raise BizError("TT_AUTH_40103", "微信授权无效或已过期，请重新授权", 401)
    return data


def exchange_login_code(code: str) -> str:
    data = _wechat_json(
        "sns/jscode2session",
        query={
            "appid": settings.WECHAT_APPID,
            "secret": settings.WECHAT_APP_SECRET,
            "js_code": code,
            "grant_type": "authorization_code",
        },
    )
    openid = data.get("openid")
    if not isinstance(openid, str) or not openid or len(openid) > 128:
        raise BizError("TT_AUTH_40103", "微信身份校验失败，请重试", 401)
    return openid


def _access_token() -> str:
    key = (settings.WECHAT_APPID, settings.WECHAT_APP_SECRET)
    with _token_lock:
        cached = _token_cache.get(key)
        if cached and cached[1] > time.monotonic():
            return cached[0]
        data = _wechat_json(
            "cgi-bin/stable_token",
            body={
                "grant_type": "client_credential",
                "appid": key[0],
                "secret": key[1],
            },
        )
        token = data.get("access_token")
        expires = data.get("expires_in")
        if not isinstance(token, str) or not token or type(expires) is not int or expires <= 0:
            raise BizError("TT_COMMON_50301", "微信服务凭证暂不可用", 503)
        _token_cache.clear()
        _token_cache[key] = (token, time.monotonic() + max(0, expires - 120))
        return token


def exchange_phone_code(code: str, openid: str) -> str:
    data = _wechat_json(
        "wxa/business/getuserphonenumber",
        query={"access_token": _access_token()},
        body={"code": code, "openid": openid},
    )
    info = data.get("phone_info")
    if not isinstance(info, dict) or not isinstance(info.get("watermark"), dict):
        raise bad_request("微信手机号校验失败，请重新授权")
    if info["watermark"].get("appid") != settings.WECHAT_APPID or str(info.get("countryCode")) != "86":
        raise bad_request("请授权当前小程序可用的中国大陆手机号")
    return validate_phone(info.get("purePhoneNumber"), required=True)


def _check_account(account):
    if account.get("user_status") != "active" or account.get("cred_status") != "active":
        raise BizError(*TT_AUTH_40106)


def _record_wechat_login_event(action: str, *, user_id: int | None = None, details: dict | None = None) -> None:
    """最佳努力记录脱敏后的微信小程序登录事件，绝不阻断主登录流程。"""
    with contextlib.suppress(Exception):
        audit_record(
            action,
            "app_user" if user_id is not None else "wechat_auth",
            resource_id=user_id,
            actor_user_id=user_id,
            details=details,
        )


def wechat_login_session(login_code: str, phone_code: str | None = None, *, bind_user_id: int | None = None) -> dict:
    _require_enabled()
    try:
        openid = exchange_login_code(login_code)
        phone = exchange_phone_code(phone_code, openid) if phone_code else None
        if bind_user_id is not None and not phone:
            raise bad_request("绑定微信需要授权核验手机号")
        with get_cursor(commit=True) as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("wechat:" + settings.WECHAT_APPID,))
            cursor.execute(
                "SELECT ei.user_id, ei.unlinked_at, au.status AS user_status, uc.status AS cred_status, uc.phone "
                "FROM external_identity ei JOIN app_user au ON au.id=ei.user_id "
                "LEFT JOIN user_credential uc ON uc.user_id=ei.user_id "
                "WHERE ei.issuer='wechat-mini' AND ei.tenant_id=%s AND ei.external_subject=%s "
                "AND au.deleted_at IS NULL",
                (settings.WECHAT_APPID, openid),
            )
            linked = cursor.fetchone()
            if linked:
                _check_account(linked)
                if linked.get("unlinked_at") is not None:
                    raise forbidden("微信绑定已失效，请联系管理员")
                user_id = linked["user_id"]
                if bind_user_id is not None and bind_user_id != user_id:
                    raise forbidden("该微信已绑定其他账号，不能合并")
                if phone and phone != linked.get("phone"):
                    raise forbidden("授权手机号与账号绑定手机号不一致")
            else:
                if not phone:
                    raise BizError(*TT_AUTH_40902)
                cursor.execute(
                    "SELECT uc.user_id, uc.phone, uc.status AS cred_status, au.status AS user_status "
                    "FROM user_credential uc JOIN app_user au ON au.id=uc.user_id "
                    "WHERE uc.phone=%s OR (uc.phone IS NULL AND uc.username=%s)",
                    (phone, phone),
                )
                account = cursor.fetchone()
                if account:
                    _check_account(account)
                    if bind_user_id is None:
                        raise BizError(*TT_AUTH_40903)
                    if bind_user_id != account["user_id"]:
                        raise forbidden("只能绑定当前账号的登录手机号")
                    user_id = account["user_id"]
                    if not account.get("phone"):
                        cursor.execute("UPDATE user_credential SET phone=%s WHERE user_id=%s", (phone, user_id))
                else:
                    if bind_user_id is not None:
                        raise forbidden("授权手机号与当前账号登录手机号不一致")
                    raise BizError(*TT_AUTH_40904)
                cursor.execute(
                    "INSERT INTO external_identity (user_id, issuer, tenant_id, external_subject) "
                    "VALUES (%s, 'wechat-mini', %s, %s)",
                    (user_id, settings.WECHAT_APPID, openid),
                )
                if phone:
                    cursor.execute(
                        """
                        INSERT INTO account_contact (user_id, contact_type, normalized_value, verified_at, status, verification_method)
                        VALUES (%s, 'phone', %s, NOW(), 'active', 'wechat')
                        ON CONFLICT DO NOTHING
                        """,
                        (user_id, phone),
                    )
                audit_record("user.bind_wechat", "app_user", resource_id=user_id, actor_user_id=user_id, cur=cursor)
            cursor.execute("SELECT id FROM app_user WHERE id=%s FOR UPDATE", (user_id,))
            result = _issue_session(cursor, user_id, _get_roles(cursor, user_id))
            result["user"] = build_user_response(cursor, user_id)
            result["isNewUser"] = False
        _record_wechat_login_event(
            "auth.wechat_mini.login_success", user_id=user_id, details={"bindMode": bind_user_id is not None}
        )
        return result
    except BizError as exc:
        _record_wechat_login_event("auth.wechat_mini.login_failed", details={"errorCode": exc.code})
        raise
    except IntegrityError:
        _record_wechat_login_event("auth.wechat_mini.login_failed", details={"errorCode": "TT_COMMON_40903"})
        raise BizError("TT_COMMON_40903", "账号或微信已绑定，请重新登录后重试", 409) from None
