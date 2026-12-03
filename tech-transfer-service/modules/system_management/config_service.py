"""平台业务配置、第三方服务检测与系统维护公告服务（Phase P4 Batch D）。

安全边界：
- 仅允许白名单内的业务配置项（基础信息、业务规则、非安全类功能开关）。
- 绝对禁止覆盖 JWT/HMAC/Session Guard/Redis 风控等安全门禁，也绝不返回任何密钥。
"""

from __future__ import annotations

import socket
import time
import urllib.request
from datetime import UTC, datetime
from threading import Lock
from typing import Any
from urllib.parse import urlparse

from fastapi import Request
from psycopg2.extras import Json

from config import settings
from core.errors import BizError, bad_request, conflict, not_found
from db import get_cursor
from modules.audit.service import record as audit_record
from modules.identity.wechat import (
    check_wechat_miniapp_health,
    get_last_wechat_health_snapshot,
    get_wechat_miniapp_config_status,
    get_wechat_web_config_status,
)
from modules.security.step_up import require_admin_step_up

CONFIG_SCHEMA: list[dict[str, Any]] = [
    {
        "key": "platformName",
        "group": "基础信息",
        "label": "平台名称",
        "type": "string",
        "default": "南山科转通",
        "maxLen": 40,
    },
    {
        "key": "platformIntro",
        "group": "基础信息",
        "label": "平台简介",
        "type": "string",
        "default": "南山区科技成果转化与产学研合作服务平台",
        "maxLen": 200,
    },
    {"key": "serviceHotline", "group": "基础信息", "label": "服务热线", "type": "string", "default": "", "maxLen": 40},
    {"key": "supportEmail", "group": "基础信息", "label": "客服邮箱", "type": "string", "default": "", "maxLen": 80},
    {
        "key": "serviceHours",
        "group": "基础信息",
        "label": "客服服务时间",
        "type": "string",
        "default": "工作日 09:00-18:00",
        "maxLen": 60,
    },
    {
        "key": "userAgreementVersion",
        "group": "基础信息",
        "label": "用户协议版本",
        "type": "string",
        "default": "v1.0",
        "maxLen": 20,
    },
    {
        "key": "privacyPolicyVersion",
        "group": "基础信息",
        "label": "隐私政策版本",
        "type": "string",
        "default": "v1.0",
        "maxLen": 20,
    },
    {
        "key": "cooperationValidDays",
        "group": "业务规则",
        "label": "合作对接有效期(天)",
        "type": "int",
        "default": 30,
        "min": 1,
        "max": 365,
    },
    {
        "key": "maxPendingCooperationPerUser",
        "group": "业务规则",
        "label": "单用户最大待处理对接数",
        "type": "int",
        "default": 10,
        "min": 1,
        "max": 100,
    },
    {
        "key": "enableNewUserRegistration",
        "group": "功能开关",
        "label": "开放新用户注册",
        "type": "bool",
        "default": True,
    },
    {"key": "enableCapitalService", "group": "功能开关", "label": "开放资本对接服务", "type": "bool", "default": True},
    {"key": "enableAiEvaluation", "group": "功能开关", "label": "开放 AI 成果评价", "type": "bool", "default": True},
]

ALLOWED_CONFIG_KEYS = {item["key"]: item for item in CONFIG_SCHEMA}


