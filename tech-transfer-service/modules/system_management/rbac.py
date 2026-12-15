"""管理员管理与四层 RBAC 权限治理服务（Phase P4 Batch B）。

安全约束：
- 严禁返回明文密码；手机号/邮箱默认脱敏。
- 最后一个有效超级管理员受并发行锁（FOR UPDATE）保护，禁止误停用或撤权。
- 授权变更、停用或强制下线立即递增 session_version、吊销 auth_session 并失效 auth_cache。
- 操作者不得授予自己未拥有的权限，非超级管理员不得创建/授予超级管理员角色。
"""

from __future__ import annotations

import json
import re
from typing import Any

from fastapi import Request
from psycopg2.extras import Json

from core import auth_cache
from core.errors import bad_request, conflict, forbidden, not_found
from db import get_cursor
from modules.audit.service import record as audit_record
from modules.security.rbac_enforcer import AuthorizationContext, resolve_authorization_context
from modules.security.step_up import require_admin_step_up

PERMISSION_CATALOG: list[dict[str, Any]] = [
    {
        "module": "系统管理",
        "items": [
            {"code": "system.overview.read", "label": "查看系统概况", "layer": "L1/L2"},
            {"code": "system.admin.read", "label": "查看管理员列表", "layer": "L1/L2"},
            {"code": "system.admin.grant", "label": "授予管理员权限", "layer": "L2"},
            {"code": "system.admin.revoke", "label": "撤销管理员权限", "layer": "L2"},
            {"code": "system.admin.disable", "label": "停用/启用管理员", "layer": "L2"},
            {"code": "system.admin.session.revoke", "label": "强制下线管理员会话", "layer": "L2"},
            {"code": "system.role.read", "label": "查看角色权限", "layer": "L1/L2"},
            {"code": "system.role.create", "label": "新增角色", "layer": "L2"},
            {"code": "system.role.update", "label": "编辑角色权限", "layer": "L2"},
            {"code": "system.config.read", "label": "查看平台配置", "layer": "L1/L2"},
            {"code": "system.config.edit", "label": "编辑平台配置草稿", "layer": "L2"},
            {"code": "system.config.publish", "label": "发布/回滚平台配置", "layer": "L2"},
            {"code": "system.integration.read", "label": "查看第三方服务", "layer": "L1/L2"},
            {"code": "system.integration.test", "label": "执行服务连通性检测", "layer": "L2"},
            {"code": "system.version.read", "label": "查看版本与迁移台账", "layer": "L1/L2"},
        ],
    },
    {
        "module": "AI 服务管理",
        "items": [
            {"code": "ai.model.read", "label": "查看模型配置", "layer": "L2"},
            {"code": "ai.model.manage", "label": "编辑模型草稿", "layer": "L2"},
            {"code": "ai.model.test", "label": "检测模型连接", "layer": "L2"},
            {"code": "ai.credential.manage", "label": "管理模型访问密钥", "layer": "L2"},
            {"code": "ai.runtime.publish", "label": "发布模型配置", "layer": "L2"},
            {"code": "ai.runtime.rollback", "label": "回滚模型配置", "layer": "L2"},
            {"code": "ai.routing.manage", "label": "分配业务模型", "layer": "L2"},
            {"code": "ai.health.read", "label": "查看模型健康及实例", "layer": "L2"},
            {"code": "ai.usage.read", "label": "查看模型调用量", "layer": "L2"},
            {"code": "ai.overview.read", "label": "查看推荐概览", "layer": "L1/L2"},
            {"code": "ai.recommendation.read", "label": "查看推荐记录", "layer": "L1/L2"},
            {"code": "ai.recommendation.detail", "label": "查看推荐执行详情", "layer": "L2/L4"},
            {"code": "ai.diagnostics.read", "label": "查看 AI 诊断监控", "layer": "L2"},
            {"code": "ai.feedback.read", "label": "查看推荐反馈", "layer": "L1/L2"},
            {"code": "ai.feedback.handle", "label": "复核处理推荐反馈", "layer": "L2"},
            {"code": "ai.strategy.read", "label": "查看推荐策略与词库", "layer": "L1/L2"},
            {"code": "ai.strategy.edit", "label": "编辑策略草稿与词库", "layer": "L2"},
            {"code": "ai.strategy.review", "label": "审核推荐策略", "layer": "L2"},
            {"code": "ai.strategy.publish", "label": "发布推荐策略", "layer": "L2"},
            {"code": "ai.strategy.rollback", "label": "回滚推荐策略", "layer": "L2"},
            {"code": "ai.lab.execute", "label": "执行推荐实验室测试", "layer": "L2"},
            {"code": "ai.evaluation.execute", "label": "执行批量评测", "layer": "L2"},
            {"code": "ai.model.monitor", "label": "查看模型运行监控", "layer": "L2"},
            {"code": "ai.cost.read", "label": "查看模型用量统计", "layer": "L4"},
        ],
    },
    {
        "module": "业务与内容治理",
        "items": [
            {"code": "business.read", "label": "查看成果/需求/合作/机构", "layer": "L1/L3"},
            {"code": "business.write", "label": "新增与编辑业务数据", "layer": "L2/L3"},
            {"code": "business.review", "label": "审核成果/需求/机构", "layer": "L2"},
            {"code": "content.read", "label": "查看内容生态治理", "layer": "L1"},
            {"code": "content.write", "label": "管理过滤词库", "layer": "L2"},
            {"code": "content.review", "label": "复核用户举报", "layer": "L2"},
        ],
    },
    {
        "module": "操作审计",
        "items": [
            {"code": "audit.read", "label": "查看操作日志", "layer": "L1/L2"},
            {"code": "audit.export", "label": "导出脱敏审计记录", "layer": "L2/L4"},
        ],
    },
]

