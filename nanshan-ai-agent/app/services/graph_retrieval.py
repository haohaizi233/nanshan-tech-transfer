"""知识图谱增强召回适配器（Phase P5-P8-R2 Batch A 加固）。"""

from __future__ import annotations

import contextlib
from typing import Any

from app.services.retrieval_diagnostics import (
    RetrievalErrorCode,
    RetrievalPermissionError,
    classify_db_error,
    record_channel_event,
)


def query_graph_augmented_recall(
    cur: Any,
    *,
    entity_type: str,
    seed_ids: list[int],
    max_hops: int = 2,
    limit: int = 10,
    max_edges: int = 200,
    max_neighbors_per_node: int = 25,
    statement_timeout_ms: int = 1500,
) -> tuple[list[dict[str, Any]], bool]:
    """沿 v_ai_public_kg_edge（或 review_status='approved' 边表）做有界多跳召回；权限异常必须显式抛出。"""
    clean_seeds = sorted({int(x) for x in (seed_ids or []) if int(x) > 0})[:20]
    if not clean_seeds or entity_type not in ("achievement", "demand"):
        return [], False

    try:
        cur.execute("SELECT to_regclass('v_ai_public_kg_edge') AS vrel, to_regclass('kg_relation_edge') AS trel")
        rel_row = cur.fetchone()
        if isinstance(rel_row, dict):
            has_view = bool(rel_row.get("vrel"))
            has_table = bool(rel_row.get("trel"))
        elif isinstance(rel_row, (list, tuple)) and len(rel_row) >= 2:
            has_view = bool(rel_row[0])
            has_table = bool(rel_row[1])
        else:
            has_view = False
            has_table = False
    except Exception as exc:
        code = classify_db_error(exc)
        record_channel_event("graph", status="error", error_code=code, detail=type(exc).__name__)
        if code == RetrievalErrorCode.PERMISSION_DENIED:
            raise RetrievalPermissionError("graph", str(exc)) from exc
        raise

    if not has_view and not has_table:
        record_channel_event("graph", status="disabled", error_code=RetrievalErrorCode.CHANNEL_DISABLED, detail="kg_edge_missing")
        return [], False

    edge_source = "v_ai_public_kg_edge" if has_view else "kg_relation_edge"
    active_filter = "" if has_view else "AND e.status = 'active'"
    hops = max(1, min(3, int(max_hops)))
    edge_budget = max(1, min(500, int(max_edges)))
    result_limit = max(1, min(int(limit) * 2, int(max_neighbors_per_node) * 2, edge_budget))
    seed_set = set(clean_seeds)

    try:
        with contextlib.suppress(Exception):
            cur.execute(f"SET LOCAL statement_timeout = '{max(100, int(statement_timeout_ms))}ms'")
        cur.execute(
            f"""
            WITH RECURSIVE seeds AS (
                SELECT unnest(%s::bigint[]) AS entity_id
            ),
            graph_walk(node_type, node_id, depth, visited_edges) AS (
                SELECT %s::varchar(32), s.entity_id, 0, ARRAY[]::bigint[]
                  FROM seeds s
                UNION ALL
                SELECT CASE
                           WHEN e.src_type = g.node_type AND e.src_id = g.node_id THEN e.dst_type
                           ELSE e.src_type
                       END AS next_type,
                       CASE
                           WHEN e.src_type = g.node_type AND e.src_id = g.node_id THEN e.dst_id
                           ELSE e.src_id
                       END AS next_id,
                       g.depth + 1,
                       g.visited_edges || e.id
                  FROM graph_walk g
                  JOIN {edge_source} e
                    ON (
                        (e.src_type = g.node_type AND e.src_id = g.node_id)
                        OR (e.dst_type = g.node_type AND e.dst_id = g.node_id)
                    )
                 WHERE g.depth < %s
                   AND e.review_status = 'approved'
                   {active_filter}
                   AND NOT (e.src_type = e.dst_type AND e.src_id = e.dst_id)
                   AND NOT (e.id = ANY(g.visited_edges))
                   AND cardinality(g.visited_edges) < %s
            )
            SELECT node_id AS entity_id, MIN(depth) AS min_hop, COUNT(*) AS path_count
              FROM graph_walk
             WHERE node_type = %s
               AND depth > 0
             GROUP BY node_id
             ORDER BY MIN(depth) ASC, COUNT(*) DESC, node_id ASC
             LIMIT %s
            """,
            (clean_seeds, entity_type, hops, edge_budget, entity_type, result_limit),
        )
    except Exception as exc:
        code = classify_db_error(exc)
        record_channel_event("graph", status="error", error_code=code, detail=type(exc).__name__)
        if code == RetrievalErrorCode.PERMISSION_DENIED:
            raise RetrievalPermissionError("graph", str(exc)) from exc
        raise

    rows = cur.fetchall() or []
    ranked: list[dict[str, Any]] = []
    for row in rows:
        eid = int(row["entity_id"] if isinstance(row, dict) else row[0])
        if eid in seed_set:
            continue
        min_hop = int(row["min_hop"] if isinstance(row, dict) else row[1])
        path_count = int(row["path_count"] if isinstance(row, dict) else row[2])
        score = round(path_count / max(1, min_hop), 4)
        ranked.append(
            {
                "entityId": eid,
                "entityType": entity_type,
                "graphScore": score,
                "minHop": min_hop,
                "pathCount": path_count,
            }
        )
    ranked.sort(key=lambda x: (-x["graphScore"], x["minHop"], x["entityId"]))
    return ranked[: max(1, int(limit))], True
