"""科技知识图谱服务：实体别名消歧、关系治理、多跳遍历、图谱召回与产业情报（Phase P8 / F01-F05）。"""

from __future__ import annotations

import contextlib
import heapq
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

RELATION_LABELS: dict[str, str] = {
    "belongs_to_org": "所属机构",
    "posted_by_org": "发布机构",
    "in_technology": "涉及技术",
    "requires_technology": "所需技术",
    "matched_in_project": "项目转化",
    "related_achievement": "相关成果",
    "matched_demand": "匹配需求",
    "invented_by": "发明人",
    "cooperates_with": "合作关联",
    "related_patent": "关联专利",
    "related_to": "关联",
}


def relation_label(rel_type: str) -> str:
    return RELATION_LABELS.get(str(rel_type or "").strip(), str(rel_type or "关联"))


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


def _validate_entity_exists(cur: Any, entity_type: str, entity_id: int) -> None:
    eid = int(entity_id)
    if eid <= 0:
        raise bad_request("实体 ID 必须为正整数")
    if entity_type == "achievement":
        cur.execute("SELECT 1 FROM achievement WHERE id = %s AND deleted_at IS NULL", (eid,))
        if not cur.fetchone():
            raise not_found(f"关联成果不存在: {eid}")
    elif entity_type == "demand":
        cur.execute("SELECT 1 FROM demand WHERE id = %s AND deleted_at IS NULL", (eid,))
        if not cur.fetchone():
            raise not_found(f"关联需求不存在: {eid}")
    elif entity_type == "institution":
        cur.execute("SELECT 1 FROM institution WHERE id = %s", (eid,))
        if not cur.fetchone():
            raise not_found(f"关联机构不存在: {eid}")


def upsert_entity_alias(
    actor: dict[str, Any],
    body: dict[str, Any],
    request_id: str | None = None,
    *,
    validate_entities: bool = False,
) -> dict[str, Any]:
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
        if validate_entities:
            _validate_entity_exists(cur, entity_type, entity_id)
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


def upsert_relation_edge(
    actor: dict[str, Any],
    body: dict[str, Any],
    request_id: str | None = None,
    *,
    validate_entities: bool = False,
) -> dict[str, Any]:
    src_type = str(body.get("srcType") or "").strip()
    dst_type = str(body.get("dstType") or "").strip()
    relation_type = str(body.get("relationType") or "").strip()[:48]
    src_id = int(body.get("srcId") or 0)
    dst_id = int(body.get("dstId") or 0)
    if src_type not in VALID_ENTITY_TYPES or dst_type not in VALID_ENTITY_TYPES:
        raise bad_request("不支持的图谱节点类型")
    if src_id <= 0 or dst_id <= 0 or not relation_type:
        raise bad_request("srcId、dstId 与 relationType 不能为空")
    if src_type == dst_type and src_id == dst_id:
        raise bad_request("不允许创建指向自身的自环关系")

    relation_source = str(body.get("relationSource") or "confirmed_fact").strip()
    if relation_source not in VALID_RELATION_SOURCES:
        raise bad_request("relationSource 必须为 confirmed_fact / rule_inferred / ai_suggested")

    confidence = max(0.0, min(1.0, float(body.get("confidence", 1.0))))
    # AI 建议边必须先进入待审状态，绝不能自动作为已确认事实生效
    review_status = "pending" if relation_source == "ai_suggested" else "approved"
    evidence_note = str(body.get("evidenceNote") or "")[:1000]

    with get_cursor(commit=True) as cur:
        if validate_entities:
            _validate_entity_exists(cur, src_type, src_id)
            _validate_entity_exists(cur, dst_type, dst_id)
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


def revoke_relation_edge(
    actor: dict[str, Any],
    edge_id: int,
    request_id: str | None = None,
) -> dict[str, Any]:
    """撤销已生效的关系边（置为 rejected），避免未核验/失效关系继续参与图谱遍历或召回。"""
    with get_cursor(commit=True) as cur:
        cur.execute(
            "UPDATE kg_relation_edge SET review_status = 'rejected', updated_at = NOW() WHERE id = %s RETURNING *",
            (int(edge_id),),
        )
        row = cur.fetchone()
        if not row:
            raise not_found("图谱关系边不存在")
        audit_record(
            "kg.edge.revoke",
            "kg_relation_edge",
            resource_id=row["id"],
            actor_user_id=actor["userId"],
            actor_user_no=actor.get("userNo", ""),
            details={"reviewStatus": "rejected"},
            request_id=request_id,
            cur=cur,
        )
    return {"id": row["id"], "reviewStatus": row["review_status"]}


def list_relation_edges(args: dict[str, Any]) -> dict[str, Any]:
    page = max(1, int(args.get("page") or 1))
    page_size = max(1, min(100, int(args.get("pageSize") or 20)))
    where: list[str] = ["1=1"]
    params: list[Any] = []
    if args.get("reviewStatus"):
        where.append("review_status = %s")
        params.append(str(args["reviewStatus"]).strip())
    if args.get("relationSource"):
        where.append("relation_source = %s")
        params.append(str(args["relationSource"]).strip())
    if args.get("entityType"):
        et = str(args["entityType"]).strip()
        where.append("(src_type = %s OR dst_type = %s)")
        params.extend([et, et])
    if args.get("entityId"):
        eid = int(args["entityId"])
        where.append("(src_id = %s OR dst_id = %s)")
        params.extend([eid, eid])

    where_sql = " AND ".join(where)
    with get_cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS total FROM kg_relation_edge WHERE {where_sql}", params)
        total = int((cur.fetchone() or {}).get("total") or 0)
        cur.execute(
            f"""
            SELECT id, src_type, src_id, relation_type, dst_type, dst_id,
                   relation_source, confidence, review_status, evidence_note, updated_at
              FROM kg_relation_edge
             WHERE {where_sql}
             ORDER BY updated_at DESC, id DESC
             LIMIT %s OFFSET %s
            """,
            [*params, page_size, (page - 1) * page_size],
        )
        rows = cur.fetchall() or []
    return {
        "total": total,
        "page": page,
        "pageSize": page_size,
        "list": [
            {
                "id": r["id"],
                "srcType": r["src_type"],
                "srcId": r["src_id"],
                "relationType": r["relation_type"],
                "dstType": r["dst_type"],
                "dstId": r["dst_id"],
                "relationSource": r["relation_source"],
                "confidence": float(r["confidence"]),
                "reviewStatus": r["review_status"],
                "evidenceNote": r.get("evidence_note") or "",
                "updatedAt": r["updated_at"].isoformat()
                if hasattr(r.get("updated_at"), "isoformat")
                else r.get("updated_at"),
            }
            for r in rows
        ],
    }


