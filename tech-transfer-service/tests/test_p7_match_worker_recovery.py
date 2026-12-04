"""Phase P5-P8-R1 Batch C: 真实 PostgreSQL 双向匹配 Worker 认领、租约恢复、重试失败与通知门控测试。"""

from __future__ import annotations

import uuid

import pytest
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

import db
from core.password import hash_password
from modules.admin.service import review_achievement
from modules.transfer_ops.match_worker import (
    claim_next_match_tasks,
    enqueue_match_task_for_publish,
    process_match_task,
    run_match_worker_once,
)
from modules.transfer_ops.service import dispatch_transfer_notification
from tests.test_migrations_fresh_replay import PG_DSN
from tests.test_migrations_fresh_replay import fresh_db as fresh_db
from tests.test_migrations_fresh_replay import migrated_db as migrated_db


def _seed_user(cur, username: str) -> int:
    uid = int(uuid.uuid4().hex[:12], 16)
    cur.execute("INSERT INTO app_user (id, user_no, status) VALUES (%s, %s, 'active')", (uid, username))
    cur.execute(
        "INSERT INTO user_credential (user_id, username, password_hash, password_configured) VALUES (%s, %s, %s, TRUE)",
        (uid, username, hash_password("WorkerTest123!")),
    )
    return uid


@pytest.fixture
def match_worker_pg(migrated_db, monkeypatch):
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute(
            "INSERT INTO institution (kind, name, status) VALUES ('platform', '南山研究院', 'active') RETURNING id"
        )
        org_id = cur.fetchone()[0]
        admin_id = _seed_user(cur, f"mw_admin_{uuid.uuid4().hex[:8]}")
        ach_owner_id = _seed_user(cur, f"mw_ach_{uuid.uuid4().hex[:8]}")
        dmd_owner_id = _seed_user(cur, f"mw_dmd_{uuid.uuid4().hex[:8]}")

        cur.execute(
            """
            INSERT INTO admin_user_role (user_id, role_code, data_scope, status)
            VALUES (%s, 'super_admin', 'all', 'active')
            """,
            (admin_id,),
        )

        # 待审核成果：审核通过后应自动入队双向匹配任务
        cur.execute(
            """
            INSERT INTO achievement (title, tech_intro, status, org_id, owner_user_id, created_by_user_id, version)
            VALUES ('高精度光学传感器检测算法', '用于半导体晶圆缺陷视觉检测与定位', 'pending_review', %s, %s, %s, 1)
            RETURNING id
            """,
            (org_id, ach_owner_id, ach_owner_id),
        )
        ach_id = cur.fetchone()[0]

        # 已发布需求：应被双向匹配命中
        cur.execute(
            """
            INSERT INTO demand (title, description, region, status, org_id, owner_user_id, created_by_user_id)
            VALUES ('半导体晶圆缺陷视觉检测系统需求', '寻找高精度光学传感器检测算法合作方', '深圳南山', 'published', %s, %s, %s)
            RETURNING id
            """,
            (org_id, dmd_owner_id, dmd_owner_id),
        )
        dmd_id = cur.fetchone()[0]

    pool_dsn = f"{PG_DSN.rsplit('/', 1)[0]}/{migrated_db.info.dbname}"
    pool = ThreadedConnectionPool(1, 4, pool_dsn, cursor_factory=RealDictCursor)
    monkeypatch.setattr(db, "_pool", pool)
    try:
        yield {
            "db": migrated_db,
            "org_id": org_id,
            "admin_id": admin_id,
            "ach_owner_id": ach_owner_id,
            "dmd_owner_id": dmd_owner_id,
            "ach_id": ach_id,
            "dmd_id": dmd_id,
        }
    finally:
        pool.closeall()