ALL_PERMISSION_CODES = frozenset(item["code"] for group in PERMISSION_CATALOG for item in group["items"])

_ROLE_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,48}$")


def _mask_phone(phone: str | None) -> str:
    s = (phone or "").strip()
    if len(s) >= 7:
        return f"{s[:3]}****{s[-4:]}"
    return s or ""


def _mask_email(email: str | None) -> str:
    s = (email or "").strip()
    if "@" not in s:
        return ""
    local, dom = s.split("@", 1)
    prefix = local[:2] if len(local) >= 2 else local[:1]
    return f"{prefix}***@{dom}"


def _parse_perms(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(x) for x in raw]
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
            return [str(x) for x in data] if isinstance(data, list) else []
        except Exception:
            return []
    return []


def _actor_ctx(cur: Any, actor_id: int) -> AuthorizationContext:
    ctx = resolve_authorization_context(actor_id, cur=cur)
    if ctx is None:
        raise forbidden("当前账号无有效后台管理权限")
    return ctx


def _actor_permissions(cur: Any, actor_id: int) -> tuple[str, set[str]]:
    """查询操作者当前有效的后台角色与权限集合（严格以统一授权解析为准）。"""
    ctx = resolve_authorization_context(actor_id, cur=cur)
    if ctx is None:
        return "", set()
    return ctx.role_code, set(ctx.permissions)


def _lock_super_admin_guard(cur: Any) -> None:
    """统一事务锁顺序：所有可能影响超管/高权管理员的写路径必须最先获取该事务锁。"""
    cur.execute("SELECT pg_advisory_xact_lock(hashtext('nanshan:rbac:super_admin'))")


def _assert_not_last_super_admin(cur: Any, target_user_id: int) -> None:
    """并发锁校验：禁止停用、撤权或降级最后一个有效 super_admin。"""
    cur.execute(
        """SELECT aur.user_id
           FROM admin_user_role aur
           JOIN admin_role r ON r.code = aur.role_code
           JOIN app_user u ON u.id = aur.user_id
           WHERE aur.role_code = 'super_admin'
             AND aur.status = 'active'
             AND r.status = 'active'
             AND u.status = 'active'
             AND u.deleted_at IS NULL
           FOR UPDATE OF aur"""
    )
    active_ids = {int(r["user_id"]) for r in (cur.fetchall() or [])}
    cur.execute(
        """SELECT ur.user_id
           FROM user_role ur
           JOIN app_user u ON u.id = ur.user_id
           WHERE ur.role_code = 'admin'
             AND u.status = 'active'
             AND u.deleted_at IS NULL
             AND NOT EXISTS (SELECT 1 FROM admin_user_role aur WHERE aur.user_id = ur.user_id)"""
    )
    active_ids.update(int(r["user_id"]) for r in (cur.fetchall() or []))
    if active_ids == {int(target_user_id)}:
        raise conflict("不能停用或撤销最后一个有效超级管理员", {"reason": "last_super_admin_protected"})


