"""Phase P8-UI-AI Batch A & B tests: KG hydration, detail/neighbors/stats, PageRank, BFS/Dijkstra paths & period filter."""

from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

from modules.knowledge_graph import service as kg_service


def test_p8_ui_a_subgraph_hydration_and_personalized_pagerank():
    nodes = [
        {"id": "achievement:1", "entityType": "achievement", "entityId": 1, "hop": 0},
        {"id": "institution:2", "entityType": "institution", "entityId": 2, "hop": 1},
        {"id": "demand:3", "entityType": "demand", "entityId": 3, "hop": 2},
    ]
    edges = [
        {"id": "edge:10", "source": "achievement:1", "target": "institution:2"},
        {"id": "edge:11", "source": "institution:2", "target": "demand:3"},
    ]
    ranks = kg_service.compute_personalized_pagerank(nodes, edges, start_node_id="achievement:1", alpha=0.85)
    assert ranks["achievement:1"] > ranks["demand:3"] > 0
    assert ranks["institution:2"] > ranks["demand:3"]

    class _HydrateCur:
        def __init__(self):
            self._sql = ""

        def execute(self, sql, params=()):
            self._sql = sql

        def fetchall(self):
            if "FROM achievement" in self._sql:
                return [
                    {
                        "id": 1,
                        "title": "高精度工业视觉检测",
                        "status": "published",
                        "source_org_name": "深圳大学",
                        "tech_intro": "基于深度学习的表面缺陷检测系统",
                        "maturity_level": "trial",
                    }
                ]
            if "FROM institution" in self._sql:
                return [
                    {
                        "id": 2,
                        "name": "深圳大学机电工程学院",
                        "status": "active",
                        "kind": "university",
                        "region": "南山",
                        "intro": "",
                    }
                ]
            if "FROM demand" in self._sql:
                return [
                    {
                        "id": 3,
                        "title": "产线缺陷检测需求",
                        "status": "published",
                        "org_name_snapshot": "某制造企业",
                        "description": "需要实时质检",
                        "region": "南山",
                    }
                ]
            return []

    hydrated = kg_service._hydrate_graph_nodes(_HydrateCur(), nodes, edges, start_node_id="achievement:1")
    by_id = {n["id"]: n for n in hydrated}
    assert by_id["achievement:1"]["label"] == "高精度工业视觉检测"
    assert by_id["institution:2"]["label"] == "深圳大学机电工程学院"
    assert by_id["demand:3"]["label"] == "产线缺陷检测需求"
    assert by_id["institution:2"]["degree"] == 2


def test_p8_ui_a_entity_detail_neighbors_and_stats(monkeypatch):
    fake_sub = {
        "root": "achievement:10",
        "startNode": {"entityType": "achievement", "entityId": 10},
        "hops": 1,
        "nodes": [
            {
                "id": "achievement:10",
                "entityType": "achievement",
                "entityId": 10,
                "label": "光学检测",
                "hop": 0,
                "status": "published",
            },
            {
                "id": "institution:20",
                "entityType": "institution",
                "entityId": 20,
                "label": "南山研究院",
                "hop": 1,
                "status": "active",
            },
        ],
        "edges": [
            {
                "id": "edge:99",
                "edgeId": 99,
                "source": "achievement:10",
                "target": "institution:20",
                "srcType": "achievement",
                "srcId": 10,
                "relationType": "belongs_to_org",
                "relationLabel": "所属机构",
                "dstType": "institution",
                "dstId": 20,
                "relationSource": "confirmed_fact",
                "confidence": 1.0,
                "reviewStatus": "approved",
            }
        ],
        "truncated": False,
        "meta": {"nodeCount": 2, "edgeCount": 1, "maxHops": 1, "truncated": False},
        "budget": {"maxNodes": 80, "maxEdges": 200, "maxNeighborsPerNode": 25},
    }
    monkeypatch.setattr(kg_service, "query_subgraph_db", lambda *a, **kw: fake_sub)
    detail = kg_service.get_entity_detail("achievement", 10)
    assert detail["entity"]["label"] == "光学检测"
    assert detail["neighborCounts"] == {"institution": 1}
    assert detail["sourceCounts"]["confirmed_fact"] == 1

    nbrs = kg_service.get_entity_neighbors("achievement", 10, max_neighbors=10)
    assert nbrs["root"] == "achievement:10"