def _validate_config_data(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise bad_request("配置内容必须为 JSON 对象")
    cleaned: dict[str, Any] = {}
    for key, spec in ALLOWED_CONFIG_KEYS.items():
        val = raw.get(key, spec["default"])
        t = spec["type"]
        if t == "string":
            s = str(val if val is not None else "").strip()
            if len(s) > spec["maxLen"]:
                raise bad_request(f"{spec['label']}长度不能超过 {spec['maxLen']}")
            cleaned[key] = s
        elif t == "int":
            try:
                num = int(val)
            except (TypeError, ValueError):
                raise bad_request(f"{spec['label']}必须为整数") from None
            if num < spec["min"] or num > spec["max"]:
                raise bad_request(f"{spec['label']}须在 {spec['min']}~{spec['max']} 之间")
            cleaned[key] = num
        elif t == "bool":
            cleaned[key] = bool(val)
    return cleaned


def _format_cfg_row(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": r["id"],
        "versionNo": r["version_no"],
        "status": r["status"],
        "configData": r.get("config_data") or {},
        "changeReason": r.get("change_reason") or "",
        "publishedAt": r["published_at"].isoformat() if hasattr(r.get("published_at"), "isoformat") else None,
        "createdAt": r["created_at"].isoformat() if hasattr(r.get("created_at"), "isoformat") else "",
    }


def get_platform_config_state() -> dict[str, Any]:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM platform_config_version WHERE status = 'published' ORDER BY id DESC LIMIT 1")
        pub = cur.fetchone()
        cur.execute("SELECT * FROM platform_config_version WHERE status = 'draft' ORDER BY id DESC LIMIT 1")
        draft = cur.fetchone()
        cur.execute("SELECT * FROM platform_config_version ORDER BY id DESC LIMIT 20")
        versions = [_format_cfg_row(r) for r in (cur.fetchall() or [])]

    return {
        "schema": CONFIG_SCHEMA,
        "published": _format_cfg_row(pub) if pub else None,
        "draft": _format_cfg_row(draft) if draft else None,
        "versions": versions,
        "securityBoundary": [
            "访问权限与 RBAC 鉴权门禁（只读受保护）",
            "Session Guard 与高敏 Step-up 二次验证",
            "HMAC 签名与 Redis 风控限流",
            "内容生态治理敏感词强制审核",
        ],
    }


_TRUSTED_CFG_LOCK = Lock()
_LAST_TRUSTED_CFG: dict[str, Any] | None = None


def get_effective_platform_config(cur: Any = None, *, fail_closed_on_error: bool = False) -> dict[str, Any]:
    """统一服务端业务配置读取器：DB 异常时优先回退最近可信快照，绝不静默恢复已停用功能。"""
    global _LAST_TRUSTED_CFG
    defaults = {k: v["default"] for k, v in ALLOWED_CONFIG_KEYS.items()}

    def _query(c: Any) -> dict[str, Any]:
        c.execute(
            "SELECT version_no, config_data FROM platform_config_version WHERE status = 'published' ORDER BY id DESC LIMIT 1"
        )
        row = c.fetchone()
        data = {**defaults, **(row.get("config_data") or {})} if row else defaults
        return {"versionNo": row["version_no"] if row else "default", "config": data, "degraded": False}

    try:
        if cur is not None:
            res = _query(cur)
        else:
            with get_cursor() as db_cur:
                res = _query(db_cur)
        with _TRUSTED_CFG_LOCK:
            _LAST_TRUSTED_CFG = {"versionNo": res["versionNo"], "config": dict(res["config"])}
        return res
    except Exception as exc:
        if fail_closed_on_error:
            raise BizError("TT_COMMON_50301", "平台配置服务暂不可用，请稍后重试", 503) from exc
        with _TRUSTED_CFG_LOCK:
            if _LAST_TRUSTED_CFG is not None:
                return {
                    "versionNo": _LAST_TRUSTED_CFG["versionNo"],
                    "config": dict(_LAST_TRUSTED_CFG["config"]),
                    "degraded": True,
                }
        return {"versionNo": "default", "config": defaults, "degraded": True}


def get_public_platform_config() -> dict[str, Any]:
    cfg_state = get_effective_platform_config()
    notices: list[dict[str, Any]] = []
    try:
        with get_cursor() as cur:
            cur.execute(
                """SELECT id, title, content, scope, starts_at, ends_at
                   FROM system_maintenance_notice
                   WHERE status = 'published'
                     AND (starts_at IS NULL OR starts_at <= NOW())
                     AND (ends_at IS NULL OR ends_at >= NOW())
                   ORDER BY id DESC LIMIT 3"""
            )
            notices = [
                {
                    "id": n["id"],
                    "title": n["title"],
                    "content": n["content"],
                    "scope": n["scope"],
                    "startsAt": n["starts_at"].isoformat() if hasattr(n.get("starts_at"), "isoformat") else None,
                    "endsAt": n["ends_at"].isoformat() if hasattr(n.get("ends_at"), "isoformat") else None,
                }
                for n in (cur.fetchall() or [])
            ]
    except Exception:
        notices = []
    return {"versionNo": cfg_state["versionNo"], "config": cfg_state["config"], "notices": notices}


def create_config_draft(actor: dict, body: dict, request_id: str | None = None) -> dict[str, Any]:
    reason = str(body.get("changeReason") or "").strip()[:255]
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT * FROM platform_config_version WHERE status = 'published' LIMIT 1")
        pub = cur.fetchone()
        base_data = (pub.get("config_data") or {}) if pub else {k: v["default"] for k, v in ALLOWED_CONFIG_KEYS.items()}
        config_data = _validate_config_data(body.get("configData") or base_data)
        version_no = f"cfg-draft-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
        cur.execute(
            """INSERT INTO platform_config_version (version_no, status, config_data, change_reason, created_by)
               VALUES (%s, 'draft', %s, %s, %s)
               RETURNING *""",
            (version_no, Json(config_data), reason, actor["userId"]),
        )
        row = cur.fetchone()
        audit_record(
            "system.config.draft.create",
            "platform_config_version",
            resource_id=row["id"],
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"versionNo": version_no, "reason": reason},
            request_id=request_id,
            cur=cur,
        )
    return _format_cfg_row(row)


