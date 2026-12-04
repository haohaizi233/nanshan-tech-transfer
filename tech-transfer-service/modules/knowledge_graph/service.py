"""科技知识图谱服务：实体别名消歧、关系治理、多跳遍历、图谱召回与产业情报（Phase P8 / F01-F05）。"""

from __future__ import annotations

import re
from collections import deque
from datetime import UTC, datetime
from typing import Any

from core.errors import bad_request, not_found
from db import get_cursor
from modules.audit.service import record as audit_record

VALID_ENTITY_TYPES = {"achievement", "demand", "institution", "inventor", "technology"}
VALID_RELATION_SOURCES = {"confirmed_fact", "rule_inferred", "ai_suggested"}
VALID_REVIEW_STATUSES = {"pending", "approved", "rejected"}

_CORP_SUFFIX_RE = re.compile(r"(有限公司|股份有限公司|研究院|研究所|实验室|中心)$")
_NOISE_RE = re.compile(r"[\s\-_·.,，。()（）\[\]【】]+")


def normalize_entity_name(name: str) -> str:
    cleaned = _NOISE_RE.sub("", str(name or "").strip().lower())
    cleaned = _CORP_SUFFIX_RE.sub("", cleaned)
    return cleaned


def resolve_entity_alias(name: str, alias_map: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    norm = normalize_entity_name(name)
    if not norm:
        return None
    if norm in alias_map:
        return alias_map[norm]
    for k, val in alias_map.items():
        if normalize_entity_name(k) == norm:
            return val
    return None


def upsert_entity_alias(actor: dict[str, Any], body: dict[str, Any], request_id: str | None = None) -> dict[str, Any]:
    entity_type = str(body.get("entityType") or "").strip()
    if entity_type not in VALID_ENTITY_TYPES:
        raise bad_request("不支持的实体类型")
    entity_id = int(body.get("entityId") or 0)
    canonical_name = str(body.get("canonicalName") or "").strip()[:200]
    alias_name = str(body.get("aliasName") or "").strip()[:200]
    if entity_id <= 0 or not canonical_name or not alias_name:
        raise bad_request("entityId、canonicalName 和 aliasName 不能为空")
    source = str(body.get("source") or "confirmed_fact").strip()
    if source not in VALID_RELATION_SOURCES:
        raise bad_request("非法关系来源")

    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO kg_entity_alias (entity_type, entity_id, canonical_name, alias_name, source)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (entity_type, alias_name)
            DO UPDATE SET entity_id = EXCLUDED.entity_id,
                          canonical_name = EXCLUDED.canonical_name,
                          source = EXCLUDED.source
            RETURNING *
            """,
            (entity_type, entity_id, canonical_name, alias_name, source),
        )
        row = cur.fetchone()
        audit_record(
            "kg.alias.upsert",
            "kg_entity_alias",
            resource_id=row["id"],
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"entityType": entity_type, "entityId": entity_id, "aliasName": alias_name},
            request_id=request_id,
            cur=cur,
        )
    return {
        "id": row["id"],
        "entityType": row["entity_type"],
        "entityId": row["entity_id"],
        "canonicalName": row["canonical_name"],
        "aliasName": row["alias_name"],
        "source": row["source"],
    }


def upsert_relation_edge(actor: dict[str, Any], body: dict[str, Any], request_id: str | None = None) -> dict[str, Any]:
    src_type = str(body.get("srcType") or "").strip()
    dst_type = str(body.get("dstType") or "").strip()
    relation_type = str(body.get("relationType") or "").strip()[:48]
    src_id = int(body.get("srcId") or 0)
    dst_id = int(body.get("dstId") or 0)
    if src_type not in VALID_ENTITY_TYPES or dst_type not in VALID_ENTITY_TYPES:
        raise bad_request("不支持的图谱节点类型")
    if src_id <= 0 or dst_id <= 0 or not relation_type:
        raise bad_request("srcId、dstId 与 relationType 不能为空")

    relation_source = str(body.get("relationSource") or "confirmed_fact").strip()
    if relation_source not in VALID_RELATION_SOURCES:
        raise bad_request("relationSource 必须为 confirmed_fact / rule_inferred / ai_suggested")

    confidence = max(0.0, min(1.0, float(body.get("confidence", 1.0))))
    # AI 建议边必须先进入待审状态，绝不能自动作为已确认事实生效
    review_status = "pending" if relation_source == "ai_suggested" else "approved"
    evidence_note = str(body.get("evidenceNote") or "")[:1000]

    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO kg_relation_edge (
                src_type, src_id, relation_type, dst_type, dst_id,
                relation_source, confidence, review_status, evidence_note
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (src_type, src_id, relation_type, dst_type, dst_id)
            DO UPDATE SET relation_source = EXCLUDED.relation_source,
                          confidence = EXCLUDED.confidence,
                          review_status = EXCLUDED.review_status,
                          evidence_note = EXCLUDED.evidence_note,
                          updated_at = NOW()
            RETURNING *
            """,
            (
                src_type,
                src_id,
                relation_type,
                dst_type,
                dst_id,
                relation_source,
                confidence,
                review_status,
                evidence_note,
            ),
        )
        row = cur.fetchone()
        audit_record(
            "kg.edge.upsert",
            "kg_relation_edge",
            resource_id=row["id"],
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"relationSource": relation_source, "reviewStatus": review_status},
            request_id=request_id,
            cur=cur,
        )
    return {
        "id": row["id"],
        "srcType": row["src_type"],
        "srcId": row["src_id"],
        "relationType": row["relation_type"],
        "dstType": row["dst_type"],
        "dstId": row["dst_id"],
        "relationSource": row["relation_source"],
        "confidence": float(row["confidence"]),
        "reviewStatus": row["review_status"],
    }


