"""知识图谱增强召回适配器（Phase P5-P8-R1 Batch D / D04）。"""

from __future__ import annotations

from typing import Any


def query_graph_augmented_recall(
    cur: Any,
    *,
    entity_type: str,
    seed_ids: list[int],
    max_hops: int = 2,
    limit: int = 10,
) -> tuple[list[dict[str, Any]], bool]:
    """仅沿 review_status='approved' 的无自环关系边做有界多跳召回，按跳数衰减打分。"""
    clean_seeds = sorted({int(x) for x in (seed_ids or []) if int(x) > 0})[:20]
    if not clean_seeds or entity_type not in ("achievement", "demand"):
        return [], False

    try:
        cur.execute("SELECT to_regclass('kg_relation_edge') AS rel")
        rel_row = cur.fetchone()
        has_table = bool(rel_row.get("rel") if isinstance(rel_row, dict) else (rel_row[0] if rel_row else False))
    except Exception:
        return [], False
    if not has_table:
        return [], False

    hops = max(1, min(3, int(max_hops)))
    seed_set = set(clean_seeds)

    cur.execute(
        """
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
              JOIN kg_relation_edge e
                ON (
                    (e.src_type = g.node_type AND e.src_id = g.node_id)
                    OR (e.dst_type = g.node_type AND e.dst_id = g.node_id)
                )
             WHERE g.depth < %s
               AND e.review_status = 'approved'
               AND NOT (e.src_type = e.dst_type AND e.src_id = e.dst_id)
               AND NOT (e.id = ANY(g.visited_edges))
        )
        SELECT node_id AS entity_id, MIN(depth) AS min_hop, COUNT(*) AS path_count
          FROM graph_walk
         WHERE node_type = %s
           AND depth > 0
         GROUP BY node_id
         ORDER BY MIN(depth) ASC, COUNT(*) DESC, node_id ASC
         LIMIT %s
        """,
        (clean_seeds, entity_type, hops, entity_type, max(1, int(limit) * 2)),
    )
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
