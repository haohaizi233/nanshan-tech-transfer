"""Phase P5-P8-R1 Batch D: 真实 PostgreSQL 知识图谱自动构建、实体校验、防环 CTE 与治理集成测试。"""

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
KG = f"{API}/admin/knowledge-graph"
PASSWORD = "P8KnowledgeGraphTest123!"


@pytest.fixture
def kg_pg_env(migrated_db, monkeypatch):
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute(
            "INSERT INTO institution (kind, name, status) VALUES ('platform', '南山光电子实验室', 'active') RETURNING id"
        )
        org_id = cur.fetchone()[0]

        cur.execute(
            "INSERT INTO achievement_category (code, name) VALUES (%s, %s) RETURNING id",
            (f"kg_cat_{uuid.uuid4().hex[:8]}", "光电子与传感器"),
        )
        ach_cat_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO demand_category (code, name) VALUES (%s, %s) RETURNING id",
            (f"kg_dmd_{uuid.uuid4().hex[:8]}", "智能制造装备"),
        )
        dmd_cat_id = cur.fetchone()[0]

        uid = int(uuid.uuid4().hex[:12], 16)
        uname = f"kg_admin_{uuid.uuid4().hex[:8]}"
        cur.execute("INSERT INTO app_user (id, user_no, status) VALUES (%s, %s, 'active')", (uid, uname))
        cur.execute(
            "INSERT INTO user_credential (user_id, username, password_hash, password_configured) VALUES (%s, %s, %s, TRUE)",
            (uid, uname, hash_password(PASSWORD)),
        )
        cur.execute(
            "INSERT INTO admin_user_role (user_id, role_code, data_scope, status) VALUES (%s, 'super_admin', 'all', 'active')",
            (uid,),
        )

        cur.execute(
            """
            INSERT INTO achievement (title, tech_intro, status, org_id, category_id, owner_user_id, created_by_user_id)
            VALUES ('激光雷达核心芯片', '高精度固态激光雷达芯片', 'published', %s, %s, %s, %s),
                   ('脉冲光纤激光器', '高功率工业脉冲激光器', 'published', %s, %s, %s, %s)
            RETURNING id
            """,
            (org_id, ach_cat_id, uid, uid, org_id, ach_cat_id, uid, uid),
        )
        ach1_id, ach2_id = [r[0] for r in cur.fetchall()]

        cur.execute(
            """
            INSERT INTO demand (title, description, status, org_id, category_id, owner_user_id, created_by_user_id)
            VALUES ('工业机器人激光视觉模块', '需要激光雷达核心芯片配套', 'published', %s, %s, %s, %s)
            RETURNING id
            """,
            (org_id, dmd_cat_id, uid, uid),
        )
        dmd_id = cur.fetchone()[0]

        cur.execute(
            """
            INSERT INTO transfer_project (title, achievement_id, demand_id, org_id, manager_user_id, status)
            VALUES ('激光雷达产线项目', %s, %s, %s, %s, 'executing')
            """,
            (ach1_id, dmd_id, org_id, uid),
        )

    pool_dsn = f"{PG_DSN.rsplit('/', 1)[0]}/{migrated_db.info.dbname}"
    pool = ThreadedConnectionPool(1, 4, pool_dsn, cursor_factory=RealDictCursor)
    monkeypatch.setattr(db, "_pool", pool)
    try:
        peer = f"2001:db8:{uuid.uuid4().hex[:4]}:{uuid.uuid4().hex[:4]}::1"
        with TestClient(app, client=(peer, 41000)) as client:
            r = client.post(f"{API}/auth/login", json={"username": uname, "password": PASSWORD})
            assert r.status_code == 200
            headers = {"Authorization": f"Bearer {r.json()['data']['accessToken']}"}
            yield {
                "client": client,
                "headers": headers,
                "db": migrated_db,
                "org_id": org_id,
                "ach1_id": ach1_id,
                "ach2_id": ach2_id,
                "dmd_id": dmd_id,
            }
    finally:
        if not getattr(pool, "closed", False):
            pool.closeall()