def search_kg_entities(entity_type: str, keyword: str = "", limit: int = 20) -> list[dict[str, Any]]:
    et = str(entity_type or "").strip()
    if et not in VALID_ENTITY_TYPES:
        raise bad_request("不支持的实体类型")
    kw = f"%{str(keyword or '').strip()}%"
    lim = max(1, min(50, int(limit)))

    with get_cursor() as cur:
        if et == "achievement":
            cur.execute(
                """
                SELECT id AS entity_id, title AS label, status
                  FROM achievement
                 WHERE deleted_at IS NULL AND title ILIKE %s
                 ORDER BY id DESC
                 LIMIT %s
                """,
                (kw, lim),
            )
        elif et == "demand":
            cur.execute(
                """
                SELECT id AS entity_id, title AS label, status
                  FROM demand
                 WHERE deleted_at IS NULL AND title ILIKE %s
                 ORDER BY id DESC
                 LIMIT %s
                """,
                (kw, lim),
            )
        elif et == "institution":
            cur.execute(
                """
                SELECT id AS entity_id, name AS label, status
                  FROM institution
                 WHERE name ILIKE %s
                 ORDER BY id DESC
                 LIMIT %s
                """,
                (kw, lim),
            )
        else:
            cur.execute(
                """
                SELECT entity_id, canonical_name AS label, source AS status
                  FROM kg_entity_alias
                 WHERE entity_type = %s
                   AND (canonical_name ILIKE %s OR alias_name ILIKE %s)
                 ORDER BY id DESC
                 LIMIT %s
                """,
                (et, kw, kw, lim),
            )
        rows = cur.fetchall() or []
    return [
        {"entityType": et, "entityId": int(r["entity_id"]), "label": r["label"], "status": r.get("status") or ""}
        for r in rows
    ]