def _revoke_tokens_and_cache(cur: Any, user_id: int) -> None:
    cur.execute("UPDATE app_user SET session_version = COALESCE(session_version, 1) + 1 WHERE id = %s", (user_id,))
    cur.execute(
        "UPDATE admin_user_role SET authorization_version = COALESCE(authorization_version, 1) + 1 WHERE user_id = %s",
        (user_id,),
    )
    cur.execute(
        "UPDATE auth_session SET status = 'revoked', revoked_at = NOW() WHERE user_id = %s AND status = 'active'",
        (user_id,),
    )
    auth_cache.invalidate_user(user_id)


def list_permissions() -> dict[str, Any]:
    return {"groups": PERMISSION_CATALOG, "total": len(ALL_PERMISSION_CODES)}


def list_roles() -> dict[str, Any]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT r.code, r.name, r.description, r.is_builtin, r.permissions, r.status,
                      r.created_at, r.updated_at,
                      (SELECT COUNT(*) FROM admin_user_role aur WHERE aur.role_code = r.code AND aur.status = 'active') AS member_count
               FROM admin_role r
               ORDER BY r.is_builtin DESC, r.created_at ASC"""
        )
        items = []
        for r in cur.fetchall() or []:
            items.append(
                {
                    "code": r["code"],
                    "name": r["name"],
                    "description": r.get("description") or "",
                    "isBuiltin": bool(r.get("is_builtin")),
                    "permissions": _parse_perms(r.get("permissions")),
                    "status": r["status"],
                    "memberCount": int(r.get("member_count") or 0),
                    "updatedAt": r["updated_at"].isoformat() if hasattr(r.get("updated_at"), "isoformat") else "",
                }
            )
    return {"list": items, "total": len(items)}


def create_role(actor: dict, body: dict, request_id: str | None = None) -> dict[str, Any]:
    code = str(body.get("code") or "").strip().lower()
    name = str(body.get("name") or "").strip()
    description = str(body.get("description") or "").strip()[:200]
    perms = [str(p).strip() for p in (body.get("permissions") or []) if str(p).strip()]

    if not _ROLE_CODE_RE.fullmatch(code):
        raise bad_request("角色编码须为 2-49 位小写字母/数字/下划线，且以字母开头")
    if not name or len(name) > 64:
        raise bad_request("角色名称不能为空且不超过 64 字")
    if "*" in perms or code == "super_admin":
        raise forbidden("禁止通过接口创建超级管理员或通配符角色")
    invalid = [p for p in perms if p not in ALL_PERMISSION_CODES]
    if invalid:
        raise bad_request(f"包含未知权限编码: {', '.join(invalid[:5])}")

    with get_cursor(commit=True) as cur:
        _, actor_perms = _actor_permissions(cur, int(actor["userId"]))
        if "*" not in actor_perms and not set(perms).issubset(actor_perms):
            raise forbidden("操作者不能授予自己未拥有的权限")

        cur.execute("SELECT 1 FROM admin_role WHERE code = %s", (code,))
        if cur.fetchone():
            raise conflict("角色编码已存在")

        cur.execute(
            """INSERT INTO admin_role (code, name, description, is_builtin, permissions, status)
               VALUES (%s, %s, %s, FALSE, %s, 'active')""",
            (code, name, description, Json(sorted(set(perms)))),
        )
        audit_record(
            "system.role.create",
            "admin_role",
            resource_id=code,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"name": name, "permCount": len(perms)},
            request_id=request_id,
            cur=cur,
        )
    return {
        "code": code,
        "name": name,
        "description": description,
        "permissions": sorted(set(perms)),
        "status": "active",
    }


def update_role(
    actor: dict,
    code: str,
    body: dict,
    request_id: str | None = None,
    request: Request | None = None,
) -> dict[str, Any]:
    clean_code = str(code or "").strip().lower()
    with get_cursor(commit=True) as cur:
        _lock_super_admin_guard(cur)
        cur.execute("SELECT * FROM admin_role WHERE code = %s FOR UPDATE", (clean_code,))
        role = cur.fetchone()
        if not role:
            raise not_found("角色不存在")
        if clean_code == "super_admin":
            raise forbidden("内置超级管理员角色受保护，禁止修改权限")

        actor_ctx = _actor_ctx(cur, int(actor["userId"]))
        if not actor_ctx.is_super_admin and actor_ctx.role_code == clean_code:
            raise forbidden("禁止修改自己当前所持有的角色权限（防间接提权）")

        name = str(body.get("name") or role["name"]).strip()
        description = str(body.get("description") if "description" in body else role.get("description") or "").strip()[
            :200
        ]
        raw_perms = body.get("permissions")
        perms = (
            _parse_perms(role.get("permissions"))
            if raw_perms is None
            else [str(p).strip() for p in raw_perms if str(p).strip()]
        )

        if "*" in perms:
            raise forbidden("普通角色禁止授予通配符权限")
        invalid = [p for p in perms if p not in ALL_PERMISSION_CODES]
        if invalid:
            raise bad_request(f"包含未知权限编码: {', '.join(invalid[:5])}")
        if not actor_ctx.is_super_admin and not set(perms).issubset(actor_ctx.permissions):
            raise forbidden("操作者不能授予自己未拥有的权限")

        step_up_row = require_admin_step_up(
            cur,
            request,
            actor,
            purpose="admin_role_update",
            target_resource=clean_code,
            body=body,
            operation_context={
                "previousRole": dict(role),
                "name": name,
                "description": description,
                "permissions": sorted(set(perms)),
            },
        )

        cur.execute(
            """UPDATE admin_role
               SET name = %s, description = %s, permissions = %s, updated_at = NOW()
               WHERE code = %s""",
            (name, description, Json(sorted(set(perms))), clean_code),
        )
        cur.execute(
            """UPDATE admin_user_role
               SET authorization_version = COALESCE(authorization_version, 1) + 1
               WHERE role_code = %s
               RETURNING user_id""",
            (clean_code,),
        )
        for holder in cur.fetchall() or []:
            auth_cache.invalidate_user(int(holder["user_id"]))

        audit_record(
            "system.role.update",
            "admin_role",
            resource_id=clean_code,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={
                "name": name,
                "permCount": len(perms),
                "stepUpGrantId": step_up_row.get("id"),
            },
            request_id=request_id,
            cur=cur,
        )
    return {"code": clean_code, "name": name, "description": description, "permissions": sorted(set(perms))}


def list_administrators(
    keyword: str = "",
    role_code: str = "",
    status: str = "",
    department: str = "",
) -> dict[str, Any]:
    where = ["1=1"]
    params: list[Any] = []
    kw = (keyword or "").strip()
    if kw:
        where.append("(u.user_no ILIKE %s OR COALESCE(p.display_name, '') ILIKE %s)")
        params.extend([f"%{kw}%", f"%{kw}%"])
    if role_code:
        where.append("aur.role_code = %s")
        params.append(role_code.strip())
    if status in ("active", "disabled"):
        where.append("aur.status = %s")
        params.append(status)
    if department:
        where.append("aur.department ILIKE %s")
        params.append(f"%{department.strip()}%")

    where_sql = " WHERE " + " AND ".join(where)

    with get_cursor() as cur:
        cur.execute(
            """SELECT aur.user_id, u.user_no, u.status AS user_status,
                      (SELECT MAX(COALESCE(s.auth_time, s.issued_at, s.created_at))
                       FROM auth_session s WHERE s.user_id = aur.user_id) AS last_login_at,
                      p.display_name, p.phone, p.email,
                      aur.role_code, r.name AS role_name, aur.department, aur.data_scope,
                      aur.status, aur.grant_reason, aur.granted_at,
                      (SELECT COUNT(*) FROM auth_session s WHERE s.user_id = aur.user_id AND s.status = 'active') AS active_sessions
               FROM admin_user_role aur
               JOIN app_user u ON u.id = aur.user_id
               LEFT JOIN user_profile p ON p.user_id = aur.user_id
               LEFT JOIN admin_role r ON r.code = aur.role_code"""
            + where_sql
            + " ORDER BY aur.status ASC, aur.granted_at DESC",
            params,
        )
        rows = cur.fetchall() or []

        cur.execute(
            """SELECT COUNT(*) AS total,
                      COUNT(*) FILTER (WHERE aur.status = 'active') AS active_cnt,
                      COUNT(*) FILTER (WHERE aur.status = 'disabled') AS disabled_cnt,
                      COUNT(*) FILTER (WHERE COALESCE(p.phone, '') = '' AND COALESCE(p.email, '') = '') AS sec_pending
               FROM admin_user_role aur
               LEFT JOIN user_profile p ON p.user_id = aur.user_id"""
        )
        summary = cur.fetchone() or {}

    items = []
    for r in rows:
        last_login = r.get("last_login_at")
        granted_at = r.get("granted_at")
        items.append(
            {
                "userId": r["user_id"],
                "userNo": r.get("user_no") or "",
                "displayName": r.get("display_name") or r.get("user_no") or "",
                "department": r.get("department") or "-",
                "roleCode": r.get("role_code") or "",
                "roleName": r.get("role_name") or r.get("role_code") or "",
                "dataScope": r.get("data_scope") or "all",
                "maskedPhone": _mask_phone(r.get("phone")) or "未绑定",
                "maskedEmail": _mask_email(r.get("email")) or "未绑定",
                "securityReady": bool((r.get("phone") or "").strip() or (r.get("email") or "").strip()),
                "activeSessions": int(r.get("active_sessions") or 0),
                "lastLoginAt": last_login.isoformat() if hasattr(last_login, "isoformat") else "",
                "status": r.get("status") or "active",
                "userStatus": r.get("user_status") or "active",
                "grantReason": r.get("grant_reason") or "",
                "grantedAt": granted_at.isoformat() if hasattr(granted_at, "isoformat") else "",
            }
        )

    return {
        "list": items,
        "total": len(items),
        "summary": {
            "total": int(summary.get("total") or 0),
            "active": int(summary.get("active_cnt") or 0),
            "disabled": int(summary.get("disabled_cnt") or 0),
            "securityPending": int(summary.get("sec_pending") or 0),
        },
    }


def get_administrator_detail(user_id: int) -> dict[str, Any]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT aur.user_id, u.user_no, u.status AS user_status, u.session_version,
                      (SELECT MAX(COALESCE(s.auth_time, s.issued_at, s.created_at))
                       FROM auth_session s WHERE s.user_id = aur.user_id) AS last_login_at,
                      p.display_name, p.phone, p.email,
                      aur.role_code, r.name AS role_name, r.permissions,
                      aur.department, aur.data_scope, aur.status, aur.grant_reason, aur.granted_at
               FROM admin_user_role aur
               JOIN app_user u ON u.id = aur.user_id
               LEFT JOIN user_profile p ON p.user_id = aur.user_id
               LEFT JOIN admin_role r ON r.code = aur.role_code
               WHERE aur.user_id = %s""",
            (user_id,),
        )
        r = cur.fetchone()
        if not r:
            raise not_found("管理员授权记录不存在")

        cur.execute(
            """SELECT sid, status, created_at,
                      COALESCE(updated_at, auth_time, issued_at, created_at) AS last_seen_at
               FROM auth_session
               WHERE user_id = %s
               ORDER BY created_at DESC
               LIMIT 10""",
            (user_id,),
        )
        sessions = [
            {
                "sid": str(s.get("sid") or "")[:12],
                "status": s.get("status"),
                "createdAt": s["created_at"].isoformat() if hasattr(s.get("created_at"), "isoformat") else "",
                "lastSeenAt": s["last_seen_at"].isoformat() if hasattr(s.get("last_seen_at"), "isoformat") else "",
            }
            for s in (cur.fetchall() or [])
        ]

    return {
        "userId": r["user_id"],
        "userNo": r.get("user_no") or "",
        "displayName": r.get("display_name") or r.get("user_no") or "",
        "department": r.get("department") or "-",
        "roleCode": r.get("role_code") or "",
        "roleName": r.get("role_name") or "",
        "permissions": _parse_perms(r.get("permissions")),
        "dataScope": r.get("data_scope") or "all",
        "maskedPhone": _mask_phone(r.get("phone")) or "未绑定",
        "maskedEmail": _mask_email(r.get("email")) or "未绑定",
        "status": r.get("status"),
        "userStatus": r.get("user_status"),
        "sessionVersion": int(r.get("session_version") or 1),
        "grantReason": r.get("grant_reason") or "",
        "grantedAt": r["granted_at"].isoformat() if hasattr(r.get("granted_at"), "isoformat") else "",
        "lastLoginAt": r["last_login_at"].isoformat() if hasattr(r.get("last_login_at"), "isoformat") else "",
        "sessions": sessions,
    }


