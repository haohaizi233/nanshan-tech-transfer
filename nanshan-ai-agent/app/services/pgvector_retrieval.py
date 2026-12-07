"""真实 PostgreSQL pgvector 近邻检索适配器（Phase P5-P8-R2 Batch A 加固）。"""

from __future__ import annotations

from typing import Any

from app.services.retrieval_diagnostics import (
    RetrievalErrorCode,
    RetrievalPermissionError,
    classify_db_error,
    record_channel_event,
)


def _has_view(cur: Any, view_name: str) -> bool:
    cur.execute("SELECT to_regclass(%s) AS rel", (view_name,))
    row = cur.fetchone()
    return bool(row.get("rel") if isinstance(row, dict) else (row[0] if row else False))


def pgvector_available(cur: Any) -> bool:
    """检查目标 PostgreSQL 是否已安装 pgvector 扩展及 vector 列。权限拒绝异常必须显式抛出。"""
    try:
        cur.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector' LIMIT 1")
        if not cur.fetchone():
            record_channel_event("pgvector", status="disabled", error_code=RetrievalErrorCode.CHANNEL_DISABLED, detail="vector_extension_missing")
            return False
        cur.execute(
            """
            SELECT 1 FROM information_schema.columns
             WHERE table_name = 'ai_embedding_record' AND column_name = 'embedding_vec'
             LIMIT 1
            """
        )
        ok = bool(cur.fetchone())
        if not ok:
            record_channel_event("pgvector", status="disabled", error_code=RetrievalErrorCode.CHANNEL_DISABLED, detail="embedding_vec_column_missing")
        return ok
    except Exception as exc:
        code = classify_db_error(exc)
        record_channel_event("pgvector", status="error", error_code=code, detail=type(exc).__name__)
        if code == RetrievalErrorCode.PERMISSION_DENIED:
            raise RetrievalPermissionError("pgvector", str(exc)) from exc
        raise


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{float(v):.6f}" for v in vec) + "]"


def query_pgvector_nearest(
    cur: Any,
    *,
    entity_type: str,
    query_vector: list[float],
    model_version: str = "hash-ngram-v1",
    limit: int = 30,
    min_similarity: float = 0.15,
) -> tuple[list[dict[str, Any]], bool]:
    """执行真实 pgvector `<=>` 余弦近邻查询（优先读取 v_ai_public_embedding 安全视图，禁止静默吞掉权限错误）。"""
    if not query_vector:
        return [], False
    if not pgvector_available(cur):
        return [], False

    vec_str = _vector_literal(query_vector)
    table = "achievement" if entity_type == "achievement" else "demand"
    use_view = _has_view(cur, "v_ai_public_embedding")

    try:
        if use_view:
            cur.execute(
                """
                SELECT r.entity_id,
                       1.0 - (r.embedding_vec <=> %s::vector) AS similarity
                  FROM v_ai_public_embedding r
                 WHERE r.entity_type = %s
                   AND r.model_version = %s
                   AND r.embedding_vec IS NOT NULL
                 ORDER BY r.embedding_vec <=> %s::vector ASC
                 LIMIT %s
                """,
                (vec_str, entity_type, model_version, vec_str, max(1, int(limit))),
            )
        else:
            cur.execute(
                f"""
                SELECT r.entity_id,
                       1.0 - (r.embedding_vec <=> %s::vector) AS similarity
                  FROM ai_embedding_record r
                  JOIN {table} t ON t.id = r.entity_id
                 WHERE r.entity_type = %s
                   AND r.model_version = %s
                   AND r.status = 'ready'
                   AND r.embedding_vec IS NOT NULL
                   AND t.status = 'published'
                   AND t.deleted_at IS NULL
                 ORDER BY r.embedding_vec <=> %s::vector ASC
                 LIMIT %s
                """,
                (vec_str, entity_type, model_version, vec_str, max(1, int(limit))),
            )
    except Exception as exc:
        code = classify_db_error(exc)
        record_channel_event("pgvector", status="error", error_code=code, detail=type(exc).__name__)
        if code == RetrievalErrorCode.PERMISSION_DENIED:
            raise RetrievalPermissionError("pgvector", str(exc)) from exc
        raise

    rows = cur.fetchall() or []
    hits: list[dict[str, Any]] = []
    for row in rows:
        sim = float(row.get("similarity") if isinstance(row, dict) else row[1])
        eid = int(row.get("entity_id") if isinstance(row, dict) else row[0])
        if sim >= min_similarity:
            hits.append({"entity_id": eid, "similarity": round(sim, 6)})
    return hits, True
