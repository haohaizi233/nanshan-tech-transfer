"""Phase P4-R2 Batch B: RBAC 资源级数据范围、审核队列隔离与防越权提权测试。"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime
from unittest.mock import patch

import pytest

from core.errors import BizError
from core.rbac_enforcer import AuthorizationContext, enforce_route_permission
from core.resource_scope import (
    assert_platform_scope,
    assert_resource_access,
    assert_target_organization_access,
    build_scope_filter,
    resolve_resource_scope,
)
from modules.admin import service as admin_svc
from modules.system_management import rbac


def test_b01_to_b07_org_scope_filter_and_review_isolation(monkeypatch):
    org_a_actor = {
        "userId": 10,
        "userNo": "U010",
        "isPlatformAdmin": False,
        "dataScope": "org",
        "organizationIds": [101],
        "isSuperAdmin": False,
        "roleCode": "org_operator",
    }
    scope_a = resolve_resource_scope(org_a_actor)
    assert scope_a.is_platform_wide is False
    assert scope_a.organization_ids == (101,)

    sql_frag, sql_params = build_scope_filter(scope_a, "a.org_id")
    assert sql_frag == "a.org_id IN (%s)"
    assert sql_params == [101]

    # B02/B03/B06: org A cannot access org B resource
    assert_target_organization_access(scope_a, 101, resource_label="成果")
    with pytest.raises(BizError) as exc_b:
        assert_target_organization_access(scope_a, 202, resource_label="成果")
    assert exc_b.value.http_status == 403

    assert_resource_access(scope_a, {"org_id": 101, "owner_user_id": 99}, resource_label="需求")
    with pytest.raises(BizError):
        assert_resource_access(scope_a, {"org_id": 202, "owner_user_id": 99}, resource_label="需求")

    # B01/B07: achievements_review_queue & demands_review_queue inject SQL org filter for both COUNT and SELECT
    executed_sqls = []

    class _QueueCur:
        def execute(self, sql, params=()):
            executed_sqls.append((sql, list(params or [])))

        def fetchone(self):
            return {"c": 1}

        def fetchall(self):
            return [
                {
                    "id": 11,
                    "title": "机构A成果",
                    "status": "pending_review",
                    "version": 1,
                    "created_at": datetime.now(UTC),
                    "updated_at": datetime.now(UTC),
                    "source_org_name": "机构A",
                    "org_name": "机构A",
                    "category_name": "AI",
                    "category_code": "ai",
                    "submitter_user_no": "U010",
                    "submitter_name": "张三",
                }
            ]

    @contextmanager
    def fake_cur(commit=False):
        yield _QueueCur()

    monkeypatch.setattr(admin_svc, "get_cursor", fake_cur)
    res_ach = admin_svc.achievements_review_queue({"page": "1", "pageSize": "10"}, actor=org_a_actor)
    assert res_ach["total"] == 1
    assert any("a.org_id IN (%s)" in s and 101 in p for s, p in executed_sqls)

    executed_sqls.clear()
    res_dmd = admin_svc.demands_review_queue({"page": "1", "pageSize": "10"}, actor=org_a_actor)
    assert res_dmd["total"] == 1
    assert any("d.org_id IN (%s)" in s and 101 in p for s, p in executed_sqls)


def test_b04_b05_review_achievement_and_demand_block_cross_org(monkeypatch):
    org_a_actor = {
        "userId": 10,
        "userNo": "U010",
        "isPlatformAdmin": False,
        "dataScope": "org",
        "organizationIds": [101],
        "isSuperAdmin": False,
    }

    class _ReviewCur:
        def __init__(self, row):
            self._row = row
            self.rowcount = 0

        def execute(self, sql, params=()):
            pass

        def fetchone(self):
            return self._row

    @contextmanager
    def fake_cur_ach(commit=False):
        yield _ReviewCur({"status": "pending_review", "version": 1, "owner_user_id": 88, "org_id": 202})

    monkeypatch.setattr(admin_svc, "get_cursor", fake_cur_ach)
    with pytest.raises(BizError) as e_ach:
        admin_svc.review_achievement(org_a_actor, 99, {"_action": "approve", "version": 1})
    assert e_ach.value.http_status == 403

    with pytest.raises(BizError) as e_dmd:
        admin_svc.review_demand(org_a_actor, 99, {"_action": "approve", "version": 1})
    assert e_dmd.value.http_status == 403


def test_b09_b10_b11_platform_module_scope_and_indirect_escalation_blocked(monkeypatch):
    org_ctx = AuthorizationContext(
        user_id=20,
        role_code="org_admin",
        permissions=frozenset({"system.admin.disable", "system.overview.read"}),
        data_scope="org",
        organization_ids=(101,),
        is_super_admin=False,
    )
    with pytest.raises(BizError) as e_plat:
        enforce_route_permission(org_ctx, "GET", "/api/tech-transfer/v1/admin/system/overview")
    assert e_plat.value.http_status == 403

    with pytest.raises(BizError):
        assert_platform_scope({"userId": 20, "dataScope": "org", "organizationIds": [101], "isSuperAdmin": False})

    # B11: org-scoped operator cannot disable/enable an 'all'-scoped administrator
    class _RbacCur:
        def __init__(self):
            self._one = None

        def execute(self, sql, params=()):
            if "FROM admin_user_role WHERE user_id = %s FOR UPDATE" in sql:
                self._one = {"user_id": 50, "role_code": "platform_operator", "data_scope": "all", "status": "active"}
            elif "FROM admin_user_role aur" in sql:
                self._one = {
                    "role_code": "org_admin",
                    "data_scope": "org",
                    "aur_status": "active",
                    "authorization_version": 1,
                    "permissions": ["system.admin.disable"],
                    "role_status": "active",
                }
            else:
                self._one = None

        def fetchone(self):
            return self._one

        def fetchall(self):
            return []

    @contextmanager
    def fake_cur(commit=False):
        yield _RbacCur()

    monkeypatch.setattr(rbac, "get_cursor", fake_cur)
    with patch("modules.system_management.rbac.require_admin_step_up", return_value={"id": "g1"}):
        with pytest.raises(BizError) as e_esc:
            rbac.disable_administrator({"userId": 20, "userNo": "U020"}, 50, reason="esc")
        assert e_esc.value.http_status == 403