def test_kg_autobuild_idempotent_cleanup_and_cycle_safe_cte(kg_pg_env):
    env = kg_pg_env
    c = env["client"]
    h = env["headers"]

    # 1. 自动构建图谱，幂等且包含真实业务边
    r1 = c.post(f"{KG}/build", headers=h)
    assert r1.status_code == 200, r1.text
    assert r1.json()["data"]["upsertedEdges"] >= 4
    assert r1.json()["data"]["upsertedAliases"] >= 1

    r2 = c.post(f"{KG}/build", headers=h)
    assert r2.status_code == 200
    assert r2.json()["data"]["upsertedEdges"] == 0

    # 2. 不存在的实体应返回 404，自环边返回 400
    r_bad_ent = c.post(
        f"{KG}/edges",
        headers=h,
        json={
            "srcType": "achievement",
            "srcId": 9999999,
            "relationType": "solves",
            "dstType": "demand",
            "dstId": env["dmd_id"],
        },
    )
    assert r_bad_ent.status_code == 404

    r_self_loop = c.post(
        f"{KG}/edges",
        headers=h,
        json={
            "srcType": "achievement",
            "srcId": env["ach1_id"],
            "relationType": "rel",
            "dstType": "achievement",
            "dstId": env["ach1_id"],
        },
    )
    assert r_self_loop.status_code == 400

    # 3. AI 建议边默认为 pending，未审核前不可出现在默认多跳子图中
    r_ai = c.post(
        f"{KG}/edges",
        headers=h,
        json={
            "srcType": "achievement",
            "srcId": env["ach2_id"],
            "relationType": "ai_related",
            "dstType": "demand",
            "dstId": env["dmd_id"],
            "relationSource": "ai_suggested",
            "confidence": 0.85,
        },
    )
    assert r_ai.status_code == 200
    ai_edge = r_ai.json()["data"]
    assert ai_edge["reviewStatus"] == "pending"

    r_sub_before = c.get(
        f"{KG}/subgraph",
        headers=h,
        params={"entityType": "achievement", "entityId": env["ach1_id"], "hops": 3},
    )
    assert r_sub_before.status_code == 200
    sub_before = r_sub_before.json()["data"]
    assert all(e["relationType"] != "ai_related" for e in sub_before["edges"])
    # 存在环路 (ach1 -> inst -> ach2 -> inst -> ach1) 也不应死循环或报错
    assert any(n["entityType"] == "achievement" and n["entityId"] == env["ach2_id"] for n in sub_before["nodes"])

    # 4. 审核通过后再撤销
    r_app = c.post(f"{KG}/edges/{ai_edge['id']}/review", headers=h, json={"decision": "approved"})
    assert r_app.status_code == 200
    assert r_app.json()["data"]["reviewStatus"] == "approved"

    r_rev = c.post(f"{KG}/edges/{ai_edge['id']}/revoke", headers=h)
    assert r_rev.status_code == 200
    assert r_rev.json()["data"]["reviewStatus"] == "rejected"

    # 5. 实体搜索与产业情报
    r_search = c.get(f"{KG}/entities/search", headers=h, params={"entityType": "achievement", "keyword": "激光雷达"})
    assert r_search.status_code == 200
    assert any(item["entityId"] == env["ach1_id"] for item in r_search.json()["data"]["list"])

    r_intel = c.get(f"{KG}/industry-intelligence", headers=h)
    assert r_intel.status_code == 200
    assert len(r_intel.json()["data"]["domains"]) >= 1

    # 6. 成果下架后再次同步应清理其关联边
    with db.get_cursor(commit=True) as cur:
        cur.execute("UPDATE achievement SET status = 'offline' WHERE id = %s", (env["ach2_id"],))

    r_clean = c.post(f"{KG}/build", headers=h)
    assert r_clean.status_code == 200
    assert r_clean.json()["data"]["cleanedEdges"] >= 1
