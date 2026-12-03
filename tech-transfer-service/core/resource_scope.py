"""统一资源级 RBAC 数据范围执行组件（Phase P4-R2 Batch B）。

三层校验模型：
1. 身份有效（JWT + Session Guard）
2. 操作权限（`ADMIN_ROUTE_PERMISSIONS` + `has_permission`）
3. 资源数据范围（本模块：`all` / `org` / `self`）

本模块位于 `core/`，不依赖 `modules.*` 或 `routes.*`。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.errors import TT_ADMIN_40301, BizError


@dataclass(frozen=True)
class ResourceScope:
    user_id: int
    data_scope: str
    organization_ids: tuple[int, ...]
    is_platform_wide: bool
    role_code: str = ""


def resolve_resource_scope(actor: dict[str, Any] | None) -> ResourceScope:
    """从 `admin_identity` 或 `backend_identity` 解析统一资源数据范围。"""
    if not isinstance(actor, dict):
        return ResourceScope(user_id=0, data_scope="self", organization_ids=(), is_platform_wide=False)

    uid = int(actor.get("userId") or 0)
    data_scope = str(actor.get("dataScope") or "").strip()

    raw_orgs = actor.get("organizationIds") or actor.get("orgIds") or actor.get("organizationAdminOrgIds") or []
    org_ids = tuple(int(x) for x in raw_orgs if x is not None)
    if not org_ids and actor.get("orgId") is not None:
        org_ids = (int(actor["orgId"]),)

    if not data_scope:
        if actor.get("isSuperAdmin") or actor.get("isPlatformAdmin") is True:
            data_scope = "all"
        elif org_ids:
            data_scope = "org"

    if data_scope == "all":
        return ResourceScope(
            user_id=uid,
            data_scope="all",
            organization_ids=org_ids,
            is_platform_wide=True,
            role_code=str(actor.get("roleCode") or ""),
        )

    if data_scope == "org":
        return ResourceScope(
            user_id=uid,
            data_scope="org",
            organization_ids=org_ids,
            is_platform_wide=False,
            role_code=str(actor.get("roleCode") or ""),
        )

    return ResourceScope(
        user_id=uid,
        data_scope="self",
        organization_ids=(),
        is_platform_wide=False,
        role_code=str(actor.get("roleCode") or ""),
    )


def build_scope_filter(
    scope: ResourceScope, org_column: str = "org_id", *, owner_column: str | None = None
) -> tuple[str, list[Any]]:
    """生成 SQL WHERE 子句片段与参数，确保在数据库查询阶段即完成数据范围隔离。"""
    if scope.is_platform_wide:
        return "1=1", []
    if scope.data_scope == "org":
        if not scope.organization_ids:
            return "1=0", []
        placeholders = ",".join(["%s"] * len(scope.organization_ids))
        return f"{org_column} IN ({placeholders})", list(scope.organization_ids)
    if owner_column:
        return f"{owner_column} = %s", [scope.user_id]
    return "1=0", []


def assert_target_organization_access(
    scope: ResourceScope,
    target_org_id: Any,
    *,
    resource_label: str = "资源",
) -> None:
    """校验管理员是否有权访问/操作指定机构归属的资源。"""
    if scope.is_platform_wide:
        return
    if scope.data_scope != "org" or not scope.organization_ids:
        code, _msg, status = TT_ADMIN_40301
        raise BizError(code, f"当前授权范围无权访问{resource_label}", status)
    if target_org_id is None or int(target_org_id) not in scope.organization_ids:
        code, _msg, status = TT_ADMIN_40301
        raise BizError(code, f"无权操作其他机构的{resource_label}", status)


def assert_resource_access(
    scope: ResourceScope,
    resource_row: dict[str, Any] | None,
    *,
    org_key: str = "org_id",
    owner_key: str = "owner_user_id",
    resource_label: str = "资源",
) -> None:
    """校验资源行是否落在管理员当前数据范围之内。"""
    if scope.is_platform_wide:
        return
    if not resource_row:
        code, _msg, status = TT_ADMIN_40301
        raise BizError(code, f"{resource_label}不存在或无权访问", status)
    if scope.data_scope == "org":
        assert_target_organization_access(scope, resource_row.get(org_key), resource_label=resource_label)
        return
    if resource_row.get(owner_key) is None or int(resource_row[owner_key]) != scope.user_id:
        code, _msg, status = TT_ADMIN_40301
        raise BizError(code, f"仅可操作本人名下的{resource_label}", status)


def assert_platform_scope(actor: dict[str, Any] | None, *, module_label: str = "该平台管理模块") -> ResourceScope:
    """对于纯平台级运营模块，显式拒绝仅机构/个人范围管理员越权访问。"""
    scope = resolve_resource_scope(actor)
    if not scope.is_platform_wide:
        code, _msg, status = TT_ADMIN_40301
        raise BizError(code, f"{module_label}仅限平台全量范围管理员操作", status)
    return scope
