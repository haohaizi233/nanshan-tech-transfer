"""系统管理中心路由（Phase P4 Batch A + B + D）。"""

from fastapi import APIRouter, Depends, Request

from core.middleware import admin_identity, json_body
from core.response import get_request_id, success
from modules.system_management.config_service import (
    check_integration,
    create_config_draft,
    create_maintenance_notice,
    get_platform_config_state,
    get_public_platform_config,
    list_integrations,
    list_maintenance_notices,
    publish_config_draft,
    rollback_config_version,
    update_config_draft,
    update_maintenance_notice,
)
from modules.system_management.rbac import (
    create_role,
    disable_administrator,
    enable_administrator,
    get_administrator_detail,
    grant_administrator,
    list_administrators,
    list_permissions,
    list_roles,
    revoke_administrator_sessions,
    update_administrator,
    update_role,
)
from modules.system_management.service import (
    get_system_overview,
    get_system_service_detail,
    get_system_versions,
    list_system_migrations,
    list_system_services,
)

router = APIRouter(prefix="/api/tech-transfer/v1")


# ── 系统概况 & 版本迁移（Batch A）────────────────────────────


@router.get("/admin/me/permissions", tags=["admin-system"])
def admin_me_permissions(admin: dict = Depends(admin_identity)):
    return success(
        {
            "userId": admin["userId"],
            "userNo": admin.get("userNo", ""),
            "roleCode": admin.get("roleCode", "super_admin"),
            "permissions": admin.get("permissions", ["*"]),
            "dataScope": admin.get("dataScope", "all"),
            "isSuperAdmin": bool(admin.get("isSuperAdmin", False)),
            "authorizationVersion": int(admin.get("authorizationVersion", 1)),
            "organizationIds": admin.get("organizationIds", []),
        }
    )


@router.get("/admin/system/overview", tags=["admin-system"])
def admin_system_overview(forceRefresh: bool = False, admin: dict = Depends(admin_identity)):
    return success(get_system_overview(force_refresh=forceRefresh))


@router.get("/admin/system/services", tags=["admin-system"])
def admin_system_services(admin: dict = Depends(admin_identity)):
    return success(list_system_services())


@router.get("/admin/system/services/{service_id}", tags=["admin-system"])
def admin_system_service_detail(service_id: str, admin: dict = Depends(admin_identity)):
    return success(get_system_service_detail(service_id))


@router.get("/admin/system/versions", tags=["admin-system"])
def admin_system_versions(admin: dict = Depends(admin_identity)):
    return success(get_system_versions())


@router.get("/admin/system/migrations", tags=["admin-system"])
def admin_system_migrations(admin: dict = Depends(admin_identity)):
    return success(list_system_migrations())


# ── 管理员与 RBAC 权限（Batch B）──────────────────────────────


@router.get("/admin/system/permissions", tags=["admin-system"])
def admin_system_permissions(admin: dict = Depends(admin_identity)):
    return success(list_permissions())


@router.get("/admin/system/roles", tags=["admin-system"])
def admin_system_roles_list(admin: dict = Depends(admin_identity)):
    return success(list_roles())


@router.post("/admin/system/roles", status_code=201, tags=["admin-system"])
def admin_system_roles_create(body: dict = Depends(json_body), admin: dict = Depends(admin_identity)):
    return success(create_role(admin, body, request_id=get_request_id()))


@router.patch("/admin/system/roles/{role_code}", tags=["admin-system"])
def admin_system_roles_update(
    role_code: str, request: Request, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)
):
    return success(update_role(admin, role_code, body, request_id=get_request_id(), request=request))


@router.get("/admin/system/administrators", tags=["admin-system"])
def admin_system_admins_list(request: Request, admin: dict = Depends(admin_identity)):
    qp = request.query_params
    return success(
        list_administrators(
            keyword=qp.get("keyword") or "",
            role_code=qp.get("roleCode") or "",
            status=qp.get("status") or "",
            department=qp.get("department") or "",
        )
    )


@router.post("/admin/system/administrators", status_code=201, tags=["admin-system"])
def admin_system_admins_grant(request: Request, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)):
    return success(grant_administrator(admin, body, request_id=get_request_id(), request=request))