def update_config_draft(actor: dict, draft_id: int, body: dict, request_id: str | None = None) -> dict[str, Any]:
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT * FROM platform_config_version WHERE id = %s FOR UPDATE", (draft_id,))
        row = cur.fetchone()
        if not row:
            raise not_found("配置草稿不存在")
        if row["status"] != "draft":
            raise conflict("仅草稿状态的配置允许编辑")
        config_data = _validate_config_data(body.get("configData") or row.get("config_data"))
        reason = str(body.get("changeReason") if "changeReason" in body else row.get("change_reason") or "").strip()[
            :255
        ]
        cur.execute(
            """UPDATE platform_config_version
               SET config_data = %s, change_reason = %s, updated_at = NOW()
               WHERE id = %s RETURNING *""",
            (Json(config_data), reason, draft_id),
        )
        updated = cur.fetchone()
    return _format_cfg_row(updated)


def publish_config_draft(
    actor: dict,
    draft_id: int,
    body: dict,
    request_id: str | None = None,
    request: Request | None = None,
) -> dict[str, Any]:
    reason = str(body.get("changeReason") or "").strip()[:255]
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT * FROM platform_config_version WHERE id = %s FOR UPDATE", (draft_id,))
        draft = cur.fetchone()
        if not draft:
            raise not_found("配置草稿不存在")
        if draft["status"] != "draft":
            raise conflict("仅草稿状态的配置可发布")

        step_up_row = require_admin_step_up(
            cur,
            request,
            actor,
            purpose="admin_config_publish",
            target_resource=draft_id,
            body=body,
        )

        cur.execute(
            "UPDATE platform_config_version SET status = 'retired', updated_at = NOW() WHERE status = 'published'"
        )
        pub_ver = f"cfg-v{datetime.now(UTC).strftime('%Y%m%d.%H%M%S')}"
        cur.execute(
            """UPDATE platform_config_version
               SET status = 'published', version_no = %s,
                   change_reason = COALESCE(NULLIF(%s, ''), change_reason),
                   published_by = %s, published_at = NOW(), updated_at = NOW()
               WHERE id = %s RETURNING *""",
            (pub_ver, reason, actor["userId"], draft_id),
        )
        published = cur.fetchone()
        audit_record(
            "system.config.publish",
            "platform_config_version",
            resource_id=draft_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"versionNo": pub_ver, "reason": reason, "stepUpGrantId": step_up_row.get("id")},
            request_id=request_id,
            cur=cur,
        )
    return _format_cfg_row(published)


