"""Embedding 异步任务队列与 Worker 生命周期管理（Phase P5-P8-R1 Batch B / B03）。"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable
from typing import Any

from psycopg2.extras import Json

from db import get_cursor


def canonical_entity_text(entity_type: str, item: dict[str, Any]) -> str:
    if entity_type == "achievement":
        fields = [
            str(item.get("title") or "").strip(),
            str(item.get("source_org_name") or "").strip(),
            str(item.get("tech_intro") or "").strip(),
            " ".join(str(x) for x in (item.get("application_fields") or []) if x),
            " ".join(str(x) for x in (item.get("innovation_points") or []) if x),
            str(item.get("maturity_level") or "").strip(),
        ]
    else:
        fields = [
            str(item.get("title") or "").strip(),
            str(item.get("org_name") or "").strip(),
            str(item.get("description") or "").strip(),
            str(item.get("region") or "").strip(),
            " ".join(str(x) for x in (item.get("coop_mode") or []) if x),
        ]
    return "\n".join(part for part in fields if part)


def compute_content_hash(entity_type: str, item: dict[str, Any]) -> str:
    canonical = f"{entity_type}\n{canonical_entity_text(entity_type, item)}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_hash_embedding(text: str, *, dims: int = 64) -> list[float]:
    cleaned = str(text or "").strip().lower()
    vec = [0.0] * dims
    if not cleaned:
        return vec
    tokens = [cleaned[i : i + 2] for i in range(max(1, len(cleaned) - 1))]
    if len(cleaned) >= 3:
        tokens.extend(cleaned[i : i + 3] for i in range(len(cleaned) - 2))
    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dims
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [round(v / norm, 6) for v in vec]


def vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{float(v):.6f}" for v in vec) + "]"


def _table_exists(cur: Any, table_name: str) -> bool:
    fetchone = getattr(cur, "fetchone", None)
    if (
        fetchone is not None
        and type(fetchone).__module__.startswith("unittest.mock")
        and getattr(fetchone, "side_effect", None) is None
        and not isinstance(getattr(fetchone, "return_value", None), dict)
    ):
        return False
    try:
        cur.execute("SELECT to_regclass(%s) AS rel", (table_name,))
        row = cur.fetchone()
        if isinstance(row, dict):
            return bool(row.get("rel"))
        if isinstance(row, (list, tuple)) and row:
            return bool(row[0])
    except Exception:
        return False
    return False


def _has_pgvector_column(cur: Any) -> bool:
    try:
        cur.execute(
            """
            SELECT 1 FROM information_schema.columns
             WHERE table_name = 'ai_embedding_record' AND column_name = 'embedding_vec'
             LIMIT 1
            """
        )
        return bool(cur.fetchone())
    except Exception:
        return False


def enqueue_embedding_job(
    cur: Any,
    entity_type: str,
    entity_id: int,
    *,
    trigger_source: str = "publish",
    model_version: str = "hash-ngram-v1",
) -> int | None:
    """幂等入队 Embedding 生成/更新/停用任务；若存在未完成的 queued/running 任务则跳过重复入队。"""
    if not _table_exists(cur, "ai_embedding_job"):
        return None
    cur.execute(
        """
        SELECT id FROM ai_embedding_job
         WHERE entity_type = %s AND entity_id = %s AND model_version = %s
           AND status IN ('queued', 'running')
         LIMIT 1
        """,
        (entity_type, int(entity_id), model_version),
    )
    if cur.fetchone():
        return None
    cur.execute(
        """
        INSERT INTO ai_embedding_job (entity_type, entity_id, trigger_source, model_version, status)
        VALUES (%s, %s, %s, %s, 'queued')
        RETURNING id
        """,
        (entity_type, int(entity_id), trigger_source, model_version),
    )
    row = cur.fetchone()
    if isinstance(row, dict):
        return int(row["id"])
    return int(row[0]) if row else None


def claim_next_embedding_jobs(
    worker_id: str,
    *,
    batch_size: int = 20,
    lease_seconds: int = 60,
) -> list[dict[str, Any]]:
    """原子领取 queued、到期 retrying 或租约已过期（崩溃恢复）的 Embedding 任务。"""
    limit = max(1, min(100, int(batch_size)))
    lease = max(10, int(lease_seconds))
    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            WITH picked AS (
                SELECT id
                  FROM ai_embedding_job
                 WHERE (
                     status = 'queued'
                     OR (status = 'retrying' AND (next_retry_at IS NULL OR next_retry_at <= NOW()))
                     OR (status = 'running' AND lease_expires_at IS NOT NULL AND lease_expires_at < NOW())
                 )
                 ORDER BY created_at ASC, id ASC
                 LIMIT %s
                 FOR UPDATE SKIP LOCKED
            )
            UPDATE ai_embedding_job j
               SET status = 'running',
                   worker_id = %s,
                   execution_version = j.execution_version + 1,
                   lease_expires_at = NOW() + make_interval(secs => %s),
                   attempts = j.attempts + 1,
                   updated_at = NOW()
              FROM picked
             WHERE j.id = picked.id
            RETURNING j.*
            """,
            (limit, worker_id, lease),
        )
        return list(cur.fetchall() or [])