_SCOPE_RANK = {"self": 1, "org": 2, "all": 3}


def grant_administrator(
    actor: dict,
    body: dict,
    request_id: str | None = None,
    request: Request | None = None,
) -> dict[str, Any]:
    raw_user = str(body.get("userNoOrId") or "").strip()
    role_code = str(body.get("roleCode") or "").strip().lower()
    department = str(body.get("department") or "").strip()[:64]
    data_scope = str(body.get("dataScope") or "all").strip()
    reason = str(body.get("reason") or "").strip()[:255]

    if not raw_user:
        raise bad_request("请填写目标用户编号或 ID")
    if data_scope not in ("all", "org", "self"):
        raise bad_request("数据范围必须为 all / org / self")
    if not reason:
        raise bad_request("请填写授权原因")

    with get_cursor(commit=True) as cur:
        _lock_super_admin_guard(cur)
        actor_ctx = _actor_ctx(cur, int(actor["userId"]))
        if role_code == "super_admin" and not actor_ctx.is_super_admin:
            raise forbidden("仅超级管理员可授予超级管理员角色")
        if not actor_ctx.is_super_admin and _SCOPE_RANK[data_scope] > _SCOPE_RANK.get(actor_ctx.data_scope, 1):
            raise forbidden("操作者不能授予超出自身数据范围的权限")

        cur.execute("SELECT code, permissions, status FROM admin_role WHERE code = %s", (role_code,))
        role_row = cur.fetchone()
        if not role_row or role_row["status"] != "active":
            raise bad_request("目标角色不存在或已停用")

        target_perms = set(_parse_perms(role_row.get("permissions")))
        if not actor_ctx.is_super_admin and not target_perms.issubset(actor_ctx.permissions):
            raise forbidden("操作者不能授予超出自身权限范围的角色")

        if raw_user.isdigit():
            cur.execute(
                "SELECT id, user_no, status, deleted_at FROM app_user WHERE id = %s FOR SHARE",
                (int(raw_user),),
            )
        else:
            cur.execute(
                "SELECT id, user_no, status, deleted_at FROM app_user WHERE user_no = %s FOR SHARE",
                (raw_user,),
            )
        target = cur.fetchone()
        if not target or target.get("deleted_at") is not None or target.get("status") != "active":
            raise not_found("未找到可授权的活跃账号")

        target_id = int(target["id"])
        if target_id == int(actor["userId"]) and not actor_ctx.is_super_admin:
            raise forbidden("禁止对自己执行管理员授权")

        cur.execute("SELECT role_code, status FROM admin_user_role WHERE user_id = %s FOR UPDATE", (target_id,))
        if cur.fetchone():
            raise conflict("该账号已有管理员授权记录，禁止覆盖授予，请使用编辑授权或重新启用流程")

        step_up_row = require_admin_step_up(
            cur,
            request,
            actor,
            purpose="admin_grant",
            target_resource=target_id,
            body=body,
            operation_context={
                "role": dict(role_row),
                "dataScope": data_scope,
                "department": department,
            },
        )

        cur.execute(
            """INSERT INTO admin_user_role
                   (user_id, role_code, department, data_scope, status, grant_reason, granted_by, authorization_version)
               VALUES (%s, %s, %s, %s, 'active', %s, %s, 1)""",
            (target_id, role_code, department, data_scope, reason, actor["userId"]),
        )
        cur.execute(
            "INSERT INTO user_role (user_id, role_code) VALUES (%s, 'admin') ON CONFLICT DO NOTHING",
            (target_id,),
        )
        auth_cache.invalidate_user(target_id)
        audit_record(
            "system.admin.grant",
            "app_user",
            resource_id=target_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={
                "targetUserNo": target["user_no"],
                "oldRole": None,
                "newRole": role_code,
                "oldDataScope": None,
                "newDataScope": data_scope,
                "reason": reason,
                "stepUpGrantId": step_up_row.get("id"),
            },
            request_id=request_id,
            cur=cur,
        )
    return get_administrator_detail(target_id)