def rollback_config_version(
    actor: dict,
    version_id: int,
    reason: str = "",
    request_id: str | None = None,
    request: Request | None = None,
    body: dict | None = None,
) -> dict[str, Any]:
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT * FROM platform_config_version WHERE id = %s FOR UPDATE", (version_id,))
        target = cur.fetchone()
        if not target:
            raise not_found("目标配置版本不存在")
        if target["status"] == "draft":
            raise bad_request("不能直接回滚到草稿状态")

        step_up_row = require_admin_step_up(
            cur,
            request,
            actor,
            purpose="admin_config_rollback",
            target_resource=version_id,
            body=body,
        )

        cur.execute(
            "UPDATE platform_config_version SET status = 'retired', updated_at = NOW() WHERE status = 'published'"
        )
        cur.execute(
            """UPDATE platform_config_version
               SET status = 'published', published_by = %s, published_at = NOW(), updated_at = NOW()
               WHERE id = %s RETURNING *""",
            (actor["userId"], version_id),
        )
        restored = cur.fetchone()
        audit_record(
            "system.config.rollback",
            "platform_config_version",
            resource_id=version_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={
                "versionNo": restored["version_no"],
                "reason": reason[:200],
                "stepUpGrantId": step_up_row.get("id"),
            },
            request_id=request_id,
            cur=cur,
        )
    return _format_cfg_row(restored)


_WECHAT_METRICS_LOCK = Lock()
_WECHAT_METRICS_CACHE: dict[str, Any] | None = None
_WECHAT_METRICS_AT: float = 0.0
_WECHAT_METRICS_TTL = 30.0


def _collect_wechat_metrics(*, force_refresh: bool = False) -> dict[str, Any]:
    """聚合微信小程序绑定用户数与业务时区（Asia/Shanghai）今日登录指标，异常时返回 None。"""
    global _WECHAT_METRICS_CACHE, _WECHAT_METRICS_AT

    now = time.monotonic()
    with _WECHAT_METRICS_LOCK:
        if not force_refresh and _WECHAT_METRICS_CACHE is not None and (now - _WECHAT_METRICS_AT) < _WECHAT_METRICS_TTL:
            return dict(_WECHAT_METRICS_CACHE)

    metrics: dict[str, Any] = {
        "loginToday": None,
        "loginSuccessToday": None,
        "loginFailedToday": None,
        "loginSuccessRate": None,
        "boundUsers": None,
        "lastLoginSuccessAt": None,
    }
    try:
        appid = str(getattr(settings, "WECHAT_APPID", "") or "").strip()
        with get_cursor() as cur:
            if appid:
                cur.execute(
                    """SELECT COUNT(DISTINCT ei.user_id) AS bound_cnt
                       FROM external_identity ei
                       JOIN app_user au ON au.id = ei.user_id
                       WHERE ei.issuer = 'wechat-mini'
                         AND ei.tenant_id = %s
                         AND ei.unlinked_at IS NULL
                         AND au.deleted_at IS NULL
                         AND au.status = 'active'""",
                    (appid,),
                )
            else:
                cur.execute(
                    """SELECT COUNT(DISTINCT ei.user_id) AS bound_cnt
                       FROM external_identity ei
                       JOIN app_user au ON au.id = ei.user_id
                       WHERE ei.issuer = 'wechat-mini'
                         AND ei.unlinked_at IS NULL
                         AND au.deleted_at IS NULL
                         AND au.status = 'active'"""
                )
            bound_row = cur.fetchone() or {}
            metrics["boundUsers"] = int(bound_row.get("bound_cnt") or 0)

            cur.execute(
                """SELECT
                       COUNT(*) AS total_events,
                       COUNT(*) FILTER (
                           WHERE action = 'auth.wechat_mini.login_success'
                             AND (created_at AT TIME ZONE 'Asia/Shanghai')::date = (NOW() AT TIME ZONE 'Asia/Shanghai')::date
                       ) AS success_today,
                       COUNT(*) FILTER (
                           WHERE action = 'auth.wechat_mini.login_failed'
                             AND (created_at AT TIME ZONE 'Asia/Shanghai')::date = (NOW() AT TIME ZONE 'Asia/Shanghai')::date
                       ) AS failed_today,
                       MAX(created_at) FILTER (WHERE action = 'auth.wechat_mini.login_success') AS last_success_at
                   FROM audit_log
                   WHERE action IN ('auth.wechat_mini.login_success', 'auth.wechat_mini.login_failed')"""
            )
            log_row = cur.fetchone() or {}
            total_events = int(log_row.get("total_events") or 0)
            if total_events > 0:
                succ = int(log_row.get("success_today") or 0)
                fail = int(log_row.get("failed_today") or 0)
                total_today = succ + fail
                metrics["loginSuccessToday"] = succ
                metrics["loginFailedToday"] = fail
                metrics["loginToday"] = total_today
                metrics["loginSuccessRate"] = round(succ / total_today, 4) if total_today > 0 else None
            last_ts = log_row.get("last_success_at")
            if last_ts is not None:
                metrics["lastLoginSuccessAt"] = last_ts.isoformat() if hasattr(last_ts, "isoformat") else str(last_ts)
    except Exception:
        pass

    with _WECHAT_METRICS_LOCK:
        _WECHAT_METRICS_CACHE = dict(metrics)
        _WECHAT_METRICS_AT = time.monotonic()
    return metrics