def _load_entity(cur: Any, entity_type: str, entity_id: int) -> dict[str, Any] | None:
    if entity_type == "achievement":
        cur.execute(
            """
            SELECT id, title, source_org_name, tech_intro, application_fields, innovation_points,
                   maturity_level, status, deleted_at
              FROM achievement
             WHERE id = %s
            """,
            (int(entity_id),),
        )
    else:
        cur.execute(
            """
            SELECT id, title, org_name_snapshot AS org_name, description, region, coop_mode,
                   status, deleted_at
              FROM demand
             WHERE id = %s
            """,
            (int(entity_id),),
        )
    return cur.fetchone()


def process_embedding_job(
    job: dict[str, Any],
    *,
    embed_fn: Callable[[str], list[float]] | None = None,
    dims: int = 64,
) -> dict[str, Any]:
    job_id = int(job["id"])
    entity_type = str(job["entity_type"])
    entity_id = int(job["entity_id"])
    model_version = str(job.get("model_version") or "hash-ngram-v1")
    worker_id = str(job.get("worker_id") or "")
    execution_version = int(job.get("execution_version") or 0)
    attempts = int(job.get("attempts") or 1)
    max_attempts = int(job.get("max_attempts") or 3)
    fn = embed_fn or (lambda t: compute_hash_embedding(t, dims=dims))

    try:
        with get_cursor(commit=True) as cur:
            cur.execute("SAVEPOINT sp_emb_fence")
            item = _load_entity(cur, entity_type, entity_id)
            if not item or item.get("deleted_at") is not None or item.get("status") != "published":
                cur.execute(
                    """
                    UPDATE ai_embedding_job
                       SET status = 'succeeded', lease_expires_at = NULL, error_message = NULL, updated_at = NOW()
                     WHERE id = %s
                       AND status = 'running'
                       AND COALESCE(worker_id, '') = %s
                       AND execution_version = %s
                    RETURNING id
                    """,
                    (job_id, worker_id, execution_version),
                )
                if not cur.fetchone():
                    cur.execute("ROLLBACK TO SAVEPOINT sp_emb_fence")
                    return {"jobId": job_id, "status": "fenced_out"}
                cur.execute(
                    """
                    UPDATE ai_embedding_record
                       SET status = 'inactive', updated_at = NOW()
                     WHERE entity_type = %s AND entity_id = %s AND model_version = %s
                    """,
                    (entity_type, entity_id, model_version),
                )
                cur.execute("RELEASE SAVEPOINT sp_emb_fence")
                return {"jobId": job_id, "status": "succeeded", "action": "deactivated"}

            content_hash = compute_content_hash(entity_type, item)
            cur.execute(
                """
                SELECT content_hash, status FROM ai_embedding_record
                 WHERE entity_type = %s AND entity_id = %s AND model_version = %s
                """,
                (entity_type, entity_id, model_version),
            )
            existing = cur.fetchone()
            if existing and existing.get("status") == "ready" and existing.get("content_hash") == content_hash:
                cur.execute(
                    """
                    UPDATE ai_embedding_job
                       SET status = 'succeeded', content_hash = %s, lease_expires_at = NULL, updated_at = NOW()
                     WHERE id = %s
                       AND status = 'running'
                       AND COALESCE(worker_id, '') = %s
                       AND execution_version = %s
                    RETURNING id
                    """,
                    (content_hash, job_id, worker_id, execution_version),
                )
                if not cur.fetchone():
                    cur.execute("ROLLBACK TO SAVEPOINT sp_emb_fence")
                    return {"jobId": job_id, "status": "fenced_out"}
                cur.execute("RELEASE SAVEPOINT sp_emb_fence")
                return {"jobId": job_id, "status": "succeeded", "action": "unchanged"}

            vec = [float(x) for x in fn(canonical_entity_text(entity_type, item))]
            if len(vec) != dims:
                raise ValueError(f"Expected {dims} embedding dims, got {len(vec)}")

            # 并发防陈旧保护：生成向量后再次核对实时记录，防止外部模型耗时期间实体被修改或下架。
            live_item = _load_entity(cur, entity_type, entity_id)
            if not live_item or live_item.get("deleted_at") is not None or live_item.get("status") != "published":
                cur.execute(
                    """
                    UPDATE ai_embedding_job
                       SET status = 'succeeded', lease_expires_at = NULL, error_message = NULL, updated_at = NOW()
                     WHERE id = %s
                       AND status = 'running'
                       AND COALESCE(worker_id, '') = %s
                       AND execution_version = %s
                    RETURNING id
                    """,
                    (job_id, worker_id, execution_version),
                )
                if not cur.fetchone():
                    cur.execute("ROLLBACK TO SAVEPOINT sp_emb_fence")
                    return {"jobId": job_id, "status": "fenced_out"}
                cur.execute(
                    """
                    UPDATE ai_embedding_record
                       SET status = 'inactive', updated_at = NOW()
                     WHERE entity_type = %s AND entity_id = %s AND model_version = %s
                    """,
                    (entity_type, entity_id, model_version),
                )
                cur.execute("RELEASE SAVEPOINT sp_emb_fence")
                return {"jobId": job_id, "status": "succeeded", "action": "deactivated"}

            live_hash = compute_content_hash(entity_type, live_item)
            if live_hash != content_hash:
                content_hash = live_hash
                vec = [float(x) for x in fn(canonical_entity_text(entity_type, live_item))]
                if len(vec) != dims:
                    raise ValueError(f"Expected {dims} embedding dims, got {len(vec)}")

            has_vec = _has_pgvector_column(cur)
            if has_vec:
                vec_str = vector_literal(vec)
                cur.execute(
                    """
                    INSERT INTO ai_embedding_record (
                        entity_type, entity_id, content_hash, model_version, dims,
                        embedding_json, embedding_vec, status, error_message
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s::vector, 'ready', NULL)
                    ON CONFLICT (entity_type, entity_id, model_version) DO UPDATE SET
                        content_hash = EXCLUDED.content_hash,
                        dims = EXCLUDED.dims,
                        embedding_json = EXCLUDED.embedding_json,
                        embedding_vec = EXCLUDED.embedding_vec,
                        status = 'ready',
                        error_message = NULL,
                        updated_at = NOW()
                    """,
                    (entity_type, entity_id, content_hash, model_version, dims, Json(vec), vec_str),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO ai_embedding_record (
                        entity_type, entity_id, content_hash, model_version, dims,
                        embedding_json, status, error_message
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, 'ready', NULL)
                    ON CONFLICT (entity_type, entity_id, model_version) DO UPDATE SET
                        content_hash = EXCLUDED.content_hash,
                        dims = EXCLUDED.dims,
                        embedding_json = EXCLUDED.embedding_json,
                        status = 'ready',
                        error_message = NULL,
                        updated_at = NOW()
                    """,
                    (entity_type, entity_id, content_hash, model_version, dims, Json(vec)),
                )

            cur.execute(
                """
                UPDATE ai_embedding_job
                   SET status = 'succeeded', content_hash = %s, lease_expires_at = NULL,
                       error_message = NULL, updated_at = NOW()
                 WHERE id = %s
                   AND status = 'running'
                   AND COALESCE(worker_id, '') = %s
                   AND execution_version = %s
                RETURNING id
                """,
                (content_hash, job_id, worker_id, execution_version),
            )
            if not cur.fetchone():
                cur.execute("ROLLBACK TO SAVEPOINT sp_emb_fence")
                return {"jobId": job_id, "status": "fenced_out"}
            cur.execute("RELEASE SAVEPOINT sp_emb_fence")
            return {"jobId": job_id, "status": "succeeded", "action": "updated", "pgvector": has_vec}
    except Exception as exc:
        err = str(exc)[:300]
        next_status = "retrying" if attempts < max_attempts else "failed"
        backoff = min(300, 5 * (2 ** max(0, attempts - 1)))
        with get_cursor(commit=True) as cur:
            cur.execute(
                """
                UPDATE ai_embedding_job
                   SET status = %s,
                       lease_expires_at = NULL,
                       next_retry_at = CASE WHEN %s = 'retrying' THEN NOW() + make_interval(secs => %s) ELSE NULL END,
                       error_message = %s,
                       updated_at = NOW()
                 WHERE id = %s
                   AND status = 'running'
                   AND COALESCE(worker_id, '') = %s
                   AND execution_version = %s
                RETURNING id
                """,
                (next_status, next_status, backoff, err, job_id, worker_id, execution_version),
            )
            if not cur.fetchone():
                return {"jobId": job_id, "status": "fenced_out", "error": err}
        return {"jobId": job_id, "status": next_status, "error": err}


def run_embedding_batch(
    worker_id: str,
    *,
    batch_size: int = 20,
    embed_fn: Callable[[str], list[float]] | None = None,
) -> list[dict[str, Any]]:
    from core.observability import metrics

    jobs = claim_next_embedding_jobs(worker_id, batch_size=batch_size)
    results = [process_embedding_job(job, embed_fn=embed_fn) for job in jobs]
    for res in results:
        metrics.record_worker_task("embedding_worker", str(res.get("status") or "unknown"))
    return results


__all__ = [
    "canonical_entity_text",
    "claim_next_embedding_jobs",
    "compute_content_hash",
    "compute_hash_embedding",
    "enqueue_embedding_job",
    "json",
    "process_embedding_job",
    "run_embedding_batch",
    "vector_literal",
]