def review_relation_edge(
    actor: dict[str, Any],
    edge_id: int,
    decision: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    if decision not in {"approved", "rejected"}:
        raise bad_request("审核结论必须为 approved 或 rejected")
    with get_cursor(commit=True) as cur:
        cur.execute(
            "UPDATE kg_relation_edge SET review_status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (decision, int(edge_id)),
        )
        row = cur.fetchone()
        if not row:
            raise not_found("图谱关系边不存在")
        audit_record(
            "kg.edge.review",
            "kg_relation_edge",
            resource_id=row["id"],
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"decision": decision},
            request_id=request_id,
            cur=cur,
        )
    return {"id": row["id"], "reviewStatus": row["review_status"]}


def traverse_graph(
    edges: list[dict[str, Any]],
    start_node: tuple[str, int],
    *,
    max_hops: int = 2,
    include_unapproved: bool = False,
    allowed_nodes: set[tuple[str, int]] | None = None,
) -> dict[str, Any]:
    """2-3 跳 BFS 子图遍历，支持权限过滤与未核验 AI 边隔离。"""
    hops_limit = max(1, min(3, int(max_hops)))
    visited: dict[tuple[str, int], int] = {start_node: 0}
    queue: deque[tuple[str, int, int]] = deque([(start_node[0], start_node[1], 0)])
    out_edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, int, str, str, int]] = set()

    while queue:
        cur_type, cur_id, depth = queue.popleft()
        if depth >= hops_limit:
            continue
        for edge in edges:
            rev = edge.get("review_status") or edge.get("reviewStatus") or "approved"
            if not include_unapproved and rev != "approved":
                continue
            s_node = (edge.get("src_type") or edge.get("srcType"), int(edge.get("src_id") or edge.get("srcId")))
            d_node = (edge.get("dst_type") or edge.get("dstType"), int(edge.get("dst_id") or edge.get("dstId")))
            rel = edge.get("relation_type") or edge.get("relationType") or "related_to"
            if s_node == (cur_type, cur_id):
                nxt = d_node
            elif d_node == (cur_type, cur_id):
                nxt = s_node
            else:
                continue

            if allowed_nodes is not None and nxt not in allowed_nodes:
                continue

            ekey = (s_node[0], s_node[1], rel, d_node[0], d_node[1])
            if ekey not in seen_edges:
                seen_edges.add(ekey)
                out_edges.append(
                    {
                        "srcType": s_node[0],
                        "srcId": s_node[1],
                        "relationType": rel,
                        "dstType": d_node[0],
                        "dstId": d_node[1],
                        "relationSource": edge.get("relation_source") or edge.get("relationSource") or "confirmed_fact",
                        "confidence": float(edge.get("confidence", 1.0)),
                        "reviewStatus": rev,
                    }
                )
            if nxt not in visited:
                visited[nxt] = depth + 1
                queue.append((nxt[0], nxt[1], depth + 1))

    nodes = [
        {"entityType": k[0], "entityId": k[1], "hop": h}
        for k, h in sorted(visited.items(), key=lambda x: (x[1], x[0][0], x[0][1]))
    ]
    return {
        "startNode": {"entityType": start_node[0], "entityId": start_node[1]},
        "hops": hops_limit,
        "nodes": nodes,
        "edges": out_edges,
    }


