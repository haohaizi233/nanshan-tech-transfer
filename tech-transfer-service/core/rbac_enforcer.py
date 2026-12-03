"""全局 RBAC 权限执行层（Phase P4-R1）。

设计原则：
1. 唯一有效授权解析：先查 `admin_user_role JOIN admin_role`，若存在记录且已停用则立即拒绝，
   严禁通过旧 `user_role='admin'` 回退重新获得权限；仅无新授权记录的历史管理员走兼容路径。
2. 默认拒绝：全部 `/admin/*` 路由必须在 `ADMIN_ROUTE_PERMISSIONS` 显式声明所需权限，
   未声明路由默认拒绝（403）。
3. 数据范围来自真实关系：`data_scope == 'org'` 必须绑定 `organization_membership` 活跃机构，
   严禁将任意 `department` 文本当作机构授权。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from fastapi import Request

import db
from core.errors import TT_ADMIN_40301, BizError

SELF_PERMISSION = "__admin_self__"


@dataclass(frozen=True)
class AuthorizationContext:
    user_id: int
    role_code: str
    permissions: frozenset[str]
    data_scope: str
    organization_ids: tuple[int, ...]
    is_super_admin: bool
    authorization_version: int = 1


@dataclass(frozen=True)
class PermissionRule:
    permission: str
    resource_type: str
    data_scope_aware: bool = False
    step_up_purpose: str | None = None


def _parse_perms(raw: Any) -> frozenset[str]:
    if isinstance(raw, list | tuple | set | frozenset):
        return frozenset(str(x).strip() for x in raw if str(x).strip())
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                return frozenset(str(x).strip() for x in data if str(x).strip())
        except Exception:
            return frozenset()
    return frozenset()


def resolve_authorization_context(user_id: int, cur: Any = None) -> AuthorizationContext | None:
    """实时解析当前用户的有效后台授权上下文，不信任 JWT 角色快照。"""

    def _query(c: Any) -> AuthorizationContext | None:
        c.execute(
            """SELECT m.org_id
               FROM organization_membership m
               JOIN institution i ON i.id = m.org_id AND i.status = 'active'
               WHERE m.user_id = %s AND m.role = 'admin' AND m.status = 'active'
               ORDER BY m.org_id""",
            (user_id,),
        )
        org_ids = tuple(int(r["org_id"]) for r in (c.fetchall() or []))

        c.execute(
            """SELECT aur.role_code, aur.data_scope, aur.status AS aur_status,
                      aur.authorization_version,
                      r.permissions, r.status AS role_status
               FROM admin_user_role aur
               JOIN admin_role r ON r.code = aur.role_code
               WHERE aur.user_id = %s""",
            (user_id,),
        )
        row = c.fetchone()
        if row is not None:
            if row.get("aur_status") != "active" or row.get("role_status") != "active":
                return None
            role_code = str(row["role_code"])
            perms = _parse_perms(row.get("permissions"))
            is_super = role_code == "super_admin" or "*" in perms
            return AuthorizationContext(
                user_id=int(user_id),
                role_code=role_code,
                permissions=perms,
                data_scope=str(row.get("data_scope") or "all"),
                organization_ids=org_ids,
                is_super_admin=is_super,
                authorization_version=int(row.get("authorization_version") or 1),
            )

        # 仅无 admin_user_role 记录的历史管理员允许走 user_role='admin' 兼容路径
        c.execute("SELECT 1 FROM user_role WHERE user_id = %s AND role_code = 'admin'", (user_id,))
        if c.fetchone():
            return AuthorizationContext(
                user_id=int(user_id),
                role_code="super_admin",
                permissions=frozenset({"*"}),
                data_scope="all",
                organization_ids=org_ids,
                is_super_admin=True,
                authorization_version=1,
            )
        return None

    if cur is not None:
        return _query(cur)
    with db.get_cursor() as db_cur:
        return _query(db_cur)


def has_permission(ctx: AuthorizationContext | None, permission: str) -> bool:
    if ctx is None:
        return False
    if permission == SELF_PERMISSION:
        return True
    if ctx.is_super_admin or "*" in ctx.permissions:
        return True
    return permission in ctx.permissions


def _r(perm: str, res: str, *, scope: bool = False, step_up: str | None = None) -> PermissionRule:
    return PermissionRule(permission=perm, resource_type=res, data_scope_aware=scope, step_up_purpose=step_up)


P = "/api/tech-transfer/v1"

# 全量后台路由权限清单（机器可验证，未声明路由默认拒绝）
ADMIN_ROUTE_PERMISSIONS: dict[tuple[str, str], PermissionRule] = {
    # ── 当前管理员有效权限自查询 ──
    ("GET", f"{P}/admin/me/permissions"): _r(SELF_PERMISSION, "admin_self"),
    # ── 数据概览 & 通知 ──
    ("GET", f"{P}/admin/dashboard/summary"): _r("business.read", "dashboard"),
    ("GET", f"{P}/admin/dashboard/todos"): _r("business.read", "dashboard"),
    ("GET", f"{P}/admin/dashboard/trend"): _r("business.read", "dashboard"),
    ("GET", f"{P}/admin/analytics/metrics"): _r("business.read", "analytics"),
    ("GET", f"{P}/admin/notifications/summary"): _r("business.read", "notification", scope=True),
    # ── 成果管理 & 导入 ──
    ("GET", f"{P}/admin/achievement-imports"): _r("business.read", "achievement_import"),
    ("POST", f"{P}/admin/achievement-imports"): _r("business.write", "achievement_import"),
    ("POST", f"{P}/admin/achievement-imports/clear"): _r("business.write", "achievement_import"),
    ("GET", f"{P}/admin/achievement-imports/{{batch_id}}"): _r("business.read", "achievement_import"),
    ("POST", f"{P}/admin/achievement-imports/{{batch_id}}/items/{{item_id}}/confirm"): _r(
        "business.write", "achievement_import"
    ),
    ("POST", f"{P}/admin/achievement-imports/{{batch_id}}/items/{{item_id}}/publish"): _r(
        "business.review", "achievement_import"
    ),
    ("GET", f"{P}/admin/achievements"): _r("business.read", "achievement", scope=True),
    ("POST", f"{P}/admin/achievements"): _r("business.write", "achievement", scope=True),
    ("GET", f"{P}/admin/achievements/review-queue"): _r("business.review", "achievement"),
    ("GET", f"{P}/admin/achievements/{{ach_id}}"): _r("business.read", "achievement", scope=True),
    ("PATCH", f"{P}/admin/achievements/{{ach_id}}"): _r("business.write", "achievement", scope=True),
    ("POST", f"{P}/admin/achievements/{{ach_id}}/claim-organization"): _r("business.write", "achievement", scope=True),
    ("POST", f"{P}/admin/achievements/{{ach_id}}/submit"): _r("business.write", "achievement", scope=True),
    ("POST", f"{P}/admin/achievements/{{ach_id}}/approve"): _r("business.review", "achievement"),
    ("POST", f"{P}/admin/achievements/{{ach_id}}/reject"): _r("business.review", "achievement"),
    ("POST", f"{P}/admin/achievements/{{ach_id}}/offline"): _r("business.write", "achievement", scope=True),
    ("DELETE", f"{P}/admin/achievements/{{ach_id}}"): _r("business.write", "achievement", scope=True),
    # ── 需求管理 ──
    ("GET", f"{P}/admin/demand-categories"): _r("business.read", "demand", scope=True),
    ("GET", f"{P}/admin/content-organizations"): _r("business.read", "institution", scope=True),
    ("GET", f"{P}/admin/demands"): _r("business.read", "demand", scope=True),
    ("POST", f"{P}/admin/demands"): _r("business.write", "demand", scope=True),
    ("GET", f"{P}/admin/demands/review-queue"): _r("business.review", "demand"),
    ("GET", f"{P}/admin/demands/{{demand_id}}"): _r("business.read", "demand", scope=True),
    ("PATCH", f"{P}/admin/demands/{{demand_id}}"): _r("business.write", "demand", scope=True),
    ("POST", f"{P}/admin/demands/{{demand_id}}/claim-organization"): _r("business.write", "demand", scope=True),
    ("POST", f"{P}/admin/demands/{{demand_id}}/submit"): _r("business.write", "demand", scope=True),
    ("POST", f"{P}/admin/demands/{{demand_id}}/approve"): _r("business.review", "demand"),
    ("POST", f"{P}/admin/demands/{{demand_id}}/reject"): _r("business.review", "demand"),
    ("POST", f"{P}/admin/demands/{{demand_id}}/close"): _r("business.write", "demand", scope=True),
    ("DELETE", f"{P}/admin/demands/{{demand_id}}"): _r("business.write", "demand", scope=True),
    # ── 合作对接 ──
    ("GET", f"{P}/admin/cooperations"): _r("business.read", "cooperation", scope=True),
    ("GET", f"{P}/admin/cooperations/{{intent_id}}"): _r("business.read", "cooperation", scope=True),
    ("POST", f"{P}/admin/cooperations/{{intent_id}}/accept"): _r("business.write", "cooperation", scope=True),
    ("POST", f"{P}/admin/cooperations/{{intent_id}}/reject"): _r("business.write", "cooperation", scope=True),
    ("POST", f"{P}/admin/cooperations/{{intent_id}}/assist-status"): _r("business.write", "cooperation", scope=True),
    ("POST", f"{P}/admin/cooperations/{{intent_id}}/assist-transition"): _r(
        "business.write", "cooperation", scope=True
    ),
    # ── 机构、资本、用户与认证审核 ──
    ("GET", f"{P}/admin/institution-registrations"): _r("business.review", "institution_registration"),
    ("POST", f"{P}/admin/institution-registrations/{{institution_id}}/approve"): _r(
        "business.review", "institution_registration"
    ),
    ("POST", f"{P}/admin/institution-registrations/{{institution_id}}/reject"): _r(
        "business.review", "institution_registration"
    ),
    ("GET", f"{P}/admin/institutions"): _r("business.read", "institution"),
    ("POST", f"{P}/admin/institutions"): _r("business.write", "institution"),
    ("POST", f"{P}/admin/institutions/import"): _r("business.write", "institution"),
    ("GET", f"{P}/admin/institutions/{{institution_id}}"): _r("business.read", "institution"),
    ("PATCH", f"{P}/admin/institutions/{{institution_id}}"): _r("business.write", "institution"),
    ("DELETE", f"{P}/admin/institutions/{{institution_id}}"): _r("business.write", "institution"),
    ("POST", f"{P}/admin/institutions/{{institution_id}}/online"): _r("business.write", "institution"),
    ("POST", f"{P}/admin/institutions/{{institution_id}}/offline"): _r("business.write", "institution"),
    ("GET", f"{P}/admin/users"): _r("business.read", "app_user"),
    ("GET", f"{P}/admin/users/{{user_id}}"): _r("business.read", "app_user"),
    ("GET", f"{P}/admin/certification-applications"): _r("business.review", "certification"),
    ("GET", f"{P}/admin/organization-admin-applications"): _r("business.review", "org_admin_application"),
    ("POST", f"{P}/admin/organization-admin-applications/{{application_id}}/approve"): _r(
        "business.review", "org_admin_application"
    ),
    ("POST", f"{P}/admin/organization-admin-applications/{{application_id}}/reject"): _r(
        "business.review", "org_admin_application"
    ),
    ("GET", f"{P}/admin/organization-applications"): _r("business.review", "org_application"),
    ("POST", f"{P}/admin/organization-applications/{{application_id}}/approve"): _r(
        "business.review", "org_application"
    ),
    ("POST", f"{P}/admin/organization-applications/{{application_id}}/reject"): _r(
        "business.review", "org_application"
    ),
    ("GET", f"{P}/admin/organization-membership-applications"): _r("business.review", "org_membership_application"),
    ("POST", f"{P}/admin/organization-membership-applications/{{application_id}}/approve"): _r(
        "business.review", "org_membership_application"
    ),
    ("POST", f"{P}/admin/organization-membership-applications/{{application_id}}/reject"): _r(
        "business.review", "org_membership_application"
    ),
    ("POST", f"{P}/admin/organization-memberships/{{membership_id}}/grant-admin"): _r(
        "business.review", "org_membership"
    ),
    ("POST", f"{P}/admin/organization-memberships/{{membership_id}}/revoke-admin"): _r(
        "business.review", "org_membership"
    ),
    # ── 内容生态治理 & 审计日志 ──
    ("GET", f"{P}/admin/audit-logs"): _r("audit.read", "audit_log"),
    ("GET", f"{P}/admin/moderation/summary"): _r("content.read", "content_moderation"),
    ("GET", f"{P}/admin/moderation/records"): _r("content.read", "content_moderation"),
    ("POST", f"{P}/admin/moderation/check"): _r("content.read", "content_moderation"),
    ("GET", f"{P}/admin/moderation/sensitive-words"): _r("content.read", "sensitive_word"),
    ("POST", f"{P}/admin/moderation/sensitive-words"): _r("content.write", "sensitive_word"),
    ("PATCH", f"{P}/admin/moderation/sensitive-words/{{word_id}}"): _r("content.write", "sensitive_word"),
    ("DELETE", f"{P}/admin/moderation/sensitive-words/{{word_id}}"): _r("content.write", "sensitive_word"),
    ("GET", f"{P}/admin/reports"): _r("content.read", "content_report"),
    ("POST", f"{P}/admin/reports/{{report_id}}/handle"): _r("content.review", "content_report"),
    # ── 系统管理中心 ──
    ("GET", f"{P}/admin/system/overview"): _r("system.overview.read", "system_overview"),
    ("GET", f"{P}/admin/system/services"): _r("system.overview.read", "system_service"),
    ("GET", f"{P}/admin/system/services/{{service_id}}"): _r("system.overview.read", "system_service"),
    ("GET", f"{P}/admin/system/versions"): _r("system.version.read", "system_version"),
    ("GET", f"{P}/admin/system/migrations"): _r("system.version.read", "system_migration"),
    ("GET", f"{P}/admin/system/permissions"): _r("system.role.read", "admin_permission"),
    ("GET", f"{P}/admin/system/roles"): _r("system.role.read", "admin_role"),
    ("POST", f"{P}/admin/system/roles"): _r("system.role.create", "admin_role"),
    ("PATCH", f"{P}/admin/system/roles/{{role_code}}"): _r(
        "system.role.update", "admin_role", step_up="admin_role_update"
    ),
    ("GET", f"{P}/admin/system/administrators"): _r("system.admin.read", "admin_user"),
    ("POST", f"{P}/admin/system/administrators"): _r("system.admin.grant", "admin_user", step_up="admin_grant"),
    ("GET", f"{P}/admin/system/administrators/{{user_id}}"): _r("system.admin.read", "admin_user"),
    ("PATCH", f"{P}/admin/system/administrators/{{user_id}}"): _r(
        "system.admin.grant", "admin_user", step_up="admin_update"
    ),
    ("POST", f"{P}/admin/system/administrators/{{user_id}}/disable"): _r(
        "system.admin.disable", "admin_user", step_up="admin_disable"
    ),
    ("POST", f"{P}/admin/system/administrators/{{user_id}}/enable"): _r(
        "system.admin.disable", "admin_user", step_up="admin_enable"
    ),
    ("POST", f"{P}/admin/system/administrators/{{user_id}}/revoke-sessions"): _r(
        "system.admin.session.revoke", "admin_user", step_up="admin_revoke_sessions"
    ),
    ("GET", f"{P}/admin/system/config"): _r("system.config.read", "platform_config"),
    ("POST", f"{P}/admin/system/config/drafts"): _r("system.config.edit", "platform_config"),
    ("PATCH", f"{P}/admin/system/config/drafts/{{draft_id}}"): _r("system.config.edit", "platform_config"),
    ("POST", f"{P}/admin/system/config/drafts/{{draft_id}}/publish"): _r(
        "system.config.publish", "platform_config", step_up="admin_config_publish"
    ),
    ("POST", f"{P}/admin/system/config/versions/{{version_id}}/rollback"): _r(
        "system.config.publish", "platform_config", step_up="admin_config_rollback"
    ),
    ("GET", f"{P}/admin/system/integrations"): _r("system.integration.read", "integration"),
    ("POST", f"{P}/admin/system/integrations/{{integration_id}}/check"): _r("system.integration.test", "integration"),
    ("GET", f"{P}/admin/system/maintenance"): _r("system.config.read", "maintenance_notice"),
    ("POST", f"{P}/admin/system/maintenance"): _r("system.config.edit", "maintenance_notice"),
    ("PATCH", f"{P}/admin/system/maintenance/{{notice_id}}"): _r("system.config.edit", "maintenance_notice"),
    # ── AI 推荐运营中心 ──
    ("GET", f"{P}/admin/ai/overview"): _r("ai.overview.read", "ai_overview"),
    ("GET", f"{P}/admin/ai/funnel"): _r("ai.overview.read", "ai_funnel"),
    ("GET", f"{P}/admin/ai/usage"): _r("ai.model.monitor", "ai_usage"),
    ("GET", f"{P}/admin/ai/recommendations"): _r("ai.recommendation.read", "ai_recommendation"),
    ("GET", f"{P}/admin/ai/recommendations/{{turn_id}}"): _r("ai.recommendation.detail", "ai_recommendation"),
    ("GET", f"{P}/admin/ai/strategies"): _r("ai.strategy.read", "ai_strategy"),
    ("POST", f"{P}/admin/ai/strategies"): _r("ai.strategy.edit", "ai_strategy"),
    ("PATCH", f"{P}/admin/ai/strategies/{{strategy_id}}"): _r("ai.strategy.edit", "ai_strategy"),
    ("POST", f"{P}/admin/ai/strategies/{{strategy_id}}/validate"): _r("ai.strategy.edit", "ai_strategy"),
    ("POST", f"{P}/admin/ai/strategies/{{strategy_id}}/publish"): _r(
        "ai.strategy.publish", "ai_strategy", step_up="admin_ai_strategy_publish"
    ),
    ("POST", f"{P}/admin/ai/strategies/{{strategy_id}}/rollback"): _r(
        "ai.strategy.rollback", "ai_strategy", step_up="admin_ai_strategy_rollback"
    ),
    ("GET", f"{P}/admin/ai/taxonomy"): _r("ai.strategy.read", "ai_taxonomy"),
    ("POST", f"{P}/admin/ai/taxonomy"): _r("ai.strategy.edit", "ai_taxonomy"),
    ("PATCH", f"{P}/admin/ai/taxonomy/{{term_id}}"): _r("ai.strategy.edit", "ai_taxonomy"),
    ("DELETE", f"{P}/admin/ai/taxonomy/{{term_id}}"): _r("ai.strategy.edit", "ai_taxonomy"),
    ("POST", f"{P}/admin/ai/taxonomy/test"): _r("ai.strategy.read", "ai_taxonomy"),
    ("POST", f"{P}/admin/ai/taxonomy/publish"): _r(
        "ai.strategy.edit", "ai_taxonomy", step_up="admin_ai_taxonomy_publish"
    ),
    ("GET", f"{P}/admin/ai/taxonomy/versions"): _r("ai.strategy.read", "ai_taxonomy"),
    ("GET", f"{P}/admin/ai/taxonomy/diff"): _r("ai.strategy.read", "ai_taxonomy"),
    ("POST", f"{P}/admin/ai/taxonomy/versions/{{version_id}}/rollback"): _r(
        "ai.strategy.rollback", "ai_taxonomy", step_up="admin_ai_taxonomy_rollback"
    ),
    ("GET", f"{P}/admin/ai/lab/runs"): _r("ai.lab.execute", "ai_lab"),
    ("POST", f"{P}/admin/ai/lab/runs"): _r("ai.lab.execute", "ai_lab"),
    ("POST", f"{P}/admin/ai/lab/comparisons"): _r("ai.lab.execute", "ai_lab"),
    ("GET", f"{P}/admin/ai/feedback"): _r("ai.feedback.read", "ai_feedback"),
    ("POST", f"{P}/admin/ai/feedback/{{fb_id}}/handle"): _r("ai.feedback.handle", "ai_feedback"),
    ("POST", f"{P}/admin/ai/feedback/{{fb_id}}/create-sample"): _r("ai.feedback.handle", "ai_eval_sample"),
    ("GET", f"{P}/admin/ai/samples"): _r("ai.evaluation.execute", "ai_eval_sample"),
}


def enforce_route_permission(ctx: AuthorizationContext | None, method: str, path_template: str) -> PermissionRule:
    """按路由模板强制执行操作权限与数据范围校验（默认拒绝）。"""
    if ctx is None:
        code, message, status = TT_ADMIN_40301
        raise BizError(code, message, status)

    rule = ADMIN_ROUTE_PERMISSIONS.get((method.upper(), path_template))
    if rule is None:
        code, _msg, status = TT_ADMIN_40301
        raise BizError(code, "该管理接口未声明权限规则，已默认拒绝", status)

    if not has_permission(ctx, rule.permission):
        code, _msg, status = TT_ADMIN_40301
        raise BizError(code, f"缺少所需操作权限: {rule.permission}", status)

    if rule.data_scope_aware and ctx.data_scope == "org" and not ctx.is_super_admin and not ctx.organization_ids:
        code, _msg, status = TT_ADMIN_40301
        raise BizError(code, "当前机构范围授权无效：未绑定活跃机构管理员身份", status)

    if (
        not rule.data_scope_aware
        and rule.permission != SELF_PERMISSION
        and rule.permission.startswith(("system.", "ai.", "audit.", "content."))
        and not ctx.is_super_admin
        and ctx.data_scope != "all"
    ):
        code, _msg, status = TT_ADMIN_40301
        raise BizError(code, "该平台运营模块仅限平台全量范围管理员访问", status)

    return rule


def require_permission(permission: str):
    """FastAPI 依赖工厂：校验当前请求拥有指定 RBAC 操作权限。"""
    from core.middleware import admin_identity

    def _dep(request: Request) -> dict[str, Any]:
        actor = admin_identity(request)
        if not actor.get("isSuperAdmin") and "*" not in (actor.get("permissions") or []):
            if permission not in (actor.get("permissions") or []):
                code, _msg, status = TT_ADMIN_40301
                raise BizError(code, f"缺少所需操作权限: {permission}", status)
        return actor

    return _dep
