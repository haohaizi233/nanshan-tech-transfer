"""统一 Step-up 二次认证策略注册表（Phase P4-R2 Batch A）。

集中定义普通账号安全联系方式用途与管理端高危操作用途，避免策略字符串分散在多个文件。
本模块位于 `core/`，不依赖 `modules.*` 或 `routes.*`。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Literal

from config import settings
from core.errors import bad_request

StepUpPurpose = Literal[
    "bind_email",
    "rebind_email",
    "bind_phone",
    "rebind_phone",
    "admin_grant",
    "admin_update",
    "admin_disable",
    "admin_enable",
    "admin_revoke_sessions",
    "admin_role_update",
    "admin_config_publish",
    "admin_config_rollback",
    "admin_ai_strategy_publish",
    "admin_ai_strategy_rollback",
    "admin_ai_taxonomy_publish",
    "admin_ai_taxonomy_rollback",
    "admin_ai_runtime_publish",
    "admin_ai_runtime_rollback",
    "admin_ai_runtime_credential",
]

CONTACT_STEP_UP_PURPOSES: frozenset[str] = frozenset(
    {
        "bind_email",
        "rebind_email",
        "bind_phone",
        "rebind_phone",
    }
)

ADMIN_STEP_UP_PURPOSES: frozenset[str] = frozenset(
    {
        "admin_grant",
        "admin_update",
        "admin_disable",
        "admin_enable",
        "admin_revoke_sessions",
        "admin_role_update",
        "admin_config_publish",
        "admin_config_rollback",
        "admin_ai_strategy_publish",
        "admin_ai_strategy_rollback",
        "admin_ai_taxonomy_publish",
        "admin_ai_taxonomy_rollback",
        "admin_ai_runtime_publish",
        "admin_ai_runtime_rollback",
        "admin_ai_runtime_credential",
    }
)

ALL_STEP_UP_PURPOSES: frozenset[str] = CONTACT_STEP_UP_PURPOSES | ADMIN_STEP_UP_PURPOSES


@dataclass(frozen=True)
class SecurityOperationPolicy:
    purpose: str
    requires_step_up: bool
    requires_target_binding: bool
    allowed_methods: tuple[str, ...]
    max_auth_age_seconds: int
    required_permission: str | None = None
    requires_modern_sid: bool = True
    requires_request_digest: bool = False
    grant_ttl_seconds: int = settings.STEP_UP_GRANT_TTL_SECONDS
    single_use: bool = True
    audit_action: str = "user.step_up_verified"


SECURITY_OPERATION_POLICIES: dict[str, SecurityOperationPolicy] = {
    "bind_email": SecurityOperationPolicy(
        purpose="bind_email",
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_phone_otp", "recent_auth"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        requires_modern_sid=True,
    ),
    "rebind_email": SecurityOperationPolicy(
        purpose="rebind_email",
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_email_otp", "old_phone_otp", "recent_auth"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        requires_modern_sid=True,
    ),
    "bind_phone": SecurityOperationPolicy(
        purpose="bind_phone",
        requires_step_up=False,
        requires_target_binding=False,
        allowed_methods=("password", "old_email_otp", "recent_auth"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        requires_modern_sid=False,
    ),
    "rebind_phone": SecurityOperationPolicy(
        purpose="rebind_phone",
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_email_otp", "old_phone_otp", "recent_auth"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        requires_modern_sid=True,
    ),
    "password_recovery": SecurityOperationPolicy(
        purpose="password_recovery",
        requires_step_up=False,
        requires_target_binding=False,
        allowed_methods=(),
        max_auth_age_seconds=0,
        requires_modern_sid=False,
    ),
    "change_password": SecurityOperationPolicy(
        purpose="change_password",
        requires_step_up=True,
        requires_target_binding=False,
        allowed_methods=("password",),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        requires_modern_sid=True,
    ),
    "admin_grant": SecurityOperationPolicy(
        purpose="admin_grant",
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_email_otp", "old_phone_otp"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        required_permission="system.admin.grant",
        requires_modern_sid=True,
        requires_request_digest=True,
        audit_action="admin.step_up.grant",
    ),
    "admin_update": SecurityOperationPolicy(
        purpose="admin_update",
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_email_otp", "old_phone_otp"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        required_permission="system.admin.grant",
        requires_modern_sid=True,
        requires_request_digest=True,
        audit_action="admin.step_up.update",
    ),
    "admin_disable": SecurityOperationPolicy(
        purpose="admin_disable",
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_email_otp", "old_phone_otp"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        required_permission="system.admin.disable",
        requires_modern_sid=True,
        requires_request_digest=True,
        audit_action="admin.step_up.disable",
    ),
    "admin_enable": SecurityOperationPolicy(
        purpose="admin_enable",
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_email_otp", "old_phone_otp"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        required_permission="system.admin.disable",
        requires_modern_sid=True,
        requires_request_digest=True,
        audit_action="admin.step_up.enable",
    ),
    "admin_revoke_sessions": SecurityOperationPolicy(
        purpose="admin_revoke_sessions",
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_email_otp", "old_phone_otp"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        required_permission="system.admin.session.revoke",
        requires_modern_sid=True,
        requires_request_digest=True,
        audit_action="admin.step_up.revoke_sessions",
    ),
    "admin_role_update": SecurityOperationPolicy(
        purpose="admin_role_update",
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_email_otp", "old_phone_otp"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        required_permission="system.role.update",
        requires_modern_sid=True,
        requires_request_digest=True,
        audit_action="admin.step_up.role_update",
    ),
    "admin_config_publish": SecurityOperationPolicy(
        purpose="admin_config_publish",
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_email_otp", "old_phone_otp"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        required_permission="system.config.publish",
        requires_modern_sid=True,
        requires_request_digest=True,
        audit_action="admin.step_up.config_publish",
    ),
    "admin_config_rollback": SecurityOperationPolicy(
        purpose="admin_config_rollback",
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_email_otp", "old_phone_otp"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        required_permission="system.config.publish",
        requires_modern_sid=True,
        requires_request_digest=True,
        audit_action="admin.step_up.config_rollback",
    ),
    "admin_ai_strategy_publish": SecurityOperationPolicy(
        purpose="admin_ai_strategy_publish",
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_email_otp", "old_phone_otp"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        required_permission="ai.strategy.publish",
        requires_modern_sid=True,
        requires_request_digest=True,
        audit_action="admin.step_up.ai_strategy_publish",
    ),
    "admin_ai_strategy_rollback": SecurityOperationPolicy(
        purpose="admin_ai_strategy_rollback",
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_email_otp", "old_phone_otp"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        required_permission="ai.strategy.rollback",
        requires_modern_sid=True,
        requires_request_digest=True,
        audit_action="admin.step_up.ai_strategy_rollback",
    ),
    "admin_ai_taxonomy_publish": SecurityOperationPolicy(
        purpose="admin_ai_taxonomy_publish",
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_email_otp", "old_phone_otp"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        required_permission="ai.strategy.edit",
        requires_modern_sid=True,
        requires_request_digest=True,
        audit_action="admin.step_up.ai_taxonomy_publish",
    ),
    "admin_ai_taxonomy_rollback": SecurityOperationPolicy(
        purpose="admin_ai_taxonomy_rollback",
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_email_otp", "old_phone_otp"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        required_permission="ai.strategy.rollback",
        requires_modern_sid=True,
        requires_request_digest=True,
        audit_action="admin.step_up.ai_taxonomy_rollback",
    ),
}

for action, permission in {
    "publish": "ai.runtime.publish",
    "rollback": "ai.runtime.rollback",
    "credential": "ai.credential.manage",
}.items():
    purpose = f"admin_ai_runtime_{action}"
    SECURITY_OPERATION_POLICIES[purpose] = SecurityOperationPolicy(
        purpose=purpose,
        requires_step_up=True,
        requires_target_binding=True,
        allowed_methods=("password", "old_email_otp", "old_phone_otp"),
        max_auth_age_seconds=settings.STEP_UP_RECENT_AUTH_SECONDS,
        required_permission=permission,
        requires_request_digest=True,
        audit_action=f"admin.step_up.ai_runtime_{action}",
    )


def get_security_operation_policy(purpose: str) -> SecurityOperationPolicy:
    policy = SECURITY_OPERATION_POLICIES.get(purpose)
    if not policy:
        raise bad_request("不支持的安全操作策略")
    return policy


def compute_admin_request_digest(purpose: str, payload: dict[str, Any] | None) -> str | None:
    """为高危管理操作的关键业务参数生成确定性摘要，防止 Step-up Grant 签发后篡改参数。"""
    if not purpose.startswith("admin_") or not isinstance(payload, dict):
        return None
    relevant: dict[str, Any]
    if purpose in {"admin_grant", "admin_update"}:
        relevant = {
            "roleCode": str(payload.get("roleCode") or "").strip(),
            "dataScope": str(payload.get("dataScope") or "all").strip(),
        }
    elif purpose == "admin_role_update":
        perms = sorted(str(x).strip() for x in (payload.get("permissions") or []) if str(x).strip())
        relevant = {
            "permissions": perms,
            "dataScope": str(payload.get("dataScope") or "").strip(),
        }
    elif purpose in {"admin_ai_strategy_publish", "admin_ai_taxonomy_publish"}:
        relevant = {
            "expectedActiveVersion": str(payload.get("expectedActiveVersion") or "").strip(),
            "paramsHash": str(payload.get("paramsHash") or payload.get("contentHash") or "").strip(),
        }
    else:
        return None
    canonical = json.dumps(relevant, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(f"{purpose}:{canonical}".encode()).hexdigest()
