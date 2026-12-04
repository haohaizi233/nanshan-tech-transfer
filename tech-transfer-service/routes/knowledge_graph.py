"""科技知识图谱与产业情报路由（Phase P8 / F01-F05）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request

from config import settings
from core.middleware import backend_identity
from core.response import get_request_id, success
from db import get_cursor
from modules.knowledge_graph.service import (
    build_industry_intelligence,
    build_knowledge_graph_from_db,
    list_relation_edges,
    query_subgraph_db,
    review_relation_edge,
    revoke_relation_edge,
    search_kg_entities,
    upsert_entity_alias,
    upsert_relation_edge,
)

router = APIRouter(prefix=f"{settings.API_PREFIX}/admin/knowledge-graph", tags=["knowledge-graph"])


@router.post("/build")
def route_build_knowledge_graph(scope: dict = Depends(backend_identity)):
    return success(build_knowledge_graph_from_db(scope, get_request_id()), "知识图谱已同步构建")


@router.get("/entities/search")
def route_search_kg_entities(
    entityType: str = Query(...),
    keyword: str = Query(""),
    limit: int = Query(20, ge=1, le=50),
    _: dict = Depends(backend_identity),
):
    return success({"list": search_kg_entities(entityType, keyword, limit)})


@router.post("/aliases")
def route_upsert_alias(body: dict[str, Any] = Body(...), scope: dict = Depends(backend_identity)):
    return success(upsert_entity_alias(scope, body, get_request_id(), validate_entities=True), "别名已更新")


@router.get("/edges")
def route_list_edges(request: Request, _: dict = Depends(backend_identity)):
    return success(list_relation_edges(dict(request.query_params)))


@router.post("/edges")
def route_upsert_edge(body: dict[str, Any] = Body(...), scope: dict = Depends(backend_identity)):
    return success(upsert_relation_edge(scope, body, get_request_id(), validate_entities=True), "图谱关系已记录")


@router.post("/edges/{edge_id}/review")
def route_review_edge(
    edge_id: int,
    body: dict[str, Any] = Body(...),
    scope: dict = Depends(backend_identity),
):
    return success(
        review_relation_edge(scope, edge_id, str(body.get("decision") or ""), get_request_id()),
        "图谱关系审核完成",
    )


@router.post("/edges/{edge_id}/revoke")
def route_revoke_edge(edge_id: int, scope: dict = Depends(backend_identity)):
    return success(revoke_relation_edge(scope, edge_id, get_request_id()), "图谱关系已撤销")


@router.get("/subgraph")
def route_query_subgraph(
    entityType: str = Query(...),
    entityId: int = Query(...),
    hops: int = Query(2, ge=1, le=3),
    includeUnapproved: bool = Query(False),
    _: dict = Depends(backend_identity),
):
    return success(
        query_subgraph_db(
            entityType,
            entityId,
            max_hops=hops,
            include_unapproved=includeUnapproved,
        )
    )


@router.get("/industry-intelligence")
def route_industry_intelligence(_: dict = Depends(backend_identity)):
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT 'achievement' AS kind, COALESCE(c.name, '未分类') AS domain
              FROM achievement a
              LEFT JOIN achievement_category c ON c.id = a.category_id
             WHERE a.status = 'published' AND a.deleted_at IS NULL
            UNION ALL
            SELECT 'demand' AS kind, COALESCE(dc.name, '未分类') AS domain
              FROM demand d
              LEFT JOIN demand_category dc ON dc.id = d.category_id
             WHERE d.status = 'published' AND d.deleted_at IS NULL
            """
        )
        rows = cur.fetchall() or []
    return success(build_industry_intelligence(rows))