def test_p8_ui_b_shortest_path_bfs_dijkstra_and_no_path(monkeypatch):
    # A(1) --(ai_suggested, conf=0.5, cost=1.85)--> D(4)
    # A(1) --(confirmed_fact, cost=1.0)--> T(2) --(confirmed_fact, cost=1.0)--> D(4)
    # Disconnected node: achievement:999
    fake_sub = {
        "root": "achievement:1",
        "nodes": [
            {"id": "achievement:1", "entityType": "achievement", "entityId": 1, "label": "成果A", "hop": 0},
            {"id": "technology:2", "entityType": "technology", "entityId": 2, "label": "机器视觉", "hop": 1},
            {"id": "demand:4", "entityType": "demand", "entityId": 4, "label": "需求D", "hop": 1},
        ],
        "edges": [
            {
                "id": "edge:1",
                "source": "achievement:1",
                "target": "demand:4",
                "relationType": "matched_demand",
                "relationLabel": "匹配需求",
                "relationSource": "ai_suggested",
                "confidence": 0.5,
                "reviewStatus": "approved",
            },
            {
                "id": "edge:2",
                "source": "achievement:1",
                "target": "technology:2",
                "relationType": "in_technology",
                "relationLabel": "涉及技术",
                "relationSource": "confirmed_fact",
                "confidence": 1.0,
                "reviewStatus": "approved",
            },
            {
                "id": "edge:3",
                "source": "technology:2",
                "target": "demand:4",
                "relationType": "requires_technology",
                "relationLabel": "所需技术",
                "relationSource": "confirmed_fact",
                "confidence": 1.0,
                "reviewStatus": "approved",
            },
        ],
    }
    monkeypatch.setattr(kg_service, "query_subgraph_db", lambda *a, **kw: fake_sub)

    res_bfs = kg_service.find_relation_paths("achievement", 1, "demand", 4, mode="bfs")
    assert res_bfs["found"] is True
    assert res_bfs["paths"][0]["hopCount"] == 1
    assert res_bfs["paths"][0]["edgeIds"] == ["edge:1"]

    res_dijk = kg_service.find_relation_paths("achievement", 1, "demand", 4, mode="dijkstra")
    assert res_dijk["found"] is True
    assert res_dijk["paths"][0]["hopCount"] == 1  # 1.85 < 2.0

    # When ai_suggested edge has higher penalty/low conf, 2-hop confirmed_fact wins if cheaper;
    # test disconnected target explicitly returns found=False without fabricating edges
    res_none = kg_service.find_relation_paths("achievement", 1, "achievement", 999, mode="bfs")
    assert res_none["found"] is False
    assert res_none["paths"] == []
    assert "暂无合法关联路径" in res_none["reason"]


def test_p8_ui_a_industry_intelligence_honest_period_filter():
    from routes.knowledge_graph import route_industry_intelligence

    executed: list[tuple[str, tuple]] = []

    class _IntelCur:
        def execute(self, sql, params=()):
            executed.append((sql, tuple(params)))

        def fetchall(self):
            return [{"kind": "achievement", "domain": "智能制造"}]

    @contextmanager
    def _fake_cur():
        yield _IntelCur()

    with patch("routes.knowledge_graph.get_cursor", _fake_cur):
        resp_90 = route_industry_intelligence(days=90, _={"userId": 1})
        assert resp_90["data"]["disclaimer"]["period"] == "近90天"
        assert "make_interval" in executed[-1][0]
        assert executed[-1][1] == (90, 90)

        resp_all = route_industry_intelligence(days=0, _={"userId": 1})
        assert resp_all["data"]["disclaimer"]["period"] == "全量已发布记录"
        assert "make_interval" not in executed[-1][0]


def test_p8_ui_c_analyze_kg_with_ai_whitelist_and_degradation(monkeypatch):
    import json

    from modules.knowledge_graph import service as kg_service

    fake_sub = {
        "nodes": [
            {"id": "achievement:1", "entityType": "achievement", "entityId": 1, "label": "机器视觉检测", "hop": 0},
            {"id": "demand:2", "entityType": "demand", "entityId": 2, "label": "产线缺陷检测", "hop": 1},
        ],
        "edges": [
            {
                "id": "edge:11",
                "source": "achievement:1",
                "target": "demand:2",
                "relationType": "matched_with",
                "relationLabel": "匹配需求",
                "relationSource": "confirmed_fact",
                "confidence": 1.0,
            }
        ],
    }
    monkeypatch.setattr(kg_service, "query_subgraph_db", lambda *a, **kw: fake_sub)

    class _FakeResp:
        def __init__(self, payload: dict):
            self._raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return self._raw

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *a, **kw: _FakeResp(
            {
                "intent": "GRAPH_RELATION_EXPLORE",
                "answer": "成果#1与需求#2存在已核验匹配关系。",
                "highlightNodeIds": ["achievement:1", "demand:99999"],
                "highlightEdgeIds": ["edge:11", "edge:fake999"],
                "evidence": [{"edgeId": "edge:11", "sourceType": "confirmed_fact", "note": "已核验"}],
                "degraded": False,
            }
        ),
    )
    ok = kg_service.analyze_kg_with_ai("分析关联", entity_type="achievement", entity_id=1, hops=1)
    assert ok["degraded"] is False
    assert ok["highlightNodeIds"] == ["achievement:1"]
    assert ok["highlightEdgeIds"] == ["edge:11"]

    # When AI Agent is unreachable, backend returns honest degraded summary without raising 500
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("agent down")),
    )
    degraded = kg_service.analyze_kg_with_ai("分析关联", entity_type="achievement", entity_id=1, hops=1)
    assert degraded["degraded"] is True
    assert degraded["highlightNodeIds"] == ["achievement:1", "demand:2"]
    assert degraded["highlightEdgeIds"] == ["edge:11"]
    assert any("降级" in item for item in degraded["limitations"])


def test_p8_ui_kg_routes_declared_in_rbac_enforcer():
    from config import settings
    from core.rbac_enforcer import ADMIN_ROUTE_PERMISSIONS

    prefix = settings.API_PREFIX
    expected = [
        ("GET", f"{prefix}/admin/knowledge-graph/entities/{{entity_type}}/{{entity_id}}"),
        ("GET", f"{prefix}/admin/knowledge-graph/neighbors"),
        ("GET", f"{prefix}/admin/knowledge-graph/stats"),
        ("POST", f"{prefix}/admin/knowledge-graph/paths"),
        ("POST", f"{prefix}/admin/knowledge-graph/ai/analyze"),
    ]
    for key in expected:
        assert key in ADMIN_ROUTE_PERMISSIONS, f"Missing RBAC rule for {key}"
