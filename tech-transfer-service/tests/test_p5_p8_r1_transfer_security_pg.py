"""Phase P5-P8-R1 Batch A: 真实 PostgreSQL 转化业务跨机构授权、IDOR、RBAC 与幂等安全门禁专项。"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

import db
from app import app
from core.password import hash_password
from tests.test_migrations_fresh_replay import PG_DSN
from tests.test_migrations_fresh_replay import fresh_db as fresh_db
from tests.test_migrations_fresh_replay import migrated_db as migrated_db

API = "/api/tech-transfer/v1"
OPS = f"{API}/admin/transfer-ops"
PASSWORD = "P5P8R1-sec-test-password!"


def _make_user(cur, *, username: str, role_code: str | None, data_scope: str | None, org_id: int | None = None) -> int:
    uid = int(uuid.uuid4().hex[:12], 16)
    cur.execute("INSERT INTO app_user (id, user_no, status) VALUES (%s, %s, 'active')", (uid, username))
    cur.execute(
        "INSERT INTO user_credential (user_id, username, password_hash, password_configured) VALUES (%s, %s, %s, TRUE)",
        (uid, username, hash_password(PASSWORD)),
    )
    if role_code and data_scope:
        cur.execute(
            "INSERT INTO admin_user_role (user_id, role_code, data_scope, status) VALUES (%s, %s, %s, 'active')",
            (uid, role_code, data_scope),
        )
    if org_id is not None:
        cur.execute(
            "INSERT INTO organization_membership (org_id, user_id, role, status) VALUES (%s, %s, 'admin', 'active')",
            (org_id, uid),
        )
    return uid


def _login_headers(client: TestClient, username: str) -> dict[str, str]:
    peer = f"2001:db8:{uuid.uuid4().int & 0xFFFF:x}:{uuid.uuid4().int & 0xFFFF:x}::1"
    # Use a distinct peer via X-Forwarded-For or TestClient default; auth/login supports test client
    resp = client.post(
        f"{API}/auth/login", json={"username": username, "password": PASSWORD}, headers={"X-Real-IP": peer}
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['data']['accessToken']}"}


@pytest.fixture
def transfer_sec_env(migrated_db, monkeypatch):
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute(
            "INSERT INTO institution (kind, name, status) VALUES ('platform', 'Org Alpha', 'active'), ('platform', 'Org Beta', 'active') RETURNING id"
        )
        org_a, org_b = [row[0] for row in cur.fetchall()]

        platform_u = f"plat_{uuid.uuid4().hex[:8]}"
        org_a_u = f"orga_{uuid.uuid4().hex[:8]}"
        org_b_u = f"orgb_{uuid.uuid4().hex[:8]}"
        self_u = f"self_{uuid.uuid4().hex[:8]}"
        readonly_u = f"read_{uuid.uuid4().hex[:8]}"
        normal_u = f"user_{uuid.uuid4().hex[:8]}"

        plat_id = _make_user(cur, username=platform_u, role_code="super_admin", data_scope="all")
        org_a_id = _make_user(cur, username=org_a_u, role_code="platform_operator", data_scope="org", org_id=org_a)
        org_b_id = _make_user(cur, username=org_b_u, role_code="platform_operator", data_scope="org", org_id=org_b)
        self_id = _make_user(cur, username=self_u, role_code="platform_operator", data_scope="self")
        readonly_id = _make_user(cur, username=readonly_u, role_code="auditor", data_scope="all")
        normal_id = _make_user(cur, username=normal_u, role_code=None, data_scope=None)

        # Grant business.read only to auditor role in case seed didn't include it
        cur.execute(
            """
            INSERT INTO admin_role (role_code, name, permissions, status)
            VALUES ('auditor', 'Auditor', '["business.read", "audit.read"]'::jsonb, 'active')
            ON CONFLICT (role_code) DO UPDATE
              SET permissions = '["business.read", "audit.read"]'::jsonb
            """
        )

        # Seed achievements, demand, cooperation_intent, and transfer_lead
        cur.execute(
            """
            INSERT INTO achievement (title, tech_intro, status, org_id, owner_user_id)
            VALUES ('Org A 视觉成果', '高精度质检', 'published', %s, %s),
                   ('Org B 电池成果', '固态电池', 'published', %s, %s),
                   ('已下架成果', '过期内容', 'offline', %s, %s)
            RETURNING id
            """,
            (org_a, org_a_id, org_b, org_b_id, org_a, org_a_id),
        )
        ach_a, ach_b, ach_offline = [row[0] for row in cur.fetchall()]

        cur.execute(
            """
            INSERT INTO demand (title, description, status, org_id, owner_user_id)
            VALUES ('Org A 产线需求', '产线升级', 'published', %s, %s)
            RETURNING id
            """,
            (org_a, org_a_id),
        )
        dmd_a = cur.fetchone()[0]

        cur.execute(
            """
            INSERT INTO cooperation_intent (
                initiator_user_id, target_type, target_id, target_owner_user_id, target_org_id, intent_type, message, status
            )
            VALUES (%s, 'achievement', %s, %s, %s, 'consult', 'Org B 对接', 'pending')
            RETURNING id
            """,
            (normal_id, ach_b, org_b_id, org_b),
        )
        coop_b = cur.fetchone()[0]

        cur.execute(
            """
            INSERT INTO transfer_lead (source_type, achievement_id, org_id, manager_user_id, priority, stage, summary)
            VALUES ('manual', %s, %s, %s, 'high', 'new', 'Org B 私有线索')
            RETURNING id
            """,
            (ach_b, org_b, org_b_id),
        )
        lead_b = cur.fetchone()[0]

    pool_dsn = f"{PG_DSN.rsplit('/', 1)[0]}/{migrated_db.info.dbname}"
    pool = ThreadedConnectionPool(1, 4, pool_dsn, cursor_factory=RealDictCursor)
    monkeypatch.setattr(db, "_pool", pool)
    try:
        with TestClient(app, client=("2001:db8:cafe::1", 41000)) as client:
            tokens = {
                "platform": _login_headers(client, platform_u),
                "org_a": _login_headers(client, org_a_u),
                "org_b": _login_headers(client, org_b_u),
                "self": _login_headers(client, self_u),
                "readonly": _login_headers(client, readonly_u),
                "normal": _login_headers(client, normal_u),
            }
            yield {
                "client": client,
                "db": migrated_db,
                "tokens": tokens,
                "ids": {
                    "org_a": org_a,
                    "org_b": org_b,
                    "plat_id": plat_id,
                    "org_a_id": org_a_id,
                    "org_b_id": org_b_id,
                    "self_id": self_id,
                    "readonly_id": readonly_id,
                    "normal_id": normal_id,
                    "ach_a": ach_a,
                    "ach_b": ach_b,
                    "ach_offline": ach_offline,
                    "dmd_a": dmd_a,
                    "coop_b": coop_b,
                    "lead_b": lead_b,
                },
            }
    finally:
        if not pool.closed:
            pool.closeall()


def test_a01_project_cross_org_isolation_and_consistency(transfer_sec_env):
    c: TestClient = transfer_sec_env["client"]
    tok = transfer_sec_env["tokens"]
    ids = transfer_sec_env["ids"]
    conn = transfer_sec_env["db"]

    def project_count() -> int:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM transfer_project")
            return int(cur.fetchone()[0])

    # A01-01: Org A 创建 Org A 项目 -> 成功
    r_ok = c.post(
        f"{OPS}/projects",
        headers=tok["org_a"],
        json={"title": "Org A 转化项目", "achievementId": ids["ach_a"], "demandId": ids["dmd_a"]},
    )
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["data"]["orgId"] == ids["org_a"]
    baseline_cnt = project_count()

    # A01-02: Org A 伪造 orgId=Org B -> 403 且 DB 无新增
    r_cross_org = c.post(
        f"{OPS}/projects",
        headers=tok["org_a"],
        json={"title": "越权项目", "orgId": ids["org_b"]},
    )
    assert r_cross_org.status_code == 403
    assert project_count() == baseline_cnt

    # A01-03: Org A 关联 Org B 私有线索 -> 403 且 DB 无新增
    r_cross_lead = c.post(
        f"{OPS}/projects",
        headers=tok["org_a"],
        json={"title": "盗用线索", "leadId": ids["lead_b"]},
    )
    assert r_cross_lead.status_code == 403
    assert project_count() == baseline_cnt

    # A01-04: Org A 关联无权访问的合作意向 -> 403 且 DB 无新增
    r_cross_coop = c.post(
        f"{OPS}/projects",
        headers=tok["org_a"],
        json={"title": "盗用合作意向", "cooperationIntentId": ids["coop_b"]},
    )
    assert r_cross_coop.status_code == 403
    assert project_count() == baseline_cnt

    # A01-05: Org A 指定 Org B 成员为负责人 -> 403 且 DB 无新增
    r_cross_mgr = c.post(
        f"{OPS}/projects",
        headers=tok["org_a"],
        json={"title": "跨机构负责人", "managerUserId": ids["org_b_id"]},
    )
    assert r_cross_mgr.status_code == 403
    assert project_count() == baseline_cnt

    # A01-06: 关联不存在资源 -> 404 且 DB 无新增
    r_missing = c.post(
        f"{OPS}/projects",
        headers=tok["org_a"],
        json={"title": "不存在成果", "achievementId": 99999999},
    )
    assert r_missing.status_code == 404
    assert project_count() == baseline_cnt

    # A01-07: 使用已下架成果 -> 400 且 DB 无新增
    r_offline = c.post(
        f"{OPS}/projects",
        headers=tok["org_a"],
        json={"title": "下架成果", "achievementId": ids["ach_offline"]},
    )
    assert r_offline.status_code == 400
    assert project_count() == baseline_cnt

    # A01-08: 平台管理员 (all) 合法创建跨机构项目 -> 200
    r_plat = c.post(
        f"{OPS}/projects",
        headers=tok["platform"],
        json={"title": "平台统筹项目", "orgId": ids["org_b"], "leadId": ids["lead_b"]},
    )
    assert r_plat.status_code == 200, r_plat.text
    assert r_plat.json()["data"]["orgId"] == ids["org_b"]


def test_a02_milestone_and_project_subresource_idor_blocked(transfer_sec_env):
    c: TestClient = transfer_sec_env["client"]
    tok = transfer_sec_env["tokens"]
    conn = transfer_sec_env["db"]

    proj = c.post(f"{OPS}/projects", headers=tok["org_a"], json={"title": "Org A 里程碑项目"}).json()["data"]
    pid = proj["id"]
    ms = c.post(f"{OPS}/projects/{pid}/milestones", headers=tok["org_a"], json={"title": "技术尽调"}).json()["data"]
    mid = ms["id"]

    # Org B 对 Org A 项目及子资源的全部读写删改操作均须 403
    assert c.get(f"{OPS}/projects/{pid}", headers=tok["org_b"]).status_code == 403
    assert c.post(f"{OPS}/projects/{pid}/status", headers=tok["org_b"], json={"status": "diligence"}).status_code == 403
    assert (
        c.post(
            f"{OPS}/projects/{pid}/manager",
            headers=tok["org_b"],
            json={"managerUserId": transfer_sec_env["ids"]["org_b_id"]},
        ).status_code
        == 403
    )
    assert c.get(f"{OPS}/projects/{pid}/milestones", headers=tok["org_b"]).status_code == 403
    assert (
        c.post(f"{OPS}/projects/{pid}/milestones", headers=tok["org_b"], json={"title": "越权添加"}).status_code == 403
    )
    assert c.patch(f"{OPS}/milestones/{mid}", headers=tok["org_b"], json={"status": "completed"}).status_code == 403
    assert c.delete(f"{OPS}/milestones/{mid}", headers=tok["org_b"]).status_code == 403

    # 校验数据库记录未被任何越权请求篡改
    with conn.cursor() as cur:
        cur.execute("SELECT status FROM transfer_project WHERE id = %s", (pid,))
        assert cur.fetchone()[0] == "initiated"
        cur.execute("SELECT COUNT(*), MAX(status) FROM transfer_project_milestone WHERE project_id = %s", (pid,))
        cnt, m_status = cur.fetchone()
        assert cnt == 1 and m_status == "pending"


def test_a03_rbac_roles_and_revoked_user(transfer_sec_env):
    c: TestClient = transfer_sec_env["client"]
    tok = transfer_sec_env["tokens"]
    ids = transfer_sec_env["ids"]
    conn = transfer_sec_env["db"]

    # 平台管理员 / 机构管理员 / 个人范围均可正常访问工作台
    assert c.get(f"{OPS}/leads", headers=tok["platform"]).status_code == 200
    assert c.get(f"{OPS}/leads", headers=tok["org_a"]).status_code == 200
    assert c.get(f"{OPS}/leads", headers=tok["self"]).status_code == 200
    assert c.get(f"{OPS}/funnel", headers=tok["platform"]).status_code == 200

    # 只读人员允许 GET，拒绝 POST
    assert c.get(f"{OPS}/projects", headers=tok["readonly"]).status_code == 200
    assert c.post(f"{OPS}/projects", headers=tok["readonly"], json={"title": "只读禁写"}).status_code == 403

    # 普通用户禁止访问管理端接口
    assert c.get(f"{OPS}/leads", headers=tok["normal"]).status_code == 403

    # 撤权/停用账号旧 Token 立即失效
    with conn, conn.cursor() as cur:
        cur.execute("UPDATE admin_user_role SET status = 'inactive' WHERE user_id = %s", (ids["self_id"],))
    assert c.get(f"{OPS}/leads", headers=tok["self"]).status_code == 403


def test_a04_match_task_auth_and_scoped_idempotency(transfer_sec_env):
    c: TestClient = transfer_sec_env["client"]
    tok = transfer_sec_env["tokens"]
    ids = transfer_sec_env["ids"]

    # 不存在资源 -> 404
    assert (
        c.post(
            f"{OPS}/matches/tasks",
            headers=tok["org_a"],
            json={"sourceType": "achievement", "sourceId": 99999999, "idempotencyKey": "k-miss"},
        ).status_code
        == 404
    )

    # Org A 创建匹配任务 -> 200；相同参数重放 -> reused=True
    r1 = c.post(
        f"{OPS}/matches/tasks",
        headers=tok["org_a"],
        json={"sourceType": "achievement", "sourceId": ids["ach_a"], "idempotencyKey": "same-key-1"},
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["data"]["reused"] is False

    r2 = c.post(
        f"{OPS}/matches/tasks",
        headers=tok["org_a"],
        json={"sourceType": "achievement", "sourceId": ids["ach_a"], "idempotencyKey": "same-key-1"},
    )
    assert r2.status_code == 200
    assert r2.json()["data"]["reused"] is True
    assert r2.json()["data"]["id"] == r1.json()["data"]["id"]

    # 同一用户、相同 key 但不同 source -> 409 冲突
    r_conflict = c.post(
        f"{OPS}/matches/tasks",
        headers=tok["org_a"],
        json={"sourceType": "demand", "sourceId": ids["dmd_a"], "idempotencyKey": "same-key-1"},
    )
    assert r_conflict.status_code == 409

    # 跨用户/跨机构使用相同 idempotencyKey，绝不可复用他人任务
    r_other = c.post(
        f"{OPS}/matches/tasks",
        headers=tok["org_b"],
        json={"sourceType": "achievement", "sourceId": ids["ach_b"], "idempotencyKey": "same-key-1"},
    )
    assert r_other.status_code == 200, r_other.text
    assert r_other.json()["data"]["reused"] is False
    assert r_other.json()["data"]["id"] != r1.json()["data"]["id"]