def update_administrator(
    actor: dict,
    target_id: int,
    body: dict,
    request_id: str | None = None,
    request: Request | None = None,
) -> dict[str, Any]:
    with get_cursor(commit=True) as cur:
        _lock_super_admin_guard(cur)
        cur.execute("SELECT * FROM admin_user_role WHERE user_id = %s FOR UPDATE", (target_id,))
        existing = cur.fetchone()
        if not existing:
            raise not_found("管理员授权记录不存在")

        role_code = str(body.get("roleCode") or existing["role_code"]).strip().lower()
        department = str(body.get("department") if "department" in body else existing.get("department") or "").strip()[
            :64
        ]
        data_scope = str(body.get("dataScope") or existing.get("data_scope") or "all").strip()
        reason = str(body.get("reason") or "").strip()[:255]

        if data_scope not in ("all", "org", "self"):
            raise bad_request("数据范围必须为 all / org / self")

        actor_ctx = _actor_ctx(cur, int(actor["userId"]))
        if not actor_ctx.is_super_admin:
            if int(target_id) == int(actor["userId"]):
                raise forbidden("禁止修改自身管理员授权")
            if existing["role_code"] == "super_admin" or role_code == "super_admin":
                raise forbidden("仅超级管理员可变更超级管理员授权")
            if _SCOPE_RANK.get(str(existing.get("data_scope") or "all"), 3) > _SCOPE_RANK.get(actor_ctx.data_scope, 1):
                raise forbidden("操作者无权管理数据范围高于自身的管理员")
            if _SCOPE_RANK[data_scope] > _SCOPE_RANK.get(actor_ctx.data_scope, 1):
                raise forbidden("操作者不能扩大超出自身数据范围的权限")

        cur.execute("SELECT code, permissions, status FROM admin_role WHERE code = %s", (existing["role_code"],))
        old_role_row = cur.fetchone() or {}
        if not actor_ctx.is_super_admin and not set(_parse_perms(old_role_row.get("permissions"))).issubset(
            actor_ctx.permissions
        ):
            raise forbidden("操作者无权管理权限高于自身的管理员")

        if existing["role_code"] == "super_admin" and role_code != "super_admin":
            _assert_not_last_super_admin(cur, target_id)

        cur.execute("SELECT code, permissions, status FROM admin_role WHERE code = %s", (role_code,))
        role_row = cur.fetchone()
        if not role_row or role_row["status"] != "active":
            raise bad_request("目标角色不存在或已停用")
        if not actor_ctx.is_super_admin and not set(_parse_perms(role_row.get("permissions"))).issubset(
            actor_ctx.permissions
        ):
            raise forbidden("操作者不能授予超出自身权限范围的角色")

        step_up_row = require_admin_step_up(
            cur,
            request,
            actor,
            purpose="admin_update",
            target_resource=target_id,
            body=body,
            operation_context={
                "previousGrant": dict(existing),
                "role": dict(role_row),
                "dataScope": data_scope,
                "department": department,
            },
        )

        cur.execute(
            """UPDATE admin_user_role
               SET role_code = %s, department = %s, data_scope = %s,
                   grant_reason = COALESCE(NULLIF(%s, ''), grant_reason),
                   updated_at = NOW()
               WHERE user_id = %s""",
            (role_code, department, data_scope, reason, target_id),
        )
        _revoke_tokens_and_cache(cur, target_id)
        audit_record(
            "system.admin.update",
            "app_user",
            resource_id=target_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={
                "oldRole": existing["role_code"],
                "newRole": role_code,
                "oldDataScope": existing.get("data_scope"),
                "newDataScope": data_scope,
                "reason": reason,
                "stepUpGrantId": step_up_row.get("id"),
            },
            request_id=request_id,
            cur=cur,
        )
    return get_administrator_detail(target_id)


