"""Phase P8 tests: entity disambiguation, relation governance, multi-hop traversal, recall, and intelligence."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app import app
from modules.knowledge_graph.service import (
    build_industry_intelligence,
    graph_augmented_recall,
    normalize_entity_name,
    resolve_entity_alias,
    review_relation_edge,
    traverse_graph,
    upsert_relation_edge,
)
from tools.ci_quality_gates import check_migrations


def test_p8_migration_053_exists_and_passes_gate():
    mig_dir = Path(__file__).resolve().parent.parent / "migrations" / "pg"
    ok, errors = check_migrations(mig_dir)
    assert ok, f"Migration errors: {errors}"
    sql = (mig_dir / "053_phase_p8_knowledge_graph.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS kg_entity_alias" in sql
    assert "CREATE TABLE IF NOT EXISTS kg_relation_edge" in sql


def test_entity_alias_normalization_and_disambiguation():
    assert normalize_entity_name("深圳南山智造科技有限公司") == "深圳南山智造科技"
    alias_map = {
        "深圳南山智造科技": {"entityType": "institution", "entityId": 12, "canonicalName": "深圳南山智造科技有限公司"},
    }
    hit = resolve_entity_alias("深圳 南山智造科技-有限公司", alias_map)
    assert hit is not None
    assert hit["entityId"] == 12


def test_ai_suggested_edge_defaults_to_pending_and_requires_review():
    cur = MagicMock()
    cur.fetchone.side_effect = [
        {
            "id": 99,
            "src_type": "achievement",
            "src_id": 1,
            "relation_type": "solves",
            "dst_type": "demand",
            "dst_id": 2,
            "relation_source": "ai_suggested",
            "confidence": 0.82,
            "review_status": "pending",
        },
        {"id": 99, "review_status": "approved"},
    ]
    actor = {"userId": 1, "userNo": "U001"}
    with (
        patch("modules.knowledge_graph.service.get_cursor") as mock_gc,
        patch("modules.knowledge_graph.service.audit_record"),
    ):
        mock_gc.return_value.__enter__ = MagicMock(return_value=cur)
        mock_gc.return_value.__exit__ = MagicMock(return_value=False)

        edge = upsert_relation_edge(
            actor,
            {
                "srcType": "achievement",
                "srcId": 1,
                "relationType": "solves",
                "dstType": "demand",
                "dstId": 2,
                "relationSource": "ai_suggested",
                "confidence": 0.82,
            },
        )
        assert edge["reviewStatus"] == "pending"

        reviewed = review_relation_edge(actor, 99, "approved")
        assert reviewed["reviewStatus"] == "approved"


def test_traverse_graph_respects_hops_approval_and_permissions():
    edges = [
        {
            "src_type": "demand",
            "src_id": 201,
            "relation_type": "requires_tech",
            "dst_type": "technology",
            "dst_id": 301,
            "relation_source": "confirmed_fact",
            "review_status": "approved",
        },
        {
            "src_type": "technology",
            "src_id": 301,
            "relation_type": "implemented_by",
            "dst_type": "achievement",
            "dst_id": 101,
            "relation_source": "rule_inferred",
            "review_status": "approved",
        },
        {
            "src_type": "technology",
            "src_id": 301,
            "relation_type": "implemented_by",
            "dst_type": "achievement",
            "dst_id": 102,
            "relation_source": "ai_suggested",
            "review_status": "pending",
        },
        {
            "src_type": "technology",
            "src_id": 301,
            "relation_type": "implemented_by",
            "dst_type": "achievement",
            "dst_id": 103,
            "relation_source": "confirmed_fact",
            "review_status": "approved",
        },
    ]

    sub = traverse_graph(
        edges,
        ("demand", 201),
        max_hops=2,
        allowed_nodes={("demand", 201), ("technology", 301), ("achievement", 101)},
    )
    node_ids = {(n["entityType"], n["entityId"]) for n in sub["nodes"]}
    assert ("achievement", 101) in node_ids
    assert ("achievement", 102) not in node_ids  # unapproved ai_suggested excluded
    assert ("achievement", 103) not in node_ids  # excluded by allowed_nodes permission filter

    recalled = graph_augmented_recall(edges, [("demand", 201)], target_type="achievement", max_hops=2)
    assert [r["entityId"] for r in recalled] == [101, 103]


def test_industry_intelligence_includes_mandatory_disclaimers():
    intel = build_industry_intelligence(
        [
            {"kind": "demand", "domain": "智能制造"},
            {"kind": "demand", "domain": "智能制造"},
            {"kind": "achievement", "domain": "智能制造"},
            {"kind": "achievement", "domain": "生物医药"},
        ]
    )
    assert intel["domains"][0]["domain"] == "智能制造"
    assert intel["domains"][0]["gapIndex"] == 1
    assert intel["disclaimer"]["coverageScope"]
    assert intel["disclaimer"]["period"]
    assert intel["disclaimer"]["definition"]
    assert intel["disclaimer"]["freshnessNote"]


def test_knowledge_graph_routes_require_auth():
    client = TestClient(app)
    resp = client.get("/api/tech-transfer/v1/admin/knowledge-graph/industry-intelligence")
    assert resp.status_code == 401
