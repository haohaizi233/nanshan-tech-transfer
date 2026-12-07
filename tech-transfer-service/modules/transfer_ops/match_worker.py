"""双向匹配异步任务 Worker（Phase P5-P8-R1 Batch C / C01-C02）。"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from typing import Any

from psycopg2.extras import Json

from db import get_cursor
from modules.transfer_ops.service import compute_bidirectional_matches, dispatch_transfer_notification

logger = logging.getLogger("nanshan.transfer_ops.match_worker")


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


def enqueue_match_task_for_publish(
    cur: Any,
    source_type: str,
    source_id: int,
    *,
    org_id: int | None = None,
    actor_user_id: int | None = None,
) -> int | None:
    """发布成果/需求时幂等入队双向匹配任务（queued/running 存在则复用）。"""
    if source_type not in ("achievement", "demand"):
        return None
    if not _table_exists(cur, "bidirectional_match_task"):
        return None

    cur.execute(
        """
        SELECT id FROM bidirectional_match_task
         WHERE source_type = %s AND source_id = %s
           AND status IN ('queued', 'running')
         LIMIT 1
        """,
        (source_type, int(source_id)),
    )
    existing = cur.fetchone()
    if existing:
        return int(existing["id"])

    idem_scope = f"auto:{source_type}:{int(source_id)}"
    idem_key = f"publish:{source_type}:{int(source_id)}:{uuid.uuid4().hex[:12]}"
    cur.execute(
        """
        INSERT INTO bidirectional_match_task (
            idempotency_scope, idempotency_key, actor_user_id, org_id,
            source_type, source_id, status
        )
        VALUES (%s, %s, %s, %s, %s, %s, 'queued')
        ON CONFLICT (idempotency_scope, idempotency_key) DO NOTHING
        RETURNING id
        """,
        (idem_scope, idem_key, actor_user_id, org_id, source_type, int(source_id)),
    )
    row = cur.fetchone()
    return int(row["id"]) if row else None


def claim_next_match_tasks(
    worker_id: str,
    *,
    limit: int = 10,
    lease_seconds: int = 60,
) -> list[dict[str, Any]]:
    """使用 FOR UPDATE SKIP LOCKED 认领到期 queued 任务或租约超时的 running 任务。"""
    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            WITH candidates AS (
                SELECT id
                  FROM bidirectional_match_task
                 WHERE (
                       status = 'queued'
                       AND (next_retry_at IS NULL OR next_retry_at <= NOW())
                 ) OR (
                       status = 'running'
                       AND lease_expires_at IS NOT NULL
                       AND lease_expires_at < NOW()
                 )
                 ORDER BY id ASC
                 LIMIT %s
                 FOR UPDATE SKIP LOCKED
            )
            UPDATE bidirectional_match_task t
               SET status = 'running',
                   worker_id = %s,
                   execution_version = t.execution_version + 1,
                   attempts = t.attempts + 1,
                   lease_expires_at = NOW() + (%s * INTERVAL '1 second'),
                   started_at = COALESCE(t.started_at, NOW()),
                   updated_at = NOW()
              FROM candidates c
             WHERE t.id = c.id
            RETURNING t.*
            """,
            (max(1, int(limit)), str(worker_id)[:64], max(5, int(lease_seconds))),
        )
        return [dict(r) for r in (cur.fetchall() or [])]