def disable_administrator(
    actor: dict,
    target_id: int,
    reason: str = "",
    request_id: str | None = None,
    request: Request | None = None,
    body: dict | None = None,
) -> dict[str, Any]:
    with get_cursor(commit=True) as cur:
        _lock_super_admin_guard(cur)
        cur.execute("SELECT * FROM admin_user_role WHERE user_id = %s FOR UPDATE", (target_id,))
        existing = cur.fetchone()
        if not existing:
            raise not_found("管理员授权记录不存在")

        actor_ctx = _actor_ctx(cur, int(actor["userId"]))
        if not actor_ctx.is_super_admin:
            if existing["role_code"] == "super_admin":
                raise forbidden("仅超级管理员可停用超级管理员")
            if _SCOPE_RANK.get(str(existing.get("data_scope") or "all"), 3) > _SCOPE_RANK.get(actor_ctx.data_scope, 1):
                raise forbidden("操作者无权停用数据范围高于自身的管理员")
            cur.execute("SELECT permissions FROM admin_role WHERE code = %s", (existing["role_code"],))
            r_row = cur.fetchone() or {}
            if not set(_parse_perms(r_row.get("permissions"))).issubset(actor_ctx.permissions):
                raise forbidden("操作者无权停用权限高于自身的管理员")

        if existing["role_code"] == "super_admin" and existing["status"] == "active":
            _assert_not_last_super_admin(cur, target_id)

        step_up_row = require_admin_step_up(
            cur,
            request,
            actor,
            purpose="admin_disable",
            target_resource=target_id,
            body=body,
            operation_context=dict(existing),
        )

        cur.execute(
            "UPDATE admin_user_role SET status = 'disabled', updated_at = NOW() WHERE user_id = %s", (target_id,)
        )
        cur.execute("DELETE FROM user_role WHERE user_id = %s AND role_code = 'admin'", (target_id,))
        _revoke_tokens_and_cache(cur, target_id)
        audit_record(
            "system.admin.disable",
            "app_user",
            resource_id=target_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={
                "oldRole": existing["role_code"],
                "reason": (reason or "管理员后台停用")[:200],
                "stepUpGrantId": step_up_row.get("id"),
            },
            request_id=request_id,
            cur=cur,
        )
    return {"userId": target_id, "status": "disabled"}


