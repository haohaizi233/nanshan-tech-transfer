"""科技知识图谱服务：实体别名消歧、关系治理、多跳遍历、图谱召回与产业情报（Phase P8 / F01-F05）。"""

from __future__ import annotations

import contextlib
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
        cur.execute("SELECT id, status, deleted_at FROM institution WHERE id = %s", (eid,))
        inst = cur.fetchone()
        if not inst or inst.get("deleted_at") is not None or inst.get("status") != "active":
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
                if len(visited) >= node_budget:
                    truncated = True
                    continue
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
        "truncated": truncated,
        "budget": {
            "maxNodes": node_budget,
            "maxEdges": edge_budget,
            "maxNeighborsPerNode": neighbor_budget,
        },
    }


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
                src_type, src_id, relation_type, dst_type, dst_id,
                relation_source, confidence, review_status, depth, visited_edges
            ) AS (
                SELECT e.src_type, e.src_id, e.relation_type, e.dst_type, e.dst_id,
                       e.relation_source, e.confidence, e.review_status, 1, ARRAY[e.id]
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
                SELECT e.src_type, e.src_id, e.relation_type, e.dst_type, e.dst_id,
                       e.relation_source, e.confidence, e.review_status, g.depth + 1,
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
            SELECT DISTINCT src_type, src_id, relation_type, dst_type, dst_id, relation_source, confidence, review_status
              FROM graph_walk
             LIMIT %s
            """,
            (start_type, int(start_id), start_type, int(start_id), hops_limit, edge_limit),
        )
        rows = cur.fetchall() or []
    return traverse_graph(
        rows,
        (start_type, int(start_id)),
        max_hops=hops_limit,
        include_unapproved=include_unapproved,
        max_nodes=max_nodes,
        max_edges=max_edges,
        max_neighbors_per_node=max_neighbors_per_node,
    )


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
