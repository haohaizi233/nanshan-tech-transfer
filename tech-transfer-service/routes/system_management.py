"""系统管理中心路由（Phase P4 Batch A）。"""

from fastapi import APIRouter, Depends

from core.middleware import admin_identity
from core.response import success
from modules.system_management.service import (
    get_system_overview,
    get_system_service_detail,
    get_system_versions,
    list_system_migrations,
    list_system_services,
)

router = APIRouter(prefix="/api/tech-transfer/v1")


@router.get("/admin/system/overview", tags=["admin-system"])
def admin_system_overview(admin: dict = Depends(admin_identity)):
    return success(get_system_overview())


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