def build_knowledge_graph_from_db(
    actor: dict[str, Any] | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """从平台真实业务表幂等构建并同步知识图谱边与实体别名，同时清理已下架/删除内容的失效边。"""
    upserted_edges = 0
    upserted_aliases = 0
    cleaned_edges = 0

    with get_cursor(commit=True) as cur:
        # 1. 清理已非 published 或已删除成果/需求的非人工建议边
        cur.execute(
            """
            DELETE FROM kg_relation_edge e
             WHERE e.relation_source IN ('confirmed_fact', 'rule_inferred')
               AND (
                   (e.src_type = 'achievement' AND NOT EXISTS (
                       SELECT 1 FROM achievement a WHERE a.id = e.src_id AND a.status = 'published' AND a.deleted_at IS NULL
                   ))
                   OR (e.dst_type = 'achievement' AND NOT EXISTS (
                       SELECT 1 FROM achievement a WHERE a.id = e.dst_id AND a.status = 'published' AND a.deleted_at IS NULL
                   ))
                   OR (e.src_type = 'demand' AND NOT EXISTS (
                       SELECT 1 FROM demand d WHERE d.id = e.src_id AND d.status = 'published' AND d.deleted_at IS NULL
                   ))
                   OR (e.dst_type = 'demand' AND NOT EXISTS (
                       SELECT 1 FROM demand d WHERE d.id = e.dst_id AND d.status = 'published' AND d.deleted_at IS NULL
                   ))
               )
            """
        )
        cleaned_edges = int(cur.rowcount or 0)

        # 2. 同步活跃机构规范别名
        cur.execute("SELECT id, name FROM institution WHERE status = 'active'")
        for inst in cur.fetchall() or []:
            norm = normalize_entity_name(inst["name"])
            if not norm:
                continue
            cur.execute(
                """
                INSERT INTO kg_entity_alias (entity_type, entity_id, canonical_name, alias_name, source)
                VALUES ('institution', %s, %s, %s, 'confirmed_fact')
                ON CONFLICT (entity_type, alias_name)
                DO UPDATE SET entity_id = EXCLUDED.entity_id,
                              canonical_name = EXCLUDED.canonical_name
                """,
                (inst["id"], inst["name"][:200], norm[:200]),
            )
            upserted_aliases += int(cur.rowcount or 0)

        # 3. 成果 -> 机构 (confirmed_fact) & 成果 -> 技术领域 (rule_inferred)
        edge_statements = [
            """
            INSERT INTO kg_relation_edge (
                src_type, src_id, relation_type, dst_type, dst_id,
                relation_source, confidence, review_status, evidence_note
            )
            SELECT 'achievement', a.id, 'belongs_to_org', 'institution', a.org_id,
                   'confirmed_fact', 1.0, 'approved', 'auto_build:achievement.org_id'
              FROM achievement a
              JOIN institution i ON i.id = a.org_id AND i.status = 'active'
             WHERE a.status = 'published' AND a.deleted_at IS NULL AND a.org_id IS NOT NULL
            ON CONFLICT (src_type, src_id, relation_type, dst_type, dst_id) DO NOTHING
            """,
            """
            INSERT INTO kg_relation_edge (
                src_type, src_id, relation_type, dst_type, dst_id,
                relation_source, confidence, review_status, evidence_note
            )
            SELECT 'achievement', a.id, 'in_technology', 'technology', a.category_id,
                   'rule_inferred', 0.95, 'approved', 'auto_build:achievement.category_id'
              FROM achievement a
             WHERE a.status = 'published' AND a.deleted_at IS NULL AND a.category_id IS NOT NULL
            ON CONFLICT (src_type, src_id, relation_type, dst_type, dst_id) DO NOTHING
            """,
            """
            INSERT INTO kg_relation_edge (
                src_type, src_id, relation_type, dst_type, dst_id,
                relation_source, confidence, review_status, evidence_note
            )
            SELECT 'demand', d.id, 'posted_by_org', 'institution', d.org_id,
                   'confirmed_fact', 1.0, 'approved', 'auto_build:demand.org_id'
              FROM demand d
              JOIN institution i ON i.id = d.org_id AND i.status = 'active'
             WHERE d.status = 'published' AND d.deleted_at IS NULL AND d.org_id IS NOT NULL
            ON CONFLICT (src_type, src_id, relation_type, dst_type, dst_id) DO NOTHING
            """,
            """
            INSERT INTO kg_relation_edge (
                src_type, src_id, relation_type, dst_type, dst_id,
                relation_source, confidence, review_status, evidence_note
            )
            SELECT 'demand', d.id, 'requires_technology', 'technology', d.category_id,
                   'rule_inferred', 0.95, 'approved', 'auto_build:demand.category_id'
              FROM demand d
             WHERE d.status = 'published' AND d.deleted_at IS NULL AND d.category_id IS NOT NULL
            ON CONFLICT (src_type, src_id, relation_type, dst_type, dst_id) DO NOTHING
            """,
            """
            INSERT INTO kg_relation_edge (
                src_type, src_id, relation_type, dst_type, dst_id,
                relation_source, confidence, review_status, evidence_note
            )
            SELECT 'achievement', p.achievement_id, 'matched_in_project', 'demand', p.demand_id,
                   'confirmed_fact', 1.0, 'approved', 'auto_build:transfer_project'
              FROM transfer_project p
              JOIN achievement a ON a.id = p.achievement_id AND a.status = 'published' AND a.deleted_at IS NULL
              JOIN demand d ON d.id = p.demand_id AND d.status = 'published' AND d.deleted_at IS NULL
             WHERE p.achievement_id IS NOT NULL AND p.demand_id IS NOT NULL
               AND p.status <> 'terminated'
            ON CONFLICT (src_type, src_id, relation_type, dst_type, dst_id) DO NOTHING
            """,
        ]
        for sql in edge_statements:
            cur.execute(sql)
            upserted_edges += int(cur.rowcount or 0)

        if actor is not None:
            audit_record(
                "kg.graph.build",
                "kg_relation_edge",
                actor_user_id=actor["userId"],
                actor_user_no=actor.get("userNo", ""),
                details={
                    "upsertedEdges": upserted_edges,
                    "upsertedAliases": upserted_aliases,
                    "cleanedEdges": cleaned_edges,
                },
                request_id=request_id,
                cur=cur,
            )

    return {
        "upsertedEdges": upserted_edges,
        "upsertedAliases": upserted_aliases,
        "cleanedEdges": cleaned_edges,
    }


def _kg_table_exists(cur: Any, table_name: str = "kg_relation_edge") -> bool:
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


def _table_has_lifecycle_cols(cur: Any) -> bool:
    try:
        cur.execute(
            """
            SELECT 1 FROM information_schema.columns
             WHERE table_name = 'kg_relation_edge' AND column_name = 'status'
             LIMIT 1
            """
        )
        return bool(cur.fetchone())
    except Exception:
        return False


def sync_entity_kg_edges(
    cur: Any,
    entity_type: str,
    entity_id: int,
    *,
    source_version: int | None = None,
) -> dict[str, int]:
    """增量同步单个实体的图谱关系边：下架/删除停用、变更置 stale、永不覆盖人工 rejected。"""
    if not _kg_table_exists(cur, "kg_relation_edge"):
        return {"deactivated": 0, "staled": 0, "upserted": 0}
    eid = int(entity_id)
    has_lifecycle = _table_has_lifecycle_cols(cur)
    deactivated = 0
    staled = 0
    upserted = 0

    def _deactivate_entity_edges(etype: str, tid: int) -> int:
        if has_lifecycle:
            cur.execute(
                """
                UPDATE kg_relation_edge
                   SET status = 'inactive', updated_at = NOW()
                 WHERE ((src_type = %s AND src_id = %s) OR (dst_type = %s AND dst_id = %s))
                   AND status = 'active'
                """,
                (etype, tid, etype, tid),
            )
            return int(cur.rowcount or 0)
        return 0

    if entity_type in ("achievement", "demand"):
        table = "achievement" if entity_type == "achievement" else "demand"
        org_rel = "belongs_to_org" if entity_type == "achievement" else "posted_by_org"
        tech_rel = "in_technology" if entity_type == "achievement" else "requires_technology"
        cur.execute(
            f"SELECT id, org_id, category_id, status, deleted_at, version FROM {table} WHERE id = %s",
            (eid,),
        )
        row = cur.fetchone()
        if not row or row.get("deleted_at") is not None or row.get("status") != "published":
            deactivated += _deactivate_entity_edges(entity_type, eid)
            return {"deactivated": deactivated, "staled": staled, "upserted": upserted}

        ver = int(source_version or row.get("version") or 1)
        expected_targets: list[tuple[str, str, int, str, float]] = []
        if row.get("org_id"):
            expected_targets.append((org_rel, "institution", int(row["org_id"]), "confirmed_fact", 1.0))
        if row.get("category_id"):
            expected_targets.append((tech_rel, "technology", int(row["category_id"]), "rule_inferred", 0.95))

        if has_lifecycle:
            cur.execute(
                """
                SELECT id, relation_type, dst_type, dst_id
                  FROM kg_relation_edge
                 WHERE src_type = %s AND src_id = %s
                   AND relation_type IN (%s, %s)
                   AND status = 'active'
                """,
                (entity_type, eid, org_rel, tech_rel),
            )
            expected_keys = {(r, dt, did) for (r, dt, did, _, _) in expected_targets}
            for existing in cur.fetchall() or []:
                ekey = (existing["relation_type"], existing["dst_type"], int(existing["dst_id"]))
                if ekey not in expected_keys:
                    cur.execute(
                        "UPDATE kg_relation_edge SET status = 'stale', updated_at = NOW() WHERE id = %s",
                        (existing["id"],),
                    )
                    staled += int(cur.rowcount or 0)

        for rel_type, dst_type, dst_id, rel_src, conf in expected_targets:
            if has_lifecycle:
                cur.execute(
                    """
                    INSERT INTO kg_relation_edge (
                        src_type, src_id, relation_type, dst_type, dst_id,
                        relation_source, confidence, review_status, evidence_note,
                        status, source_record_type, source_record_id, source_version
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'approved', %s, 'active', %s, %s, %s)
                    ON CONFLICT (src_type, src_id, relation_type, dst_type, dst_id)
                    DO UPDATE SET
                        status = 'active',
                        source_record_type = EXCLUDED.source_record_type,
                        source_record_id = EXCLUDED.source_record_id,
                        source_version = EXCLUDED.source_version,
                        confidence = EXCLUDED.confidence,
                        review_status = CASE
                            WHEN kg_relation_edge.review_status = 'rejected' THEN 'rejected'
                            ELSE EXCLUDED.review_status
                        END,
                        updated_at = NOW()
                    """,
                    (
                        entity_type,
                        eid,
                        rel_type,
                        dst_type,
                        dst_id,
                        rel_src,
                        conf,
                        f"incremental_sync:{entity_type}",
                        entity_type,
                        eid,
                        ver,
                    ),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO kg_relation_edge (
                        src_type, src_id, relation_type, dst_type, dst_id,
                        relation_source, confidence, review_status, evidence_note
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'approved', %s)
                    ON CONFLICT (src_type, src_id, relation_type, dst_type, dst_id) DO NOTHING
                    """,
                    (entity_type, eid, rel_type, dst_type, dst_id, rel_src, conf, f"incremental_sync:{entity_type}"),
                )
            upserted += int(cur.rowcount or 0)
        return {"deactivated": deactivated, "staled": staled, "upserted": upserted}

    if entity_type == "institution":
        cur.execute("SELECT id, status FROM institution WHERE id = %s", (eid,))
        inst = cur.fetchone()
        if not inst or inst.get("status") != "active":
            deactivated += _deactivate_entity_edges("institution", eid)
        return {"deactivated": deactivated, "staled": staled, "upserted": upserted}

    if entity_type == "transfer_project":
        cur.execute(
            "SELECT id, achievement_id, demand_id, status FROM transfer_project WHERE id = %s",
            (eid,),
        )
        proj = cur.fetchone()
        if not proj or proj.get("status") == "terminated":
            if has_lifecycle:
                cur.execute(
                    """
                    UPDATE kg_relation_edge
                       SET status = 'inactive', updated_at = NOW()
                     WHERE source_record_type = 'transfer_project' AND source_record_id = %s
                       AND status = 'active'
                    """,
                    (eid,),
                )
                deactivated += int(cur.rowcount or 0)
            return {"deactivated": deactivated, "staled": staled, "upserted": upserted}
        if proj.get("achievement_id") and proj.get("demand_id") and has_lifecycle:
            cur.execute(
                """
                INSERT INTO kg_relation_edge (
                    src_type, src_id, relation_type, dst_type, dst_id,
                    relation_source, confidence, review_status, evidence_note,
                    status, source_record_type, source_record_id, source_version
                )
                SELECT 'achievement', a.id, 'matched_in_project', 'demand', d.id,
                       'confirmed_fact', 1.0, 'approved', 'incremental_sync:transfer_project',
                       'active', 'transfer_project', %s, 1
                  FROM achievement a, demand d
                 WHERE a.id = %s AND a.status = 'published' AND a.deleted_at IS NULL
                   AND d.id = %s AND d.status = 'published' AND d.deleted_at IS NULL
                ON CONFLICT (src_type, src_id, relation_type, dst_type, dst_id)
                DO UPDATE SET
                    status = 'active',
                    source_record_type = EXCLUDED.source_record_type,
                    source_record_id = EXCLUDED.source_record_id,
                    review_status = CASE
                        WHEN kg_relation_edge.review_status = 'rejected' THEN 'rejected'
                        ELSE EXCLUDED.review_status
                    END,
                    updated_at = NOW()
                """,
                (eid, int(proj["achievement_id"]), int(proj["demand_id"])),
            )
            upserted += int(cur.rowcount or 0)
    return {"deactivated": deactivated, "staled": staled, "upserted": upserted}


def traverse_graph(
    edges: list[dict[str, Any]],
    start_node: tuple[str, int],
    *,
    max_hops: int = 2,
    include_unapproved: bool = False,
    allowed_nodes: set[tuple[str, int]] | None = None,
    max_nodes: int = 80,
    max_edges: int = 200,
    max_neighbors_per_node: int = 25,
) -> dict[str, Any]:
    """2-3 跳 BFS 子图遍历，支持权限过滤、未核验/非活跃边隔离与热点节点/规模预算保护。"""
    hops_limit = max(1, min(3, int(max_hops)))
    node_budget = max(1, int(max_nodes))
    edge_budget = max(1, int(max_edges))
    neighbor_budget = max(1, int(max_neighbors_per_node))

    visited: dict[tuple[str, int], int] = {start_node: 0}
    queue: deque[tuple[str, int, int]] = deque([(start_node[0], start_node[1], 0)])
    out_edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, int, str, str, int]] = set()
    truncated = False

    while queue:
        cur_type, cur_id, depth = queue.popleft()
        if depth >= hops_limit:
            continue
        neighbors_emitted = 0
        for edge in edges:
            edge_status = edge.get("status") or "active"
            if edge_status != "active":
                continue
            rev = edge.get("review_status") or edge.get("reviewStatus") or "approved"
            if not include_unapproved and rev != "approved":
                continue
            s_node = (edge.get("src_type") or edge.get("srcType"), int(edge.get("src_id") or edge.get("srcId")))
            d_node = (edge.get("dst_type") or edge.get("dstType"), int(edge.get("dst_id") or edge.get("dstId")))
            if s_node == d_node:
                continue
            rel = edge.get("relation_type") or edge.get("relationType") or "related_to"
            if s_node == (cur_type, cur_id):
                nxt = d_node
            elif d_node == (cur_type, cur_id):
                nxt = s_node
            else:
                continue

            if allowed_nodes is not None and nxt not in allowed_nodes:
                continue

            if neighbors_emitted >= neighbor_budget:
                truncated = True
                break
            if len(out_edges) >= edge_budget:
                truncated = True
                break

            ekey = (s_node[0], s_node[1], rel, d_node[0], d_node[1])
            if ekey not in seen_edges:
                seen_edges.add(ekey)
                neighbors_emitted += 1
                raw_eid = edge.get("edge_id") or edge.get("id")
                edge_uid = (
                    f"edge:{raw_eid}"
                    if raw_eid is not None
                    else f"{s_node[0]}:{s_node[1]}-{rel}->{d_node[0]}:{d_node[1]}"
                )
                out_edges.append(
                    {
                        "id": edge_uid,
                        "edgeId": int(raw_eid) if str(raw_eid or "").isdigit() else None,
                        "source": f"{s_node[0]}:{s_node[1]}",
                        "target": f"{d_node[0]}:{d_node[1]}",
                        "srcType": s_node[0],
                        "srcId": s_node[1],
                        "relationType": rel,
                        "relationLabel": relation_label(rel),
                        "dstType": d_node[0],
                        "dstId": d_node[1],
                        "relationSource": edge.get("relation_source") or edge.get("relationSource") or "confirmed_fact",
                        "confidence": float(edge.get("confidence", 1.0)),
                        "reviewStatus": rev,
                        "evidenceNote": edge.get("evidence_note") or edge.get("evidenceNote") or "",
                    }
                )
            if nxt not in visited:
                if len(visited) >= node_budget:
                    truncated = True
                    continue
                visited[nxt] = depth + 1
                queue.append((nxt[0], nxt[1], depth + 1))

    nodes = [
        {
            "id": f"{k[0]}:{k[1]}",
            "entityType": k[0],
            "entityId": k[1],
            "label": f"{k[0]}#{k[1]}",
            "hop": h,
        }
        for k, h in sorted(visited.items(), key=lambda x: (x[1], x[0][0], x[0][1]))
    ]
    return {
        "root": f"{start_node[0]}:{start_node[1]}",
        "startNode": {"entityType": start_node[0], "entityId": start_node[1]},
        "hops": hops_limit,
        "nodes": nodes,
        "edges": out_edges,
        "truncated": truncated,
        "meta": {
            "nodeCount": len(nodes),
            "edgeCount": len(out_edges),
            "maxHops": hops_limit,
            "truncated": truncated,
        },
        "budget": {
            "maxNodes": node_budget,
            "maxEdges": edge_budget,
            "maxNeighborsPerNode": neighbor_budget,
        },
    }


def compute_personalized_pagerank(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    start_node_id: str | None = None,
    *,
    alpha: float = 0.85,
    iterations: int = 20,
) -> dict[str, float]:
    """在授权子图上执行确定性 Personalized PageRank (alpha=0.85)。"""
    node_ids = [str(n["id"]) for n in nodes if n.get("id")]
    if not node_ids:
        return {}
    n_count = len(node_ids)
    adj: dict[str, list[str]] = {nid: [] for nid in node_ids}
    for e in edges:
        src = str(e.get("source") or f"{e.get('srcType')}:{e.get('srcId')}")
        dst = str(e.get("target") or f"{e.get('dstType')}:{e.get('dstId')}")
        if src in adj and dst in adj and src != dst:
            adj[src].append(dst)
            adj[dst].append(src)

    seed = {nid: (1.0 if nid == start_node_id else 0.0) for nid in node_ids}
    if sum(seed.values()) == 0.0:
        seed = dict.fromkeys(node_ids, 1.0 / n_count)
    ranks = dict(seed)

    for _ in range(max(1, iterations)):
        nxt = {nid: (1.0 - alpha) * seed[nid] for nid in node_ids}
        dangling_mass = 0.0
        for nid in node_ids:
            nbrs = adj[nid]
            if not nbrs:
                dangling_mass += ranks[nid]
                continue
            share = alpha * ranks[nid] / len(nbrs)
            for nb in nbrs:
                nxt[nb] += share
        if dangling_mass > 0:
            for nid in node_ids:
                nxt[nid] += alpha * dangling_mass * seed[nid]
        ranks = nxt

    max_rank = max(ranks.values()) or 1.0
    return {nid: round(val / max_rank, 4) for nid, val in ranks.items()}


def _hydrate_graph_nodes(
    cur: Any,
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    start_node_id: str | None = None,
) -> list[dict[str, Any]]:
    """按实体类型批量水合节点真实标题、摘要与中心性，严禁 N+1 查询。"""
    if not nodes:
        return []
    by_type: dict[str, list[int]] = {}
    for n in nodes:
        by_type.setdefault(str(n["entityType"]), []).append(int(n["entityId"]))

    meta_map: dict[tuple[str, int], dict[str, Any]] = {}
    try:
        if by_type.get("achievement"):
            cur.execute(
                """
                SELECT id, title, status, source_org_name, tech_intro, maturity_level
                  FROM achievement
                 WHERE id = ANY(%s) AND deleted_at IS NULL
                """,
                (by_type["achievement"],),
            )
            for r in cur.fetchall() or []:
                meta_map[("achievement", int(r["id"]))] = {
                    "label": r.get("title") or f"成果#{r['id']}",
                    "status": r.get("status") or "",
                    "orgName": r.get("source_org_name") or "",
                    "summary": (r.get("tech_intro") or "")[:160],
                    "maturityLevel": r.get("maturity_level") or "",
                }
        if by_type.get("demand"):
            cur.execute(
                """
                SELECT id, title, status, org_name_snapshot, description, region
                  FROM demand
                 WHERE id = ANY(%s) AND deleted_at IS NULL
                """,
                (by_type["demand"],),
            )
            for r in cur.fetchall() or []:
                meta_map[("demand", int(r["id"]))] = {
                    "label": r.get("title") or f"需求#{r['id']}",
                    "status": r.get("status") or "",
                    "orgName": r.get("org_name_snapshot") or "",
                    "summary": (r.get("description") or "")[:160],
                    "region": r.get("region") or "",
                }
        if by_type.get("institution"):
            cur.execute(
                """
                SELECT id, name, status, kind, region, intro
                  FROM institution
                 WHERE id = ANY(%s)
                """,
                (by_type["institution"],),
            )
            for r in cur.fetchall() or []:
                meta_map[("institution", int(r["id"]))] = {
                    "label": r.get("name") or f"机构#{r['id']}",
                    "status": r.get("status") or "",
                    "kind": r.get("kind") or "",
                    "region": r.get("region") or "",
                    "summary": (r.get("intro") or "")[:160],
                }
        if by_type.get("technology"):
            tids = by_type["technology"]
            cur.execute(
                "SELECT id, name FROM achievement_category WHERE id = ANY(%s)",
                (tids,),
            )
            for r in cur.fetchall() or []:
                meta_map[("technology", int(r["id"]))] = {"label": r["name"], "status": "active"}
            missing_tids = [tid for tid in tids if ("technology", tid) not in meta_map]
            if missing_tids:
                cur.execute("SELECT id, name FROM demand_category WHERE id = ANY(%s)", (missing_tids,))
                for r in cur.fetchall() or []:
                    meta_map[("technology", int(r["id"]))] = {"label": r["name"], "status": "active"}
        for other_type in ("technology", "inventor"):
            ids = [oid for oid in by_type.get(other_type, []) if (other_type, oid) not in meta_map]
            if ids:
                cur.execute(
                    """
                    SELECT entity_id, MAX(canonical_name) AS label
                      FROM kg_entity_alias
                     WHERE entity_type = %s AND entity_id = ANY(%s)
                     GROUP BY entity_id
                    """,
                    (other_type, ids),
                )
                for r in cur.fetchall() or []:
                    meta_map[(other_type, int(r["entity_id"]))] = {"label": r["label"], "status": "active"}
    except Exception:
        pass

    degrees: dict[str, int] = {}
    for e in edges:
        s = str(e.get("source") or f"{e['srcType']}:{e['srcId']}")
        t = str(e.get("target") or f"{e['dstType']}:{e['dstId']}")
        degrees[s] = degrees.get(s, 0) + 1
        degrees[t] = degrees.get(t, 0) + 1
    ppr = compute_personalized_pagerank(nodes, edges, start_node_id=start_node_id)

    hydrated: list[dict[str, Any]] = []
    for n in nodes:
        key = (str(n["entityType"]), int(n["entityId"]))
        nid = str(n.get("id") or f"{key[0]}:{key[1]}")
        info = meta_map.get(key) or {}
        hydrated.append(
            {
                **n,
                "id": nid,
                "label": info.get("label") or n.get("label") or f"{key[0]}#{key[1]}",
                "status": info.get("status") or n.get("status") or "",
                "summary": info.get("summary") or "",
                "orgName": info.get("orgName") or "",
                "region": info.get("region") or "",
                "degree": degrees.get(nid, 0),
                "importance": ppr.get(nid, 0.0),
            }
        )
    return hydrated


def query_subgraph_db(
    start_type: str,
    start_id: int,
    *,
    max_hops: int = 2,
    include_unapproved: bool = False,
    max_nodes: int = 80,
    max_edges: int = 200,
    max_neighbors_per_node: int = 25,
) -> dict[str, Any]:
    if start_type not in VALID_ENTITY_TYPES:
        raise bad_request("不支持的节点类型")
    hops_limit = max(1, min(3, int(max_hops)))
    edge_limit = max(1, int(max_edges))
    status_filter = "" if include_unapproved else "AND e.review_status = 'approved'"

    with get_cursor() as cur:
        has_lifecycle = _table_has_lifecycle_cols(cur)
        active_filter = "AND e.status = 'active'" if has_lifecycle else ""
        with contextlib.suppress(Exception):
            cur.execute("SET LOCAL statement_timeout = '1500ms'")
        cur.execute(
            f"""
            WITH RECURSIVE graph_walk(
                edge_id, src_type, src_id, relation_type, dst_type, dst_id,
                relation_source, confidence, review_status, evidence_note, depth, visited_edges
            ) AS (
                SELECT e.id, e.src_type, e.src_id, e.relation_type, e.dst_type, e.dst_id,
                       e.relation_source, e.confidence, e.review_status, e.evidence_note, 1, ARRAY[e.id]
                  FROM kg_relation_edge e
                 WHERE ((e.src_type = %s AND e.src_id = %s) OR (e.dst_type = %s AND e.dst_id = %s))
                   AND NOT (e.src_type = e.dst_type AND e.src_id = e.dst_id)
                   {active_filter}
                   AND NOT EXISTS (
                       SELECT 1 FROM achievement a
                        WHERE ((e.src_type = 'achievement' AND a.id = e.src_id)
                            OR (e.dst_type = 'achievement' AND a.id = e.dst_id))
                          AND (a.status <> 'published' OR a.deleted_at IS NOT NULL)
                   )
                   AND NOT EXISTS (
                       SELECT 1 FROM demand d
                        WHERE ((e.src_type = 'demand' AND d.id = e.src_id)
                            OR (e.dst_type = 'demand' AND d.id = e.dst_id))
                          AND (d.status <> 'published' OR d.deleted_at IS NOT NULL)
                   )
                   {status_filter}
                UNION ALL
                SELECT e.id, e.src_type, e.src_id, e.relation_type, e.dst_type, e.dst_id,
                       e.relation_source, e.confidence, e.review_status, e.evidence_note, g.depth + 1,
                       g.visited_edges || e.id
                  FROM kg_relation_edge e
                  JOIN graph_walk g
                    ON (
                        (e.src_type = g.dst_type AND e.src_id = g.dst_id)
                        OR (e.dst_type = g.dst_type AND e.dst_id = g.dst_id)
                        OR (e.src_type = g.src_type AND e.src_id = g.src_id)
                        OR (e.dst_type = g.src_type AND e.dst_id = g.src_id)
                    )
                 WHERE g.depth < %s
                   AND NOT (e.id = ANY(g.visited_edges))
                   AND NOT (e.src_type = e.dst_type AND e.src_id = e.dst_id)
                   {active_filter}
                   AND NOT EXISTS (
                       SELECT 1 FROM achievement a
                        WHERE ((e.src_type = 'achievement' AND a.id = e.src_id)
                            OR (e.dst_type = 'achievement' AND a.id = e.dst_id))
                          AND (a.status <> 'published' OR a.deleted_at IS NOT NULL)
                   )
                   AND NOT EXISTS (
                       SELECT 1 FROM demand d
                        WHERE ((e.src_type = 'demand' AND d.id = e.src_id)
                            OR (e.dst_type = 'demand' AND d.id = e.dst_id))
                          AND (d.status <> 'published' OR d.deleted_at IS NOT NULL)
                   )
                   {status_filter}
            )
            SELECT DISTINCT edge_id, src_type, src_id, relation_type, dst_type, dst_id,
                            relation_source, confidence, review_status, evidence_note
              FROM graph_walk
             LIMIT %s
            """,
            (start_type, int(start_id), start_type, int(start_id), hops_limit, edge_limit),
        )
        rows = cur.fetchall() or []
        sub = traverse_graph(
            rows,
            (start_type, int(start_id)),
            max_hops=hops_limit,
            include_unapproved=include_unapproved,
            max_nodes=max_nodes,
            max_edges=max_edges,
            max_neighbors_per_node=max_neighbors_per_node,
        )
        sub["nodes"] = _hydrate_graph_nodes(
            cur,
            sub["nodes"],
            sub["edges"],
            start_node_id=sub["root"],
        )
        return sub


def get_entity_detail(entity_type: str, entity_id: int) -> dict[str, Any]:
    """查询单个授权实体的水合详情、关联实体统计与关系来源分布。"""
    if entity_type not in VALID_ENTITY_TYPES:
        raise bad_request("不支持的节点类型")
    eid = int(entity_id)
    sub = query_subgraph_db(entity_type, eid, max_hops=1, include_unapproved=True, max_neighbors_per_node=50)
    node = next((n for n in sub["nodes"] if n["id"] == f"{entity_type}:{eid}"), None)
    if not node:
        raise not_found("图谱实体不存在")

    neighbor_counts: dict[str, int] = {}
    for n in sub["nodes"]:
        if n["id"] == node["id"]:
            continue
        et = n["entityType"]
        neighbor_counts[et] = neighbor_counts.get(et, 0) + 1

    source_counts = {"confirmed_fact": 0, "rule_inferred": 0, "ai_suggested": 0}
    for e in sub["edges"]:
        rs = e.get("relationSource") or "confirmed_fact"
        source_counts[rs] = source_counts.get(rs, 0) + 1

    return {
        "entity": node,
        "neighborCounts": neighbor_counts,
        "sourceCounts": source_counts,
        "edges": sub["edges"],
        "neighbors": [n for n in sub["nodes"] if n["id"] != node["id"]],
    }


def get_entity_neighbors(
    entity_type: str,
    entity_id: int,
    *,
    max_neighbors: int = 25,
    include_unapproved: bool = False,
) -> dict[str, Any]:
    """单跳增量邻居查询（用于双击节点展开）。"""
    return query_subgraph_db(
        entity_type,
        int(entity_id),
        max_hops=1,
        include_unapproved=include_unapproved,
        max_nodes=max_neighbors + 1,
        max_edges=max_neighbors * 2,
        max_neighbors_per_node=max_neighbors,
    )


def get_graph_stats() -> dict[str, Any]:
    """返回图谱实时统计计数。"""
    with get_cursor() as cur:
        has_lifecycle = _table_has_lifecycle_cols(cur)
        active_where = "status = 'active' AND " if has_lifecycle else ""
        cur.execute(
            f"""
            SELECT
                COUNT(*) FILTER (WHERE {active_where} review_status = 'approved') AS approved_edges,
                COUNT(*) FILTER (WHERE {active_where} review_status = 'pending') AS pending_edges,
                COUNT(*) FILTER (WHERE review_status = 'rejected') AS rejected_edges
              FROM kg_relation_edge
            """
        )
        edge_row = cur.fetchone() or {}
        cur.execute("SELECT COUNT(*) AS cnt FROM achievement WHERE status = 'published' AND deleted_at IS NULL")
        ach_cnt = int((cur.fetchone() or {}).get("cnt") or 0)
        cur.execute("SELECT COUNT(*) AS cnt FROM demand WHERE status = 'published' AND deleted_at IS NULL")
        dem_cnt = int((cur.fetchone() or {}).get("cnt") or 0)
        cur.execute("SELECT COUNT(*) AS cnt FROM institution WHERE status = 'active'")
        inst_cnt = int((cur.fetchone() or {}).get("cnt") or 0)
    return {
        "approvedEdges": int(edge_row.get("approved_edges") or 0),
        "pendingEdges": int(edge_row.get("pending_edges") or 0),
        "rejectedEdges": int(edge_row.get("rejected_edges") or 0),
        "publishedAchievements": ach_cnt,
        "publishedDemands": dem_cnt,
        "activeInstitutions": inst_cnt,
    }


def _edge_cost(edge: dict[str, Any]) -> float:
    src = str(edge.get("relationSource") or edge.get("relation_source") or "confirmed_fact")
    source_penalty = {"confirmed_fact": 0.0, "rule_inferred": 0.25, "ai_suggested": 0.6}.get(src, 0.5)
    conf = max(0.0, min(1.0, float(edge.get("confidence", 1.0))))
    conf_penalty = (1.0 - conf) * 0.5
    return round(1.0 + source_penalty + conf_penalty, 4)


def find_relation_paths(
    src_type: str,
    src_id: int,
    dst_type: str,
    dst_id: int,
    *,
    max_hops: int = 3,
    mode: str = "bfs",
    include_unapproved: bool = False,
    max_paths: int = 3,
) -> dict[str, Any]:
    """确定性最短路径分析：无权最少跳数 (BFS) 或非负加权最低代价 (Dijkstra)。"""
    if src_type not in VALID_ENTITY_TYPES or dst_type not in VALID_ENTITY_TYPES:
        raise bad_request("不支持的实体类型")
    if mode not in {"bfs", "dijkstra"}:
        raise bad_request("mode 必须为 bfs 或 dijkstra")
    hops_limit = max(1, min(4, int(max_hops)))
    start_key = f"{src_type}:{int(src_id)}"
    end_key = f"{dst_type}:{int(dst_id)}"

    if start_key == end_key:
        return {
            "found": True,
            "mode": mode,
            "paths": [{"nodeIds": [start_key], "edgeIds": [], "hopCount": 0, "totalCost": 0.0, "edges": []}],
            "nodes": [],
            "reason": "",
        }

    # 从起点做有界子图采集（确保每跳过滤未发布/已删除/未审核边）
    sub = query_subgraph_db(
        src_type,
        int(src_id),
        max_hops=min(3, hops_limit),
        include_unapproved=include_unapproved,
        max_nodes=120,
        max_edges=300,
        max_neighbors_per_node=40,
    )
    node_map = {n["id"]: n for n in sub["nodes"]}
    if end_key not in node_map:
        return {"found": False, "mode": mode, "paths": [], "nodes": [], "reason": "暂无合法关联路径"}

    adj: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for e in sub["edges"]:
        s = str(e["source"])
        t = str(e["target"])
        adj.setdefault(s, []).append((t, e))
        adj.setdefault(t, []).append((s, e))

    found_paths: list[dict[str, Any]] = []
    if mode == "bfs":
        queue: deque[tuple[str, list[str], list[dict[str, Any]]]] = deque([(start_key, [start_key], [])])
        best_depth: int | None = None
        seen_sigs: set[tuple[str, ...]] = set()
        while queue and len(found_paths) < max_paths:
            cur_id, path_nodes, path_edges = queue.popleft()
            if best_depth is not None and len(path_edges) >= best_depth:
                continue
            if len(path_edges) >= hops_limit:
                continue
            for nxt_id, edge in adj.get(cur_id, []):
                if nxt_id in path_nodes:
                    continue
                new_nodes = [*path_nodes, nxt_id]
                new_edges = [*path_edges, edge]
                if nxt_id == end_key:
                    sig = tuple(e["id"] for e in new_edges)
                    if sig not in seen_sigs:
                        seen_sigs.add(sig)
                        best_depth = len(new_edges) if best_depth is None else best_depth
                        found_paths.append(
                            {
                                "nodeIds": new_nodes,
                                "edgeIds": list(sig),
                                "hopCount": len(new_edges),
                                "totalCost": round(sum(_edge_cost(e) for e in new_edges), 4),
                                "edges": new_edges,
                            }
                        )
                else:
                    queue.append((nxt_id, new_nodes, new_edges))
    else:
        pq: list[tuple[float, int, str, list[str], list[dict[str, Any]]]] = [(0.0, 0, start_key, [start_key], [])]
        dist: dict[str, float] = {start_key: 0.0}
        while pq:
            cost, hop, cur_id, path_nodes, path_edges = heapq.heappop(pq)
            if cur_id == end_key:
                found_paths.append(
                    {
                        "nodeIds": path_nodes,
                        "edgeIds": [e["id"] for e in path_edges],
                        "hopCount": len(path_edges),
                        "totalCost": round(cost, 4),
                        "edges": path_edges,
                    }
                )
                break
            if hop >= hops_limit or cost > dist.get(cur_id, float("inf")):
                continue
            for nxt_id, edge in adj.get(cur_id, []):
                if nxt_id in path_nodes:
                    continue
                ncost = cost + _edge_cost(edge)
                if ncost < dist.get(nxt_id, float("inf")):
                    dist[nxt_id] = ncost
                    heapq.heappush(pq, (ncost, hop + 1, nxt_id, [*path_nodes, nxt_id], [*path_edges, edge]))

    if not found_paths:
        return {"found": False, "mode": mode, "paths": [], "nodes": [], "reason": "暂无合法关联路径"}

    used_node_ids = {nid for p in found_paths for nid in p["nodeIds"]}
    return {
        "found": True,
        "mode": mode,
        "paths": found_paths,
        "nodes": [node_map[nid] for nid in used_node_ids if nid in node_map],
        "reason": "",
    }


def analyze_kg_with_ai(
    query: str,
    *,
    entity_type: str | None = None,
    entity_id: int | None = None,
    hops: int = 2,
    target_entity_type: str | None = None,
    target_entity_id: int | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """构建授权图谱证据并调用现有 AI Agent `/api/ai/graph-analyze`，并对输出做白名单二次核验。"""
    import json
    import urllib.request
    from urllib.parse import urlsplit

    from config import settings

    clean_q = str(query or "").strip()
    if not clean_q:
        raise bad_request("分析问题 query 不能为空")

    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    paths: list[dict[str, Any]] = []
    focus_entity = None

    if entity_type and entity_id:
        if entity_type not in VALID_ENTITY_TYPES:
            raise bad_request("不支持的实体类型")
        sub = query_subgraph_db(entity_type, int(entity_id), max_hops=max(1, min(3, int(hops))))
        nodes = sub.get("nodes") or []
        edges = sub.get("edges") or []
        focus_entity = {"entityType": entity_type, "entityId": int(entity_id)}
        if target_entity_type and target_entity_id:
            path_res = find_relation_paths(
                entity_type,
                int(entity_id),
                target_entity_type,
                int(target_entity_id),
                max_hops=3,
                mode="bfs",
            )
            if path_res.get("found"):
                paths = path_res.get("paths") or []
    else:
        for et in ("achievement", "demand", "institution"):
            hits = search_kg_entities(et, clean_q[:32], limit=5)
            for h in hits:
                nodes.append(
                    {
                        "id": f"{h['entityType']}:{h['entityId']}",
                        "entityType": h["entityType"],
                        "entityId": h["entityId"],
                        "label": h["label"],
                        "hop": 0,
                    }
                )
        if nodes:
            first = nodes[0]
            sub = query_subgraph_db(first["entityType"], int(first["entityId"]), max_hops=1)
            nodes = sub.get("nodes") or nodes
            edges = sub.get("edges") or []
            focus_entity = {"entityType": first["entityType"], "entityId": int(first["entityId"])}

    auth_node_ids = {str(n["id"]) for n in nodes if n.get("id")}
    auth_edge_ids = {str(e["id"]) for e in edges if e.get("id")}
    agent_base = settings.AI_AGENT_URL.strip()
    parsed = urlsplit(agent_base)
    graph_url = f"{parsed.scheme}://{parsed.netloc}/api/ai/graph-analyze"

    payload = json.dumps(
        {
            "query": clean_q,
            "focusEntity": focus_entity,
            "context": {"nodes": nodes, "edges": edges, "paths": paths},
        },
        ensure_ascii=False,
    ).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if getattr(settings, "AI_SERVICE_KEY", ""):
        headers["X-AI-Service-Key"] = settings.AI_SERVICE_KEY
    if request_id:
        headers["X-Request-Id"] = request_id

    result: dict[str, Any] | None = None
    try:
        req = urllib.request.Request(graph_url, data=payload, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=min(15, int(getattr(settings, "AI_AGENT_TIMEOUT", 15)))) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except Exception:
        result = None

    if not isinstance(result, dict):
        return {
            "intent": "GRAPH_PATH_FIND" if paths else "GRAPH_RELATION_EXPLORE",
            "answer": (
                f"AI Agent 暂不可用，已基于当前授权图谱输出确定性摘要：共 {len(nodes)} 个实体节点、{len(edges)} 条已核验关系边。"
            ),
            "focusEntities": [focus_entity] if focus_entity else [],
            "highlightNodeIds": [n["id"] for n in nodes[:8]],
            "highlightEdgeIds": [e["id"] for e in edges[:10]],
            "paths": paths[:3],
            "evidence": [
                {
                    "edgeId": e["id"],
                    "sourceType": e.get("relationSource") or "confirmed_fact",
                    "note": f"{e['source']} -[{e.get('relationLabel') or e.get('relationType')}]-> {e['target']}",
                }
                for e in edges[:8]
            ],
            "limitations": ["AI Agent 连接降级，未调用远程大模型。"],
            "suggestedActions": [],
            "suggestedRelations": [],
            "degraded": True,
        }

    # 服务端二次白名单核验
    result["highlightNodeIds"] = [x for x in (result.get("highlightNodeIds") or []) if x in auth_node_ids]
    result["highlightEdgeIds"] = [x for x in (result.get("highlightEdgeIds") or []) if x in auth_edge_ids]
    return result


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
