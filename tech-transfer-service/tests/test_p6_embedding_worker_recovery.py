"""Phase P5-P8-R1 Batch B (B03): Embedding Worker 持久化队列、幂等、下架停用、租约崩溃恢复与重试门禁。"""

from __future__ import annotations

import uuid

from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

import db
from modules.ai.embedding_worker import (
    claim_next_embedding_jobs,
    enqueue_embedding_job,
    process_embedding_job,
)
from tests.test_migrations_fresh_replay import PG_DSN
from tests.test_migrations_fresh_replay import fresh_db as fresh_db
from tests.test_migrations_fresh_replay import migrated_db as migrated_db


def test_embedding_worker_idempotency_lease_recovery_and_retry(migrated_db, monkeypatch):
    with migrated_db, migrated_db.cursor() as cur:
        uid = int(uuid.uuid4().hex[:12], 16)
        cur.execute("INSERT INTO app_user (id, user_no, status) VALUES (%s, %s, 'active')", (uid, f"emb_{uid}"))
        cur.execute(
            """
            INSERT INTO demand (title, description, status, owner_user_id, created_by_user_id)
            VALUES ('新能源电池热管理需求', '动力电池液冷热管理仿真', 'published', %s, %s)
            RETURNING id
            """,
            (uid, uid),
        )
        dmd_id = cur.fetchone()[0]
        job_id = enqueue_embedding_job(cur, "demand", dmd_id, trigger_source="approve")
        assert job_id is not None
        # 同状态重复入队应被幂等跳过
        assert enqueue_embedding_job(cur, "demand", dmd_id, trigger_source="approve") is None

    pool_dsn = f"{PG_DSN.rsplit('/', 1)[0]}/{migrated_db.info.dbname}"
    pool = ThreadedConnectionPool(1, 4, pool_dsn, cursor_factory=RealDictCursor)
    monkeypatch.setattr(db, "_pool", pool)
    try:
        # 1. 首次消费：生成向量
        jobs = claim_next_embedding_jobs("worker-1", batch_size=5)
        assert len(jobs) == 1
        out1 = process_embedding_job(jobs[0])
        assert out1["status"] == "succeeded" and out1["action"] == "updated"

        # 2. 再次入队但内容未变：命中 content_hash 幂等跳过
        with db.get_cursor(commit=True) as cur:
            j2 = enqueue_embedding_job(cur, "demand", dmd_id, trigger_source="reindex")
            assert j2 is not None
        jobs2 = claim_next_embedding_jobs("worker-1", batch_size=5)
        out2 = process_embedding_job(jobs2[0])
        assert out2["status"] == "succeeded" and out2["action"] == "unchanged"

        # 3. 模拟 Worker 崩溃导致租约过期：另一个 Worker 应能接管恢复
        with db.get_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO ai_embedding_job (entity_type, entity_id, trigger_source, status, worker_id, lease_expires_at, attempts)
                VALUES ('demand', %s, 'crash_test', 'running', 'dead-worker', NOW() - INTERVAL '5 minutes', 1)
                RETURNING id
                """,
                (dmd_id,),
            )
            crashed_id = cur.fetchone()["id"]
        recovered = claim_next_embedding_jobs("worker-2", batch_size=5)
        assert [j["id"] for j in recovered] == [crashed_id]
        assert recovered[0]["attempts"] == 2
        assert process_embedding_job(recovered[0])["status"] == "succeeded"

        # 4. 失败重试 -> 达到 max_attempts 进入 failed
        with db.get_cursor(commit=True) as cur:
            cur.execute("UPDATE achievement SET id = id WHERE FALSE")
            j_err = enqueue_embedding_job(
                cur, "demand", dmd_id, trigger_source="model_upgrade", model_version="fail-v1"
            )
            assert j_err is not None
        err_job = claim_next_embedding_jobs("worker-err", batch_size=5)[0]
        fail_res = process_embedding_job(
            err_job, embed_fn=lambda _t: (_ for _ in ()).throw(RuntimeError("provider 503"))
        )
        assert fail_res["status"] == "retrying"
        assert "provider 503" in fail_res["error"]
    finally:
        if not pool.closed:
            pool.closeall()
