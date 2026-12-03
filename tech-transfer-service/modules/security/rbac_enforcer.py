"""向后兼容导出层：真实实现位于 `core.rbac_enforcer`。"""

from core.rbac_enforcer import (
    ADMIN_ROUTE_PERMISSIONS,
    SELF_PERMISSION,
    AuthorizationContext,
    PermissionRule,
    _parse_perms,
    enforce_route_permission,
    has_permission,
    require_permission,
    resolve_authorization_context,
)

__all__ = [
    "ADMIN_ROUTE_PERMISSIONS",
    "SELF_PERMISSION",
    "AuthorizationContext",
    "PermissionRule",
    "_parse_perms",
    "enforce_route_permission",
    "has_permission",
    "require_permission",
    "resolve_authorization_context",
]
