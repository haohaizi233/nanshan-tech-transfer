"""Phase P5-P8-R1 Batch B (B02/B04): 真实 PostgreSQL + pgvector 近邻检索与 HNSW 索引集成测试。"""

from __future__ import annotations

import importlib.util
import sys
import uuid
from pathlib import Path

from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

import db
from modules.ai.embedding_worker import (
    claim_next_embedding_jobs,
    compute_hash_embedding,
    enqueue_embedding_job,
    process_embedding_job,
)
from tests.test_migrations_fresh_replay import PG_DSN
from tests.test_migrations_fresh_replay import fresh_db as fresh_db
from tests.test_migrations_fresh_replay import migrated_db as migrated_db


def _load_pgvector_module():
    agent_root = Path(__file__).resolve().parents[2] / "nanshan-ai-agent"
    path = agent_root / "app" / "services" / "pgvector_retrieval.py"
    spec = importlib.util.spec_from_file_location("agent_pgvector_retrieval", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["agent_pgvector_retrieval"] = mod
    # pgvector_retrieval.py 使用绝对导入 app.services.*；必须让 ai-agent 包优先于
    # tech-transfer-service/app.py（模块而非包），并在加载后恢复现场避免污染其它测试。
    saved_app = {
        name: sys.modules.get(name)
        for name in ("app", "app.services", "app.runtime_trace", "app.services.retrieval_diagnostics")
    }
    sys.path.insert(0, str(agent_root))
    for name in saved_app:
        sys.modules.pop(name, None)
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(str(agent_root))
        for name, cached in saved_app.items():
            sys.modules.pop(name, None)
            if cached is not None:
                sys.modules[name] = cached
    return mod


def test_pgvector_extension_hnsw_and_nearest_neighbor_query(migrated_db, monkeypatch):
    pgvec = _load_pgvector_module()
    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
        assert cur.fetchone() is not None, "CI Postgres service must have pgvector extension enabled"

        cur.execute(
            "SELECT indexname FROM pg_indexes WHERE tablename = 'ai_embedding_record' AND indexname = 'idx_ai_embedding_vec_hnsw'"
        )
        assert cur.fetchone() is not None, "HNSW index idx_ai_embedding_vec_hnsw must exist"

        uid = int(uuid.uuid4().hex[:12], 16)
        cur.execute("INSERT INTO app_user (id, user_no, status) VALUES (%s, %s, 'active')", (uid, f"pgv_{uid}"))
        cur.execute(
            """
            INSERT INTO achievement (title, tech_intro, status, owner_user_id, created_by_user_id)
            VALUES ('高精度工业机器视觉缺陷检测系统', '机器视觉亚像素缺陷检测', 'published', %s, %s),
                   ('未发布内部量子计算草稿', '内部预研机器视觉', 'draft', %s, %s)
            RETURNING id
            """,
            (uid, uid, uid, uid),
        )
        ach_pub, ach_draft = [r[0] for r in cur.fetchall()]
        enqueue_embedding_job(cur, "achievement", ach_pub, trigger_source="test")
        enqueue_embedding_job(cur, "achievement", ach_draft, trigger_source="test")

    pool_dsn = f"{PG_DSN.rsplit('/', 1)[0]}/{migrated_db.info.dbname}"
    pool = ThreadedConnectionPool(1, 4, pool_dsn, cursor_factory=RealDictCursor)
    monkeypatch.setattr(db, "_pool", pool)
    try:
        jobs = claim_next_embedding_jobs("test-pgvec-worker", batch_size=10)
        assert len(jobs) == 2
        res_by_id = {j["entity_id"]: process_embedding_job(j) for j in jobs}
        assert res_by_id[ach_pub]["action"] == "updated"
        assert res_by_id[ach_pub]["pgvector"] is True
        assert res_by_id[ach_draft]["action"] == "deactivated"

        q_vec = compute_hash_embedding("工业机器视觉缺陷检测")
        with db.get_cursor() as cur:
            assert pgvec.pgvector_available(cur) is True
            hits, used_pgvector = pgvec.query_pgvector_nearest(
                cur,
                entity_type="achievement",
                query_vector=q_vec,
                min_similarity=0.05,
            )
        assert used_pgvector is True
        hit_ids = [h["entity_id"] for h in hits]
        assert ach_pub in hit_ids
        assert ach_draft not in hit_ids
    finally:
        if not pool.closed:
            pool.closeall()