def test_publish_triggers_match_worker_and_notifies(match_worker_pg):
    env = match_worker_pg
    admin_actor = {"userId": env["admin_id"], "userNo": "mw_admin", "isSuperAdmin": True, "permissions": ["*"]}

    res = review_achievement(admin_actor, env["ach_id"], {"_action": "approve", "version": 1})
    assert res["status"] == "published"

    with db.get_cursor() as cur:
        cur.execute(
            "SELECT * FROM bidirectional_match_task WHERE source_type = 'achievement' AND source_id = %s",
            (env["ach_id"],),
        )
        queued = cur.fetchone()
        assert queued is not None
        assert queued["status"] == "queued"

    summary = run_match_worker_once("worker-c01")
    assert summary["claimed"] == 1
    assert summary["completed"] == 1
    assert summary["failed"] == 0

    with db.get_cursor() as cur:
        cur.execute("SELECT * FROM bidirectional_match_task WHERE id = %s", (queued["id"],))
        done = cur.fetchone()
        assert done["status"] == "completed"
        assert done["matched_count"] >= 1
        assert any(item["targetId"] == env["dmd_id"] for item in done["results_json"])

        cur.execute(
            """
            SELECT * FROM notification_inbox
             WHERE recipient_user_id = %s AND event_type = 'bidirectional_match.completed'
            """,
            (env["ach_owner_id"],),
        )
        inbox_row = cur.fetchone()
        assert inbox_row is not None


def test_match_worker_stale_lease_recovery_and_max_attempts_failure(match_worker_pg):
    env = match_worker_pg
    with db.get_cursor(commit=True) as cur:
        cur.execute("UPDATE achievement SET status = 'published' WHERE id = %s", (env["ach_id"],))
        task_id = enqueue_match_task_for_publish(
            cur,
            "achievement",
            env["ach_id"],
            org_id=env["org_id"],
            actor_user_id=env["ach_owner_id"],
        )
        assert task_id is not None

        # 模拟旧 Worker 认领后崩溃、租约已过期
        cur.execute(
            """
            UPDATE bidirectional_match_task
               SET status = 'running',
                   worker_id = 'dead-worker',
                   attempts = 1,
                   max_attempts = 2,
                   lease_expires_at = NOW() - INTERVAL '120 seconds'
             WHERE id = %s
            """,
            (task_id,),
        )

    claimed = claim_next_match_tasks("recovery-worker", limit=5, lease_seconds=60)
    assert len(claimed) == 1
    assert claimed[0]["id"] == task_id
    assert claimed[0]["attempts"] == 2

    def _boom(_task):
        raise RuntimeError("simulated worker crash")

    failed_row = process_match_task(claimed[0], fail_injector=_boom)
    assert failed_row["status"] == "failed"
    assert "RuntimeError: simulated worker crash" in (failed_row.get("error_message") or "")


def test_dispatch_transfer_notification_respects_preferences_and_dedupe(match_worker_pg):
    env = match_worker_pg
    uid = env["ach_owner_id"]
    with db.get_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO notification_preference (
                user_id, allow_match_alerts, allow_followup_reminders, daily_cap, quiet_hours_start, quiet_hours_end
            )
            VALUES (%s, TRUE, FALSE, 2, 22, 6)
            """,
            (uid,),
        )
        # 1. 勿扰时段拦截
        ok, reason = dispatch_transfer_notification(
            cur,
            uid,
            alert_category="match_alert",
            event_type="bidirectional_match.completed",
            source_type="achievement",
            source_id=env["ach_id"],
            title="静默测试",
            event_key="k-quiet",
            current_hour=23,
        )
        assert (ok, reason) == (False, "quiet_hours")

        # 2. 关闭跟进提醒拦截
        ok, reason = dispatch_transfer_notification(
            cur,
            uid,
            alert_category="followup_reminder",
            event_type="transfer_lead.assigned",
            source_type="transfer_lead",
            source_id=1,
            title="跟进测试",
            event_key="k-optout",
            current_hour=10,
        )
        assert (ok, reason) == (False, "opted_out_followup_reminders")

        # 3. 正常发送 + 去重
        ok1, r1 = dispatch_transfer_notification(
            cur,
            uid,
            alert_category="match_alert",
            event_type="bidirectional_match.completed",
            source_type="achievement",
            source_id=env["ach_id"],
            title="正常提醒1",
            event_key="k-dedupe",
            current_hour=10,
        )
        assert (ok1, r1) == (True, "dispatched")

        ok2, r2 = dispatch_transfer_notification(
            cur,
            uid,
            alert_category="match_alert",
            event_type="bidirectional_match.completed",
            source_type="achievement",
            source_id=env["ach_id"],
            title="正常提醒2",
            event_key="k-dedupe",
            current_hour=10,
        )
        assert (ok2, r2) == (False, "duplicate_event")