def list_integrations() -> dict[str, Any]:
    """第三方服务脱敏配置与今日投递统计（绝不暴露密码或 API Key）。"""
    sms_stats = {"acceptedToday": 0, "failedToday": 0, "verifiedToday": 0}
    email_stats = {"acceptedToday": 0, "failedToday": 0}
    try:
        with get_cursor() as cur:
            cur.execute("SELECT to_regclass('auth_challenge') AS rel")
            if (cur.fetchone() or {}).get("rel"):
                cur.execute(
                    """SELECT channel,
                              count(*) FILTER (WHERE send_state IN ('accepted', 'delivered')) AS accepted_cnt,
                              count(*) FILTER (WHERE send_state IN ('failed', 'rejected')) AS failed_cnt,
                              count(*) FILTER (WHERE status = 'consumed') AS verified_cnt
                       FROM auth_challenge
                       WHERE created_at >= DATE_TRUNC('day', NOW())
                       GROUP BY channel"""
                )
                for r in cur.fetchall() or []:
                    if r.get("channel") == "sms":
                        sms_stats = {
                            "acceptedToday": int(r.get("accepted_cnt") or 0),
                            "failedToday": int(r.get("failed_cnt") or 0),
                            "verifiedToday": int(r.get("verified_cnt") or 0),
                        }
                    elif r.get("channel") == "email":
                        email_stats = {
                            "acceptedToday": int(r.get("accepted_cnt") or 0),
                            "failedToday": int(r.get("failed_cnt") or 0),
                        }
    except Exception:
        pass

    sms_user = bool(getattr(settings, "SENDCLOUD_SMS_USER", ""))
    sms_key = bool(getattr(settings, "SENDCLOUD_SMS_KEY", ""))
    smtp_host = str(getattr(settings, "SMTP_HOST", "") or "")
    smtp_port = getattr(settings, "SMTP_PORT", None)
    smtp_user = bool(getattr(settings, "SMTP_USER", ""))
    smtp_pass = bool(getattr(settings, "SMTP_PASSWORD", ""))
    wx_mini = get_wechat_miniapp_config_status()
    wx_web = get_wechat_web_config_status()
    wx_health = get_last_wechat_health_snapshot()
    wx_metrics = _collect_wechat_metrics()
    if not wx_mini.configured:
        wx_summary = "未配置微信小程序凭证"
    elif not wx_mini.enabled:
        wx_summary = "小程序凭证已安全配置（登录开关未启用）"
    else:
        wx_summary = "微信小程序身份认证已启用"

    ai_url = str(getattr(settings, "AI_CHAT_STREAM_URL", "") or "")
    redis_enabled = bool(getattr(settings, "REDIS_ENABLED", False))

    items = [
        {
            "id": "sendcloud_sms",
            "name": "SendCloud 短信服务",
            "provider": "SendCloud",
            "configured": sms_user and sms_key,
            "enabled": bool(getattr(settings, "SMS_ENABLED", sms_user and sms_key)),
            "summary": f"模板 {getattr(settings, 'SENDCLOUD_SMS_TEMPLATE_ID', '') or '未配置'} / 签名 {getattr(settings, 'SENDCLOUD_SMS_SIGN_ID', '') or '未配置'}",
            "details": {
                "templateId": str(getattr(settings, "SENDCLOUD_SMS_TEMPLATE_ID", "") or "未配置"),
                "signId": str(getattr(settings, "SENDCLOUD_SMS_SIGN_ID", "") or "未配置"),
                "credentialsConfigured": sms_user and sms_key,
                **sms_stats,
            },
        },
        {
            "id": "sendcloud_email",
            "name": "SendCloud 邮件服务 (SMTP)",
            "provider": "SendCloud SMTP",
            "configured": bool(smtp_host and smtp_user and smtp_pass),
            "enabled": bool(smtp_host),
            "summary": f"{smtp_host or '未配置主机'}:{smtp_port or '-'}",
            "details": {
                "smtpHost": smtp_host or "未配置",
                "smtpPort": smtp_port or "未配置",
                "tlsMode": "STARTTLS/SSL" if smtp_host else "未配置",
                "fromName": str(getattr(settings, "SMTP_FROM_NAME", "") or "南山科转通"),
                "credentialsConfigured": smtp_user and smtp_pass,
                **email_stats,
            },
        },
        {
            "id": "wechat_auth",
            "name": "微信身份认证",
            "provider": "WeChat MiniApp",
            "configured": wx_mini.configured,
            "enabled": wx_mini.enabled,
            "summary": wx_summary,
            "details": {
                "miniappConfigured": wx_mini.configured,
                "miniappEnabled": wx_mini.enabled,
                "appidConfigured": wx_mini.appid_configured,
                "appidMasked": wx_mini.appid_masked or "未配置",
                "secretConfigured": wx_mini.secret_configured,
                "webConfigured": wx_web["configured"],
                "webEnabled": wx_web["enabled"],
            },
            "health": wx_health,
            "metrics": wx_metrics,
        },
        {
            "id": "ai_model_service",
            "name": "AI 模型与 Agent 服务",
            "provider": "Nanshan AI Agent",
            "configured": bool(ai_url),
            "enabled": bool(ai_url),
            "summary": "内部 Agent 已配置" if ai_url else "未配置 AI Agent 地址",
            "details": {
                "agentConfigured": bool(ai_url),
                "featureEnabled": bool(getattr(settings, "AI_FEATURE_ENABLED", True)),
                "chatRunsEnabled": bool(getattr(settings, "AI_CHAT_RUNS_ENABLED", True)),
            },
        },
        {
            "id": "redis",
            "name": "Redis 缓存与风控",
            "provider": "Redis",
            "configured": bool(getattr(settings, "REDIS_URL", "")),
            "enabled": redis_enabled,
            "summary": "已启用" if redis_enabled else "未启用（进程内降级模式）",
            "details": {"enabled": redis_enabled},
        },
        {
            "id": "file_storage",
            "name": "媒体与文件存储",
            "provider": "Local Media Storage",
            "configured": True,
            "enabled": True,
            "summary": "本地受控媒体目录存储",
            "details": {"storageType": "local"},
        },
    ]
    return {"list": items, "total": len(items)}