def query_subgraph_db(
    start_type: str,
    start_id: int,
    *,
    max_hops: int = 2,
    include_unapproved: bool = False,
) -> dict[str, Any]:
    if start_type not in VALID_ENTITY_TYPES:
        raise bad_request("不支持的节点类型")
    hops_limit = max(1, min(3, int(max_hops)))
    status_filter = "" if include_unapproved else "AND e.review_status = 'approved'"

    with get_cursor() as cur:
        cur.execute(
            f"""
            WITH RECURSIVE graph_walk(src_type, src_id, relation_type, dst_type, dst_id, relation_source, confidence, review_status, depth) AS (
                SELECT e.src_type, e.src_id, e.relation_type, e.dst_type, e.dst_id,
                       e.relation_source, e.confidence, e.review_status, 1
                  FROM kg_relation_edge e
                 WHERE ((e.src_type = %s AND e.src_id = %s) OR (e.dst_type = %s AND e.dst_id = %s))
                   {status_filter}
                UNION
                SELECT e.src_type, e.src_id, e.relation_type, e.dst_type, e.dst_id,
                       e.relation_source, e.confidence, e.review_status, g.depth + 1
                  FROM kg_relation_edge e
                  JOIN graph_walk g
                    ON (e.src_type = g.dst_type AND e.src_id = g.dst_id)
                    OR (e.dst_type = g.src_type AND e.dst_id = g.src_id)
                 WHERE g.depth < %s {status_filter}
            )
            SELECT DISTINCT src_type, src_id, relation_type, dst_type, dst_id, relation_source, confidence, review_status
              FROM graph_walk
             LIMIT 200
            """,
            (start_type, int(start_id), start_type, int(start_id), hops_limit),
        )
        rows = cur.fetchall() or []
    return traverse_graph(rows, (start_type, int(start_id)), max_hops=hops_limit, include_unapproved=include_unapproved)


def graph_augmented_recall(
    edges: list[dict[str, Any]],
    seed_nodes: list[tuple[str, int]],
    *,
    target_type: str = "achievement",
    max_hops: int = 2,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """图谱增强召回适配器：仅采信 approved 边，按跳数衰减打分并保留路径来源。"""
    scores: dict[int, dict[str, Any]] = {}
    for seed in seed_nodes:
        sub = traverse_graph(edges, seed, max_hops=max_hops, include_unapproved=False)
        for node in sub["nodes"]:
            if node["entityType"] != target_type or node["hop"] == 0:
                continue
            eid = int(node["entityId"])
            hop = int(node["hop"])
            val = round(1.0 / hop, 4)
            entry = scores.setdefault(
                eid,
                {"entityId": eid, "entityType": target_type, "graphScore": 0.0, "minHop": hop, "seedCount": 0},
            )
            entry["graphScore"] = round(entry["graphScore"] + val, 4)
            entry["minHop"] = min(entry["minHop"], hop)
            entry["seedCount"] += 1

    ranked = sorted(scores.values(), key=lambda x: (-x["graphScore"], x["minHop"], x["entityId"]))
    return ranked[: max(1, int(limit))]


def build_industry_intelligence(
    records: list[dict[str, Any]],
    *,
    scope_label: str = "平台已发布成果与需求",
    period_label: str = "近90天",
) -> dict[str, Any]:
    """产业供需情报统计：显式附带覆盖范围、周期、统计口径与数据时效免责声明。"""
    by_domain: dict[str, dict[str, Any]] = {}
    for rec in records:
        domain = str(rec.get("domain") or "未分类").strip() or "未分类"
        kind = str(rec.get("kind") or "").strip()
        bucket = by_domain.setdefault(
            domain,
            {"domain": domain, "achievementCount": 0, "demandCount": 0, "gapIndex": 0},
        )
        if kind == "achievement":
            bucket["achievementCount"] += 1
        elif kind == "demand":
            bucket["demandCount"] += 1

    domains = []
    for item in by_domain.values():
        item["gapIndex"] = item["demandCount"] - item["achievementCount"]
        domains.append(item)
    domains.sort(key=lambda x: (-x["gapIndex"], -x["demandCount"], x["domain"]))

    return {
        "generatedAt": datetime.now(UTC).isoformat(),
        "domains": domains,
        "disclaimer": {
            "coverageScope": scope_label,
            "period": period_label,
            "definition": "gapIndex = demandCount - achievementCount；仅统计当前库内有效记录，不代表全市场真实体量。",
            "freshnessNote": "实时聚合当前数据库快照，外部行业宏观数据未接入。",
        },
    }