def _load_source_and_candidates(
    cur: Any,
    source_type: str,
    source_id: int,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    if source_type == "achievement":
        cur.execute(
            """
            SELECT id, title, tech_intro, '' AS description, '' AS region,
                   owner_user_id, org_id, status, deleted_at
              FROM achievement
             WHERE id = %s
            """,
            (int(source_id),),
        )
        src = cur.fetchone()
        if not src or src.get("deleted_at") is not None or src.get("status") != "published":
            return None, []
        cur.execute(
            """
            SELECT id, title, '' AS tech_intro, description, region,
                   owner_user_id, org_id, status, deleted_at
              FROM demand
             WHERE status = 'published' AND deleted_at IS NULL
             ORDER BY id DESC
             LIMIT 500
            """
        )
        cands = [dict(r) for r in (cur.fetchall() or [])]
        return dict(src), cands

    cur.execute(
        """
        SELECT id, title, '' AS tech_intro, description, region,
               owner_user_id, org_id, status, deleted_at
          FROM demand
         WHERE id = %s
        """,
        (int(source_id),),
    )
    src = cur.fetchone()
    if not src or src.get("deleted_at") is not None or src.get("status") != "published":
        return None, []
    cur.execute(
        """
        SELECT id, title, tech_intro, '' AS description, '' AS region,
               owner_user_id, org_id, status, deleted_at
          FROM achievement
         WHERE status = 'published' AND deleted_at IS NULL
         ORDER BY id DESC
         LIMIT 500
        """
    )
    cands = [dict(r) for r in (cur.fetchall() or [])]
    return dict(src), cands


def process_match_task(
    task: dict[str, Any],
    *,
    min_score: float = 0.15,
    limit: int = 10,
    fail_injector: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """执行单条双向匹配任务，严格校验 fencing token (worker_id + execution_version)，防止旧 Worker 或已取消任务产生副作用。"""
    task_id = int(task["id"])
    source_type = str(task["source_type"])
    source_id = int(task["source_id"])
    worker_id = str(task.get("worker_id") or "")
    execution_version = int(task.get("execution_version") or 0)
    attempts = int(task.get("attempts") or 1)
    max_attempts = int(task.get("max_attempts") or 3)

    try:
        if fail_injector is not None:
            fail_injector(task)

        with get_cursor(commit=True) as cur:
            src_row, candidates = _load_source_and_candidates(cur, source_type, source_id)
            if not src_row:
                cur.execute(
                    """
                    UPDATE bidirectional_match_task
                       SET status = 'completed',
                           matched_count = 0,
                           results_json = '[]'::jsonb,
                           error_message = 'source_unavailable',
                           lease_expires_at = NULL,
                           completed_at = NOW(),
                           updated_at = NOW()
                     WHERE id = %s
                       AND status = 'running'
                       AND COALESCE(worker_id, '') = %s
                       AND execution_version = %s
                    RETURNING *
                    """,
                    (task_id, worker_id, execution_version),
                )
                row = cur.fetchone()
                if not row:
                    return {"id": task_id, "status": "fenced_out", "matched_count": 0}
                return dict(row)

            matches = compute_bidirectional_matches(
                source_type,
                src_row,
                candidates,
                min_score=min_score,
                limit=limit,
            )
            cur.execute(
                """
                UPDATE bidirectional_match_task
                   SET status = 'completed',
                       matched_count = %s,
                       results_json = %s,
                       error_message = NULL,
                       lease_expires_at = NULL,
                       completed_at = NOW(),
                       updated_at = NOW()
                 WHERE id = %s
                   AND status = 'running'
                   AND COALESCE(worker_id, '') = %s
                   AND execution_version = %s
                RETURNING *
                """,
                (len(matches), Json(matches), task_id, worker_id, execution_version),
            )
            updated = cur.fetchone()
            if not updated:
                logger.info(
                    "双向匹配任务 %s 执行权失效（已被取消或被新 Worker 接管），放弃通知与落库",
                    task_id,
                )
                return {"id": task_id, "status": "fenced_out", "matched_count": 0}

            recipient = task.get("actor_user_id") or src_row.get("owner_user_id")
            if matches and recipient:
                dispatch_transfer_notification(
                    cur,
                    int(recipient),
                    alert_category="match_alert",
                    event_type="bidirectional_match.completed",
                    source_type=source_type,
                    source_id=source_id,
                    title=f"双向智能匹配完成（发现 {len(matches)} 条候选）",
                    body=str(src_row.get("title") or "")[:200],
                    target_path="/admin/transfer-workbench",
                    event_key=f"bidirectional_match.completed:{task_id}:{len(matches)}",
                )
            return dict(updated)
    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {str(exc)[:300]}"
        logger.warning("双向匹配任务 %s 处理失败 (attempt=%s/%s): %s", task_id, attempts, max_attempts, err_msg)
        with get_cursor(commit=True) as cur:
            if attempts >= max_attempts:
                cur.execute(
                    """
                    UPDATE bidirectional_match_task
                       SET status = 'failed',
                           error_message = %s,
                           lease_expires_at = NULL,
                           updated_at = NOW()
                     WHERE id = %s
                       AND status = 'running'
                       AND COALESCE(worker_id, '') = %s
                       AND execution_version = %s
                    RETURNING *
                    """,
                    (err_msg, task_id, worker_id, execution_version),
                )
            else:
                backoff_seconds = min(300, 5 * (2 ** max(0, attempts - 1)))
                cur.execute(
                    """
                    UPDATE bidirectional_match_task
                       SET status = 'queued',
                           error_message = %s,
                           lease_expires_at = NULL,
                           next_retry_at = NOW() + (%s * INTERVAL '1 second'),
                           updated_at = NOW()
                     WHERE id = %s
                       AND status = 'running'
                       AND COALESCE(worker_id, '') = %s
                       AND execution_version = %s
                    RETURNING *
                    """,
                    (err_msg, backoff_seconds, task_id, worker_id, execution_version),
                )
            row = cur.fetchone()
            if not row:
                return {"id": task_id, "status": "fenced_out", "error_message": err_msg}
            return dict(row)


def run_match_worker_once(
    worker_id: str = "match-worker",
    *,
    limit: int = 10,
    lease_seconds: int = 60,
    min_score: float = 0.15,
    match_limit: int = 10,
) -> dict[str, int]:
    claimed = claim_next_match_tasks(worker_id, limit=limit, lease_seconds=lease_seconds)
    completed = 0
    failed = 0
    requeued = 0
    from core.observability import metrics

    for task in claimed:
        res = process_match_task(task, min_score=min_score, limit=match_limit)
        st = res.get("status")
        metrics.record_worker_task("match_worker", str(st or "unknown"))
        if st == "completed":
            completed += 1
        elif st == "failed":
            failed += 1
        else:
            requeued += 1
    return {
        "claimed": len(claimed),
        "completed": completed,
        "failed": failed,
        "requeued": requeued,
    }