def check_integration(actor: dict, integration_id: str, request_id: str | None = None) -> dict[str, Any]:
    """受控的第三方服务连通性/配置检查（不外发真实短信或邮件）。"""
    status = "unknown"
    message = ""
    dimensions: dict[str, str] = {}
    if integration_id == "sendcloud_sms":
        ok = bool(getattr(settings, "SENDCLOUD_SMS_USER", "") and getattr(settings, "SENDCLOUD_SMS_KEY", ""))
        status = "configured" if ok else "not_configured"
        message = "短信凭证与模板配置完整（未触发真实短信发送，未探测连通性与认证）" if ok else "缺少 SendCloud 短信凭证"
        dimensions = {
            "configurationStatus": "configured" if ok else "not_configured",
            "connectivityStatus": "not_probed",
            "authenticationStatus": "not_probed",
            "capabilityStatus": "not_probed",
        }
    elif integration_id == "sendcloud_email":
        host = str(getattr(settings, "SMTP_HOST", "") or "")
        port = int(getattr(settings, "SMTP_PORT", 0) or 0)
        if not host or not port:
            status, message = "not_configured", "未配置 SMTP 主机或端口"
            dimensions = {
                "configurationStatus": "not_configured",
                "connectivityStatus": "not_probed",
                "authenticationStatus": "not_probed",
                "capabilityStatus": "not_probed",
            }
        else:
            try:
                with socket.create_connection((host, port), timeout=2.5):
                    status, message = "healthy", f"TCP 连通正常 ({host}:{port}，未触发真实发信)"
                    dimensions = {
                        "configurationStatus": "configured",
                        "connectivityStatus": "reachable",
                        "authenticationStatus": "not_probed",
                        "capabilityStatus": "not_probed",
                    }
            except Exception as exc:
                status, message = "unavailable", f"SMTP TCP 连通失败: {type(exc).__name__}"
                dimensions = {
                    "configurationStatus": "configured",
                    "connectivityStatus": "unreachable",
                    "authenticationStatus": "not_probed",
                    "capabilityStatus": "unavailable",
                }
    elif integration_id == "ai_model_service":
        url = str(getattr(settings, "AI_CHAT_STREAM_URL", "") or "").strip()
        if not url:
            status, message = "not_configured", "未配置 AI Agent 地址"
            dimensions = {
                "configurationStatus": "not_configured",
                "connectivityStatus": "not_probed",
                "authenticationStatus": "not_probed",
                "capabilityStatus": "not_probed",
            }
        else:
            parsed = urlparse(url)
            ready_url = f"{parsed.scheme}://{parsed.netloc}/internal/ai/ready"
            try:
                req = urllib.request.Request(
                    ready_url, headers={"X-AI-Service-Key": str(getattr(settings, "AI_INTERNAL_SERVICE_KEY", "") or "")}
                )
                with urllib.request.urlopen(req, timeout=2.0) as resp:
                    status = "healthy" if resp.status == 200 else "degraded"
                    message = f"Agent 内部就绪探针 HTTP {resp.status}"
                    dimensions = {
                        "configurationStatus": "configured",
                        "connectivityStatus": "reachable",
                        "authenticationStatus": "authenticated" if resp.status == 200 else "failed",
                        "capabilityStatus": "available" if resp.status == 200 else "degraded",
                    }
            except Exception as exc:
                status, message = "unavailable", f"Agent 探测失败: {type(exc).__name__}"
                dimensions = {
                    "configurationStatus": "configured",
                    "connectivityStatus": "unreachable",
                    "authenticationStatus": "not_probed",
                    "capabilityStatus": "unavailable",
                }
    elif integration_id == "redis":
        if not getattr(settings, "REDIS_ENABLED", False):
            status, message = "disabled", "Redis 未启用"
            dimensions = {
                "configurationStatus": "disabled",
                "connectivityStatus": "not_probed",
                "authenticationStatus": "not_probed",
                "capabilityStatus": "disabled",
            }
        else:
            try:
                import redis as redis_lib

                ok = bool(redis_lib.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=1.5).ping())
                status, message = ("healthy", "Redis PING 成功") if ok else ("unavailable", "Redis PING 返回 False")
                dimensions = {
                    "configurationStatus": "configured",
                    "connectivityStatus": "reachable" if ok else "unreachable",
                    "authenticationStatus": "authenticated" if ok else "failed",
                    "capabilityStatus": "available" if ok else "unavailable",
                }
            except Exception as exc:
                status, message = "unavailable", f"Redis 连接失败: {type(exc).__name__}"
                dimensions = {
                    "configurationStatus": "configured",
                    "connectivityStatus": "unreachable",
                    "authenticationStatus": "not_probed",
                    "capabilityStatus": "unavailable",
                }
    elif integration_id == "file_storage":
        try:
            root = settings.media_root_path
            root.mkdir(parents=True, exist_ok=True)
            probe = root / ".integration_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            status, message = "healthy", "媒体目录读写探测正常"
            dimensions = {
                "configurationStatus": "configured",
                "connectivityStatus": "reachable",
                "authenticationStatus": "not_applicable",
                "capabilityStatus": "available",
            }
        except Exception as exc:
            status, message = "unavailable", f"媒体目录不可写: {type(exc).__name__}"
            dimensions = {
                "configurationStatus": "configured",
                "connectivityStatus": "unreachable",
                "authenticationStatus": "not_applicable",
                "capabilityStatus": "unavailable",
            }
    elif integration_id == "wechat_auth":
        wx_res = check_wechat_miniapp_health(request_id=request_id)
        audit_record(
            "system.integration.check",
            "integration",
            resource_id=integration_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={
                "status": wx_res.get("status"),
                "errorCode": wx_res.get("errorCode"),
                "latencyMs": wx_res.get("latencyMs"),
                "message": str(wx_res.get("message") or "")[:120],
            },
            request_id=request_id,
        )
        return {"id": integration_id, "integrationId": integration_id, **wx_res}
    else:
        raise not_found("未找到指定第三方服务")

    audit_record(
        "system.integration.check",
        "integration",
        resource_id=integration_id,
        actor_user_id=actor["userId"],
        actor_user_no=actor.get("userNo", ""),
        details={"status": status, "message": message[:120]},
        request_id=request_id,
    )
    return {
        "id": integration_id,
        "status": status,
        "message": message,
        "checkedAt": datetime.now(UTC).isoformat(),
        **({"dimensions": dimensions} if dimensions else {}),
    }


