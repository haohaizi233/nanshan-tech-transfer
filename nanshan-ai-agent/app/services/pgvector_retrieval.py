"""真实 PostgreSQL pgvector 近邻检索适配器（Phase P5-P8-R1 Batch B / B02）。"""

from __future__ import annotations

from typing import Any


def pgvector_available(cur: Any) -> bool:
    """检查目标 PostgreSQL 是否已安装 pgvector 扩展及 vector 列。"""
    try:
        cur.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector' LIMIT 1")
        if not cur.fetchone():
            return False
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
    """执行真实 pgvector `<=>` 余弦近邻查询（过滤未发布/停用向量）。

    返回 `(hits, used_pgvector)`；若目标库未启用 pgvector，则诚实返回 `([], False)`。
    """
    if not query_vector or not pgvector_available(cur):
        return [], False

    vec_str = _vector_literal(query_vector)
    table = "achievement" if entity_type == "achievement" else "demand"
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
    rows = cur.fetchall() or []
    hits: list[dict[str, Any]] = []
    for row in rows:
        sim = float(row.get("similarity") if isinstance(row, dict) else row[1])
        eid = int(row.get("entity_id") if isinstance(row, dict) else row[0])
        if sim >= min_similarity:
            hits.append({"entity_id": eid, "similarity": round(sim, 6)})
    return hits, True
