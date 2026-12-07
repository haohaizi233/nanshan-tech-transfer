from contextlib import contextmanager

from modules.admin import dashboard


def test_platform_admin_notification_summary_uses_lightweight_pending_query():
    executed_sql: list[str] = []

    class _FakeCur:
        def execute(self, sql, params=()):
            executed_sql.append(sql)

        def fetchone(self):
            return {
                "pending_achievements": 2,
                "pending_demands": 3,
                "pending_organization_applications": 1,
                "pending_organization_admin_applications": 4,
                "pending_membership_applications": 5,
                "pending_cooperations": 6,
            }

    @contextmanager
    def _fake_cur():
        yield _FakeCur()

    res = dashboard.notification_summary({"isPlatformAdmin": True}, get_cursor_fn=_fake_cur)
    assert len(executed_sql) == 1
    sql = executed_sql[0]
    assert "GROUP BY" not in sql
    assert "FROM app_user" not in sql
    assert "FROM institution" not in sql
    assert res["total"] == 21
    assert res["categories"] == {
        "review": 5,
        "cooperation": 6,
        "organization": 1,
        "membership": 9,
    }
    assert res["reviewBreakdown"] == {"achievement": 2, "demand": 3}


def test_org_admin_notification_summary_preserves_scope():
    executed: list[tuple[str, tuple]] = []

    class _FakeCur:
        def execute(self, sql, params=()):
            executed.append((sql, tuple(params)))

        def fetchone(self):
            return {
                "pending_achievements": 1,
                "pending_demands": 2,
                "pending_cooperations": 3,
                "pending_membership_applications": 4,
            }

    @contextmanager
    def _fake_cur():
        yield _FakeCur()

    scope = {
        "isPlatformAdmin": False,
        "orgIds": [42],
        "scopes": [{"orgId": 42, "scopeType": "organization"}],
    }
    res = dashboard.notification_summary(scope, get_cursor_fn=_fake_cur)
    assert len(executed) == 1
    assert res["total"] == 10
    assert res["categories"]["organization"] == 0
    assert res["categories"]["membership"] == 4
