"""Every documented admin endpoint rejects unauthorized real sessions."""

import re

import pytest
from psycopg2 import sql

from tests.test_phase_p4_r3_release_postgres import authenticated_admin as authenticated_admin
from tests.test_phase_p4_r3_release_postgres import fresh_db as fresh_db
from tests.test_phase_p4_r3_release_postgres import migrated_db as migrated_db


@pytest.mark.parametrize(
    "principal", ["anonymous", "ordinary", "disabled", "org", "self", "auditor", "custom", "platform"]
)
def test_all_protected_admin_endpoints_reject_outside_grant(authenticated_admin, migrated_db, principal):
    from app import app
    from core.rbac_enforcer import ADMIN_ROUTE_PERMISSIONS, DataPolicy

    client = authenticated_admin
    if principal == "anonymous":
        del client.headers["Authorization"]
    scope = principal if principal in {"org", "self"} else "all"
    role = {"auditor": "auditor", "custom": "custom_matrix", "platform": "platform_operator"}.get(
        principal, "platform_operator"
    )
    watched = (
        "institution",
        "achievement",
        "demand",
        "admin_role",
        "admin_user_role",
        "platform_config_version",
        "ai_strategy_version",
        "ai_taxonomy_version",
        "cooperation_intent",
        "ai_cooperation_attribution",
        "product_event",
    )

    def snapshot():
        with migrated_db.cursor() as cur:
            counts = []
            for table in watched:
                cur.execute(
                    sql.SQL(
                        "SELECT md5(COALESCE(string_agg(to_jsonb(r)::text, ',' ORDER BY to_jsonb(r)::text), '')) FROM {} r"
                    ).format(sql.Identifier(table))
                )
                counts.append(cur.fetchone()[0])
            return counts

    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT user_id FROM admin_user_role WHERE role_code='super_admin'")
        actor_id = cur.fetchone()[0]
        if principal == "ordinary":
            cur.execute("DELETE FROM admin_user_role WHERE user_id=%s", (actor_id,))
        elif principal != "anonymous":
            cur.execute(
                "INSERT INTO admin_role(code,name,permissions) VALUES ('custom_matrix','Matrix','[\"business.read\"]')"
            )
            cur.execute(
                "UPDATE admin_user_role SET role_code=%s,data_scope=%s,status=%s WHERE user_id=%s",
                (role, scope, "disabled" if principal == "disabled" else "active", actor_id),
            )
            if principal == "org":
                cur.execute("INSERT INTO institution(kind,name) VALUES ('platform','Matrix org') RETURNING id")
                cur.execute(
                    "INSERT INTO organization_membership(org_id,user_id,role) VALUES (%s,%s,'admin')",
                    (cur.fetchone()[0], actor_id),
                )
        cur.execute("SELECT permissions FROM admin_role WHERE code=%s", (role,))
        permissions = set(cur.fetchone()[0])
    before = snapshot()
    attempted = 0
    for path, operations in app.openapi()["paths"].items():
        if not path.startswith("/api/tech-transfer/v1/admin/"):
            continue
        for method in sorted(operations.keys() & {"get", "post", "patch", "put", "delete"}):
            rule = ADMIN_ROUTE_PERMISSIONS[method.upper(), path]
            permission_denied = rule.permission != "__admin_self__" and rule.permission not in permissions
            scope_denied = (
                (rule.data_policy == DataPolicy.PLATFORM_ONLY and scope != "all")
                or (rule.data_policy == DataPolicy.ORGANIZATION_SCOPED and scope != "org")
                or (rule.data_policy == DataPolicy.SELF_SCOPED and scope != "self")
            )
            if principal not in {"anonymous", "ordinary", "disabled"} and not (permission_denied or scope_denied):
                continue
            url = re.sub(r"\{[^}]+\}", "987654321", path)
            expected = 401 if principal == "anonymous" else 403
            response = client.request(method.upper(), url, json={} if method != "get" else None)
            assert response.status_code == expected, (principal, method, path, response.status_code)
            attempted += 1
    assert attempted > 0
    assert snapshot() == before
    print(f"RBAC {principal}: {attempted} denied combinations, business snapshots identical")