def list_maintenance_notices() -> dict[str, Any]:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM system_maintenance_notice ORDER BY id DESC LIMIT 30")
        items = [
            {
                "id": r["id"],
                "title": r["title"],
                "content": r.get("content") or "",
                "scope": r.get("scope") or "all",
                "status": r["status"],
                "createdAt": r["created_at"].isoformat() if hasattr(r.get("created_at"), "isoformat") else "",
            }
            for r in (cur.fetchall() or [])
        ]
    return {"list": items, "total": len(items)}


def create_maintenance_notice(actor: dict, body: dict, request_id: str | None = None) -> dict[str, Any]:
    title = str(body.get("title") or "").strip()[:160]
    content = str(body.get("content") or "").strip()[:2000]
    scope = str(body.get("scope") or "all").strip()[:64]
    status = str(body.get("status") or "draft").strip()
    if not title:
        raise bad_request("公告标题不能为空")
    if status not in ("draft", "published", "ended"):
        raise bad_request("状态必须为 draft / published / ended")

    with get_cursor(commit=True) as cur:
        cur.execute(
            """INSERT INTO system_maintenance_notice (title, content, scope, status, created_by)
               VALUES (%s, %s, %s, %s, %s) RETURNING *""",
            (title, content, scope, status, actor["userId"]),
        )
        r = cur.fetchone()
        audit_record(
            "system.maintenance.create",
            "system_maintenance_notice",
            resource_id=r["id"],
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"title": title, "status": status},
            request_id=request_id,
            cur=cur,
        )
    return {"id": r["id"], "title": r["title"], "content": r["content"], "scope": r["scope"], "status": r["status"]}


def update_maintenance_notice(actor: dict, notice_id: int, body: dict, request_id: str | None = None) -> dict[str, Any]:
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT * FROM system_maintenance_notice WHERE id = %s FOR UPDATE", (notice_id,))
        row = cur.fetchone()
        if not row:
            raise not_found("维护公告不存在")
        title = str(body.get("title") or row["title"]).strip()[:160]
        content = str(body.get("content") if "content" in body else row.get("content") or "").strip()[:2000]
        status = str(body.get("status") or row["status"]).strip()
        if status not in ("draft", "published", "ended"):
            raise bad_request("状态必须为 draft / published / ended")
        cur.execute(
            """UPDATE system_maintenance_notice
               SET title = %s, content = %s, status = %s, updated_at = NOW()
               WHERE id = %s RETURNING *""",
            (title, content, status, notice_id),
        )
        r = cur.fetchone()
        audit_record(
            "system.maintenance.update",
            "system_maintenance_notice",
            resource_id=notice_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"status": status},
            request_id=request_id,
            cur=cur,
        )
    return {"id": r["id"], "title": r["title"], "content": r["content"], "scope": r["scope"], "status": r["status"]}