@router.get("/admin/system/administrators/{user_id}", tags=["admin-system"])
def admin_system_admins_detail(user_id: int, admin: dict = Depends(admin_identity)):
    return success(get_administrator_detail(user_id))


@router.patch("/admin/system/administrators/{user_id}", tags=["admin-system"])
def admin_system_admins_update(
    user_id: int, request: Request, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)
):
    return success(update_administrator(admin, user_id, body, request_id=get_request_id(), request=request))


@router.post("/admin/system/administrators/{user_id}/disable", tags=["admin-system"])
def admin_system_admins_disable(
    user_id: int, request: Request, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)
):
    return success(
        disable_administrator(
            admin, user_id, body.get("reason") or "", request_id=get_request_id(), request=request, body=body
        )
    )


@router.post("/admin/system/administrators/{user_id}/enable", tags=["admin-system"])
def admin_system_admins_enable(
    user_id: int, request: Request, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)
):
    return success(enable_administrator(admin, user_id, request_id=get_request_id(), request=request, body=body))


@router.post("/admin/system/administrators/{user_id}/revoke-sessions", tags=["admin-system"])
def admin_system_admins_revoke_sessions(
    user_id: int, request: Request, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)
):
    return success(
        revoke_administrator_sessions(admin, user_id, request_id=get_request_id(), request=request, body=body)
    )


# ── 平台配置、第三方服务与维护公告（Batch D）─────────────────


@router.get("/platform/config", tags=["platform-config"])
def public_platform_config():
    return success(get_public_platform_config())


@router.get("/admin/system/config", tags=["admin-system"])
def admin_system_config_get(admin: dict = Depends(admin_identity)):
    return success(get_platform_config_state())


@router.post("/admin/system/config/drafts", status_code=201, tags=["admin-system"])
def admin_system_config_draft_create(body: dict = Depends(json_body), admin: dict = Depends(admin_identity)):
    return success(create_config_draft(admin, body, request_id=get_request_id()))


@router.patch("/admin/system/config/drafts/{draft_id}", tags=["admin-system"])
def admin_system_config_draft_update(
    draft_id: int, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)
):
    return success(update_config_draft(admin, draft_id, body, request_id=get_request_id()))


@router.post("/admin/system/config/drafts/{draft_id}/publish", tags=["admin-system"])
def admin_system_config_draft_publish(
    draft_id: int, request: Request, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)
):
    return success(publish_config_draft(admin, draft_id, body, request_id=get_request_id(), request=request))


@router.post("/admin/system/config/versions/{version_id}/rollback", tags=["admin-system"])
def admin_system_config_rollback(
    version_id: int, request: Request, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)
):
    return success(
        rollback_config_version(
            admin, version_id, body.get("reason") or "", request_id=get_request_id(), request=request, body=body
        )
    )


@router.get("/admin/system/integrations", tags=["admin-system"])
def admin_system_integrations(admin: dict = Depends(admin_identity)):
    return success(list_integrations())


@router.post("/admin/system/integrations/{integration_id}/check", tags=["admin-system"])
def admin_system_integration_check(integration_id: str, admin: dict = Depends(admin_identity)):
    return success(check_integration(admin, integration_id, request_id=get_request_id()))


@router.get("/admin/system/maintenance", tags=["admin-system"])
def admin_system_maintenance_list(admin: dict = Depends(admin_identity)):
    return success(list_maintenance_notices())


@router.post("/admin/system/maintenance", status_code=201, tags=["admin-system"])
def admin_system_maintenance_create(body: dict = Depends(json_body), admin: dict = Depends(admin_identity)):
    return success(create_maintenance_notice(admin, body, request_id=get_request_id()))


@router.patch("/admin/system/maintenance/{notice_id}", tags=["admin-system"])
def admin_system_maintenance_update(
    notice_id: int, body: dict = Depends(json_body), admin: dict = Depends(admin_identity)
):
    return success(update_maintenance_notice(admin, notice_id, body, request_id=get_request_id()))