def enable_administrator(
    actor: dict,
    target_id: int,
    request_id: str | None = None,
    request: Request | None = None,
    body: dict | None = None,
) -> dict[str, Any]:
    with get_cursor(commit=True) as cur:
        _lock_super_admin_guard(cur)
        cur.execute("SELECT * FROM admin_user_role WHERE user_id = %s FOR UPDATE", (target_id,))
        existing = cur.fetchone()
        if not existing:
            raise not_found("管理员授权记录不存在")

        actor_ctx = _actor_ctx(cur, int(actor["userId"]))
        if not actor_ctx.is_super_admin:
            if existing["role_code"] == "super_admin":
                raise forbidden("仅超级管理员可重新启用超级管理员")
            if _SCOPE_RANK.get(str(existing.get("data_scope") or "all"), 3) > _SCOPE_RANK.get(actor_ctx.data_scope, 1):
                raise forbidden("操作者无权启用数据范围高于自身的管理员")
            cur.execute("SELECT permissions FROM admin_role WHERE code = %s", (existing["role_code"],))
            r_row = cur.fetchone() or {}
            if not set(_parse_perms(r_row.get("permissions"))).issubset(actor_ctx.permissions):
                raise forbidden("操作者无权启用权限高于自身的管理员")

        step_up_row = require_admin_step_up(
            cur,
            request,
            actor,
            purpose="admin_enable",
            target_resource=target_id,
            body=body,
            operation_context=dict(existing),
        )

        cur.execute(
            """UPDATE admin_user_role
               SET status = 'active',
                   authorization_version = COALESCE(authorization_version, 1) + 1,
                   updated_at = NOW()
               WHERE user_id = %s""",
            (target_id,),
        )
        cur.execute(
            "INSERT INTO user_role (user_id, role_code) VALUES (%s, 'admin') ON CONFLICT DO NOTHING", (target_id,)
        )
        auth_cache.invalidate_user(target_id)
        audit_record(
            "system.admin.enable",
            "app_user",
            resource_id=target_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"roleCode": existing["role_code"], "stepUpGrantId": step_up_row.get("id")},
            request_id=request_id,
            cur=cur,
        )
    return {"userId": target_id, "status": "active"}


def revoke_administrator_sessions(
    actor: dict,
    target_id: int,
    request_id: str | None = None,
    request: Request | None = None,
    body: dict | None = None,
) -> dict[str, Any]:
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT * FROM admin_user_role WHERE user_id = %s FOR UPDATE", (target_id,))
        existing = cur.fetchone()
        if not existing:
            raise not_found("管理员授权记录不存在")

        actor_ctx = _actor_ctx(cur, int(actor["userId"]))
        if not actor_ctx.is_super_admin and existing["role_code"] == "super_admin":
            raise forbidden("仅超级管理员可强制下线超级管理员会话")

        step_up_row = require_admin_step_up(
            cur,
            request,
            actor,
            purpose="admin_revoke_sessions",
            target_resource=target_id,
            body=body,
            operation_context=dict(existing),
        )
        _revoke_tokens_and_cache(cur, target_id)
        audit_record(
            "system.admin.session.revoke",
            "app_user",
            resource_id=target_id,
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"roleCode": existing["role_code"], "stepUpGrantId": step_up_row.get("id")},
            request_id=request_id,
            cur=cur,
        )
    return {"userId": target_id, "revoked": True}
