"""Phase P5-P8-R1 Batch C: 真实 PostgreSQL + FastAPI 全链路转化闭环 E2E 集成测试。"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

import db
from app import app
from core.password import hash_password
from modules.transfer_ops.match_worker import run_match_worker_once
from tests.test_migrations_fresh_replay import PG_DSN
from tests.test_migrations_fresh_replay import fresh_db as fresh_db
from tests.test_migrations_fresh_replay import migrated_db as migrated_db

API = "/api/tech-transfer/v1"
OPS = f"{API}/admin/transfer-ops"
PASSWORD = "P7WorkflowTest123!"


def _make_user(cur, username: str, role_code: str, data_scope: str, org_id: int) -> int:
    uid = int(uuid.uuid4().hex[:12], 16)
    cur.execute("INSERT INTO app_user (id, user_no, status) VALUES (%s, %s, 'active')", (uid, username))
    cur.execute(
        "INSERT INTO user_credential (user_id, username, password_hash, password_configured) VALUES (%s, %s, %s, TRUE)",
        (uid, username, hash_password(PASSWORD)),
    )
    cur.execute(
        "INSERT INTO admin_user_role (user_id, role_code, data_scope, status) VALUES (%s, %s, %s, 'active')",
        (uid, role_code, data_scope),
    )
    cur.execute(
        "INSERT INTO organization_membership (org_id, user_id, role, status) VALUES (%s, %s, 'admin', 'active')",
        (org_id, uid),
    )
    return uid


@pytest.fixture
def transfer_workflow_env(migrated_db, monkeypatch):
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute(
            "INSERT INTO institution (kind, name, status) VALUES ('platform', '南山科创中心', 'active') RETURNING id"
        )
        org_id = cur.fetchone()[0]

        mgr_a_u = f"mgra_{uuid.uuid4().hex[:8]}"
        mgr_b_u = f"mgrb_{uuid.uuid4().hex[:8]}"
        mgr_a_id = _make_user(cur, mgr_a_u, "platform_operator", "org", org_id)
        mgr_b_id = _make_user(cur, mgr_b_u, "platform_operator", "org", org_id)

        cur.execute(
            """
            INSERT INTO achievement (title, tech_intro, status, org_id, owner_user_id, created_by_user_id)
            VALUES ('高性能固态电解质材料', '高离子电导率固态电池电解质膜工艺', 'published', %s, %s, %s)
            RETURNING id
            """,
            (org_id, mgr_a_id, mgr_a_id),
        )
        ach_id = cur.fetchone()[0]

        cur.execute(
            """
            INSERT INTO demand (title, description, region, status, org_id, owner_user_id, created_by_user_id)
            VALUES ('固态电池电解质膜材料合作需求', '征集高离子电导率固态电解质材料研发团队', '南山区', 'published', %s, %s, %s)
            RETURNING id
            """,
            (org_id, mgr_b_id, mgr_b_id),
        )
        dmd_id = cur.fetchone()[0]

        # 真实写入曝光、点击与合作意向记录，验证漏斗非硬编码 0
        rec_id = f"rec-{uuid.uuid4().hex[:10]}"
        cur.execute(
            """
            INSERT INTO ai_recommendation_impression (recommendation_id, user_id, target_type, target_id, position, scene, client_source)
            VALUES (%s, %s, 'achievement', %s, 1, 'chat', 'h5')
            """,
            (rec_id, mgr_a_id, ach_id),
        )
        cur.execute(
            """
            INSERT INTO product_event (event_name, actor_user_id, target_type, target_id, metadata)
            VALUES ('ai_result_clicked', %s, 'achievement', %s, '{"source":"api"}'::jsonb)
            """,
            (mgr_a_id, ach_id),
        )
        cur.execute(
            """
            INSERT INTO cooperation_intent (
                initiator_user_id, target_type, target_id, target_owner_user_id, target_org_id, intent_type, message, status
            )
            VALUES (%s, 'achievement', %s, %s, %s, 'consult', '预约对接', 'pending')
            RETURNING id
            """,
            (mgr_b_id, ach_id, mgr_a_id, org_id),
        )
        coop_id = cur.fetchone()[0]

        # 真实写入 AI 合作归因，使 cooperation_intent 线索能被解析为 ai_recommendation 渠道
        cur.execute(
            """
            INSERT INTO ai_cooperation_attribution (cooperation_id, recommendation_id, result_type, result_id, user_id)
            VALUES (%s, %s, 'achievement', %s, %s)
            """,
            (coop_id, rec_id, ach_id, mgr_a_id),
        )

    pool_dsn = f"{PG_DSN.rsplit('/', 1)[0]}/{migrated_db.info.dbname}"
    pool = ThreadedConnectionPool(1, 4, pool_dsn, cursor_factory=RealDictCursor)
    monkeypatch.setattr(db, "_pool", pool)
    try:
        peer = f"2001:db8:{uuid.uuid4().hex[:4]}:{uuid.uuid4().hex[:4]}::1"
        with TestClient(app, client=(peer, 41000)) as client:
            r1 = client.post(f"{API}/auth/login", json={"username": mgr_a_u, "password": PASSWORD})
            assert r1.status_code == 200
            tok_a = {"Authorization": f"Bearer {r1.json()['data']['accessToken']}"}

            r2 = client.post(f"{API}/auth/login", json={"username": mgr_b_u, "password": PASSWORD})
            assert r2.status_code == 200
            tok_b = {"Authorization": f"Bearer {r2.json()['data']['accessToken']}"}

            yield {
                "client": client,
                "tok_a": tok_a,
                "tok_b": tok_b,
                "org_id": org_id,
                "mgr_a_id": mgr_a_id,
                "mgr_b_id": mgr_b_id,
                "ach_id": ach_id,
                "dmd_id": dmd_id,
                "rec_id": rec_id,
                "coop_id": coop_id,
            }
    finally:
        if not getattr(pool, "closed", False):
            pool.closeall()


def test_full_transfer_closed_loop_end_to_end(transfer_workflow_env):
    env = transfer_workflow_env
    c = env["client"]
    h_a = env["tok_a"]

    # 1. 创建双向匹配任务 -> Worker 消费 -> 查询任务列表与详情
    r = c.post(
        f"{OPS}/matches/tasks",
        headers=h_a,
        json={"sourceType": "achievement", "sourceId": env["ach_id"], "idempotencyKey": "e2e-match-1"},
    )
    assert r.status_code == 200, r.text
    task_id = r.json()["data"]["id"]

    worker_res = run_match_worker_once("e2e-worker")
    assert worker_res["completed"] == 1

    r_list = c.get(f"{OPS}/matches/tasks", headers=h_a)
    assert r_list.status_code == 200
    assert any(t["id"] == task_id and t["status"] == "completed" for t in r_list.json()["data"]["list"])

    r_detail = c.get(f"{OPS}/matches/tasks/{task_id}", headers=h_a)
    assert r_detail.status_code == 200
    detail = r_detail.json()["data"]
    assert detail["matchedCount"] >= 1
    assert any(item["targetId"] == env["dmd_id"] for item in detail["results"])

    # 测试取消与重试接口
    r_queued = c.post(
        f"{OPS}/matches/tasks",
        headers=h_a,
        json={"sourceType": "achievement", "sourceId": env["ach_id"], "idempotencyKey": "e2e-match-cancel"},
    )
    cancel_tid = r_queued.json()["data"]["id"]
    assert c.post(f"{OPS}/matches/tasks/{cancel_tid}/cancel", headers=h_a).json()["data"]["status"] == "cancelled"
    assert c.post(f"{OPS}/matches/tasks/{cancel_tid}/retry", headers=h_a).json()["data"]["status"] == "queued"

    # 2. 基于匹配结果创建线索 -> 指派经理人(触发通知) -> 阶段流转 -> 转为项目
    r_lead = c.post(
        f"{OPS}/leads",
        headers=h_a,
        json={
            "sourceType": "bidirectional_match",
            "sourceId": task_id,
            "achievementId": env["ach_id"],
            "demandId": env["dmd_id"],
            "priority": "high",
            "summary": "固态电解质材料供需转化线索",
        },
    )
    assert r_lead.status_code == 200, r_lead.text
    lead_id = r_lead.json()["data"]["id"]

    # R2 安全规则禁止 bidirectional_match 携带 recommendationId，AI 归因线索必须走
    # cooperation_intent + 已核验归因记录；此条用于验证漏斗的 aiAttributed 统计。
    r_ai_lead = c.post(
        f"{OPS}/leads",
        headers=h_a,
        json={
            "sourceType": "cooperation_intent",
            "sourceId": env["coop_id"],
            "achievementId": env["ach_id"],
            "priority": "normal",
            "summary": "合作意向 AI 归因转化线索",
        },
    )
    assert r_ai_lead.status_code == 200, r_ai_lead.text
    assert r_ai_lead.json()["data"]["attributionChannel"] == "ai_recommendation"

    r_assign = c.post(
        f"{OPS}/leads/{lead_id}/assign",
        headers=h_a,
        json={"managerUserId": env["mgr_b_id"]},
    )
    assert r_assign.status_code == 200, r_assign.text
    lead_ver = r_assign.json()["data"]["version"]
    assert r_assign.json()["data"]["managerUserId"] == env["mgr_b_id"]

    # 验证 mgr_b 收到站内提醒
    with db.get_cursor() as cur:
        cur.execute(
            "SELECT 1 FROM notification_inbox WHERE recipient_user_id = %s AND event_type = 'transfer_lead.assigned'",
            (env["mgr_b_id"],),
        )
        assert cur.fetchone() is not None

    r_trans = c.post(
        f"{OPS}/leads/{lead_id}/transition",
        headers=h_a,
        json={"toStage": "contacted", "note": "已联系需求方技术负责人", "version": lead_ver},
    )
    assert r_trans.status_code == 200, r_trans.text

    r_conv = c.post(
        f"{OPS}/leads/{lead_id}/convert-project",
        headers=h_a,
        json={"title": "固态电解质中试转化项目", "contractAmountWan": 320.0},
    )
    assert r_conv.status_code == 200, r_conv.text
    proj_id = r_conv.json()["data"]["id"]

    # 3. 里程碑 CRUD 与项目状态推进
    r_ms = c.post(
        f"{OPS}/projects/{proj_id}/milestones",
        headers=h_a,
        json={"title": "签署技术开发协议", "deliverableSummary": "盖章版合同"},
    )
    assert r_ms.status_code == 200
    ms_id = r_ms.json()["data"]["id"]

    assert (
        c.patch(f"{OPS}/milestones/{ms_id}", headers=h_a, json={"status": "completed"}).json()["data"]["status"]
        == "completed"
    )
    assert (
        c.post(f"{OPS}/projects/{proj_id}/status", headers=h_a, json={"status": "diligence"}).json()["data"]["status"]
        == "diligence"
    )

    # 4. 通知偏好读写
    r_pref = c.put(
        f"{OPS}/notification-preferences",
        headers=h_a,
        json={
            "allowMatchAlerts": True,
            "allowFollowupReminders": True,
            "dailyCap": 15,
            "quietHoursStart": 23,
            "quietHoursEnd": 7,
        },
    )
    assert r_pref.status_code == 200
    assert r_pref.json()["data"]["dailyCap"] == 15
    assert c.get(f"{OPS}/notification-preferences", headers=h_a).json()["data"]["quietHoursStart"] == 23

    # 5. 真实漏斗统计（曝光、点击、线索、合作、项目均为真实非零统计）
    r_funnel = c.get(f"{OPS}/funnel", headers=h_a)
    assert r_funnel.status_code == 200, r_funnel.text
    funnel = r_funnel.json()["data"]
    assert funnel["total"]["exposure"] >= 1
    assert funnel["total"]["click"] >= 1
    assert funnel["total"]["lead"] >= 1
    assert funnel["total"]["cooperation"] >= 1
    assert funnel["total"]["project"] >= 1
    assert funnel["aiAttributed"]["lead"] >= 1
    assert funnel["dataSources"]["exposure"] == "available"
    assert funnel["dataSources"]["click"] == "available"
