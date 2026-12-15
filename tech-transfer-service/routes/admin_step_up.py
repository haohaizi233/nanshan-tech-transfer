"""Resolve admin operation previews using the same service paths as writes."""

from typing import Any

from core.errors import bad_request, conflict, forbidden
from core.rbac_enforcer import has_permission, resolve_authorization_context
from core.step_up_policy import ADMIN_STEP_UP_PURPOSES, get_security_operation_policy
from modules.recommendation_ops import ops_service
from modules.security.step_up import preview_admin_step_up
from modules.system_management import config_service, rbac


def resolve_admin_operation(user: dict, purpose: str, target: str | None, body: dict[str, Any] | None):
    if purpose not in ADMIN_STEP_UP_PURPOSES:
        raise bad_request("该用途不支持后台操作预确认")
    policy = get_security_operation_policy(purpose)
    context = resolve_authorization_context(int(user["userId"]))
    if context is None or context.data_scope != "all" or not has_permission(context, policy.required_permission or ""):
        raise forbidden("当前账号缺少执行该管理操作的权限")
    if body is None:
        raise bad_request("请先预确认当前管理操作")
    target = (target or "").strip()
    if not target:
        raise bad_request("请选择操作目标")

    def prepare():
        if purpose.startswith("admin_ai_runtime_"):
            from modules.ai_runtime.admin import resolve_preview
            from modules.ai_runtime.security import RuntimeFailure

            try:
                return resolve_preview(user, purpose, target, body)
            except RuntimeFailure as exc:
                raise bad_request("无法确认当前模型配置操作", {"category": exc.category}) from None
        reason = str(body.get("reason") or "")
        if purpose == "admin_grant":
            return rbac.grant_administrator(user, {**body, "userNoOrId": target})
        if purpose == "admin_role_update":
            return rbac.update_role(user, target, body)
        if purpose == "admin_ai_taxonomy_publish":
            if target != "taxonomy":
                raise bad_request("词库发布目标无效")
            return ops_service.publish_taxonomy_version(
                user, reason, expected_active_version=body.get("expectedActiveVersion"), body=body
            )
        if not target.isascii() or not target.isdecimal() or len(target) > 19 or not 0 < int(target) < 2**63:
            raise bad_request("操作目标 ID 无效")
        target_id = int(target)
        match purpose:
            case "admin_update":
                return rbac.update_administrator(user, target_id, body)
            case "admin_disable":
                return rbac.disable_administrator(user, target_id, reason, body=body)
            case "admin_enable":
                return rbac.enable_administrator(user, target_id, body=body)
            case "admin_revoke_sessions":
                return rbac.revoke_administrator_sessions(user, target_id, body=body)
            case "admin_config_publish":
                return config_service.publish_config_draft(user, target_id, body)
            case "admin_config_rollback":
                return config_service.rollback_config_version(user, target_id, reason, body=body)
            case "admin_ai_strategy_publish":
                return ops_service.publish_strategy(user, target_id, reason, body=body)
            case "admin_ai_strategy_rollback":
                return ops_service.rollback_strategy(user, target_id, reason, body=body)
            case "admin_ai_taxonomy_rollback":
                return ops_service.rollback_taxonomy_version(user, target_id, reason, body=body)
            case _:
                raise bad_request("不支持的后台操作")

    preview = preview_admin_step_up(purpose, prepare)
    for key in ("paramsHash", "contentHash"):
        if key in body and body[key] != preview["context"].get(key):
            raise conflict("当前草稿内容已变更，请刷新后重试")
    return preview
