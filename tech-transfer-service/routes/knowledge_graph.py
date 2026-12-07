"""科技知识图谱与产业情报路由（Phase P8 / F01-F05）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request
from pydantic import BaseModel, Field

from config import settings
from core.middleware import backend_identity
from core.response import get_request_id, success
from db import get_cursor
from modules.knowledge_graph.service import (
    analyze_kg_with_ai,
    build_industry_intelligence,
    build_knowledge_graph_from_db,
    find_relation_paths,
    get_entity_detail,
    get_entity_neighbors,
    get_graph_stats,
    list_relation_edges,
    query_subgraph_db,
    review_relation_edge,
    revoke_relation_edge,
    search_kg_entities,
    upsert_entity_alias,
    upsert_relation_edge,
)


class GraphPathRequest(BaseModel):
    srcType: str = Field(..., min_length=1, max_length=32)
    srcId: int = Field(..., ge=1)
    dstType: str = Field(..., min_length=1, max_length=32)
    dstId: int = Field(..., ge=1)
    maxHops: int = Field(3, ge=1, le=4)
    mode: str = Field("bfs", pattern="^(bfs|dijkstra)$")
    includeUnapproved: bool = False


class GraphAiAnalyzeRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    entityType: str | None = None
    entityId: int | None = Field(None, ge=1)
    hops: int = Field(2, ge=1, le=3)
    targetEntityType: str | None = None
    targetEntityId: int | None = Field(None, ge=1)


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


@router.get("/entities/{entity_type}/{entity_id}")
def route_entity_detail(entity_type: str, entity_id: int, _: dict = Depends(backend_identity)):
    return success(get_entity_detail(entity_type, entity_id))


@router.get("/neighbors")
def route_entity_neighbors(
    entityType: str = Query(...),
    entityId: int = Query(...),
    limit: int = Query(25, ge=1, le=50),
    includeUnapproved: bool = Query(False),
    _: dict = Depends(backend_identity),
):
    return success(
        get_entity_neighbors(
            entityType,
            entityId,
            max_neighbors=limit,
            include_unapproved=includeUnapproved,
        )
    )


@router.get("/stats")
def route_graph_stats(_: dict = Depends(backend_identity)):
    return success(get_graph_stats())


@router.post("/paths")
def route_find_paths(body: GraphPathRequest, _: dict = Depends(backend_identity)):
    return success(
        find_relation_paths(
            body.srcType,
            body.srcId,
            body.dstType,
            body.dstId,
            max_hops=body.maxHops,
            mode=body.mode,
            include_unapproved=body.includeUnapproved,
        )
    )


@router.post("/ai/analyze")
def route_ai_analyze(body: GraphAiAnalyzeRequest, _: dict = Depends(backend_identity)):
    return success(
        analyze_kg_with_ai(
            body.query,
            entity_type=body.entityType,
            entity_id=body.entityId,
            hops=body.hops,
            target_entity_type=body.targetEntityType,
            target_entity_id=body.targetEntityId,
            request_id=get_request_id(),
        )
    )


@router.get("/industry-intelligence")
def route_industry_intelligence(
    days: int = Query(90, ge=0, le=3650),
    _: dict = Depends(backend_identity),
):
    ach_date_filter = "AND a.created_at >= NOW() - make_interval(days => %s)" if days > 0 else ""
    dem_date_filter = "AND d.created_at >= NOW() - make_interval(days => %s)" if days > 0 else ""
    params = (days, days) if days > 0 else ()
    period_label = f"近{days}天" if days > 0 else "全量已发布记录"
    with get_cursor() as cur:
        cur.execute(
            f"""
            SELECT 'achievement' AS kind, COALESCE(c.name, '未分类') AS domain
              FROM achievement a
              LEFT JOIN achievement_category c ON c.id = a.category_id
             WHERE a.status = 'published' AND a.deleted_at IS NULL
               {ach_date_filter}
            UNION ALL
            SELECT 'demand' AS kind, COALESCE(dc.name, '未分类') AS domain
              FROM demand d
              LEFT JOIN demand_category dc ON dc.id = d.category_id
             WHERE d.status = 'published' AND d.deleted_at IS NULL
               {dem_date_filter}
            """,
            params,
        )
        rows = cur.fetchall() or []
    return success(build_industry_intelligence(rows, period_label=period_label))
