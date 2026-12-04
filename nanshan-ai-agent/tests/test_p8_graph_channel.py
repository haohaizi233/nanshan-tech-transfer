"""Phase P5-P8-R1 Batch D: AI Agent 知识图谱增强召回开关与硬约束测试。"""

from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

from app import main as agent_main
from app.schemas import ChatRequest, RouteResult


def _make_ach(item_id: int, title: str, *, status: str = "published", owner: int = 10) -> dict:
    return {
        "id": item_id,
        "title": title,
        "tech_intro": title,
        "application_fields": ["智能制造"],
        "innovation_points": ["高精度"],
        "maturity_level": "04_pilot",
        "price_min_wan": 50.0,
        "price_max_wan": 100.0,
        "status": status,
        "deleted_at": None,
        "owner_user_id": owner,
        "created_at": "2026-12-01T00:00:00Z",
    }


def test_graph_channel_disabled_by_default_and_enabled_fuses_with_hard_constraints():
    ach_seed = _make_ach(1, "激光视觉检测平台")
    ach_graph = _make_ach(2, "多光谱光学传感模组")
    ach_blocked = _make_ach(3, "未公开草案光学系统", status="draft")
    by_id = {1: ach_seed, 2: ach_graph, 3: ach_blocked}

    def fake_search_achievements(**kwargs):
        tids = kwargs.get("target_ids")
        if tids is not None:
            return [by_id[i] for i in tids if i in by_id]
        return [ach_seed]

    @contextmanager
    def fake_db():
        class _DummyConn:
            @contextmanager
            def cursor(self):
                yield object()

        yield _DummyConn()

    def fake_graph_recall(cur, *, entity_type, seed_ids, max_hops=2, limit=10):
        assert entity_type == "achievement"
        assert 1 in seed_ids
        return [
            {"entityId": 2, "entityType": "achievement", "graphScore": 1.0, "minHop": 1, "pathCount": 1},
            {"entityId": 3, "entityType": "achievement", "graphScore": 0.5, "minHop": 2, "pathCount": 1},
        ], True

    route = RouteResult(intent="search_achievement", keywords=["激光视觉"], limit=5)

    with (
        patch.object(agent_main, "search_achievements", side_effect=fake_search_achievements),
        patch("app.database.get_db", fake_db),
        patch("app.services.graph_retrieval.query_graph_augmented_recall", side_effect=fake_graph_recall),
    ):
        # 1. enableGraphChannel=False 时仅召回 seed=1，不触发图谱扩展
        req_off = ChatRequest(
            message="找激光视觉成果",
            strategySnapshot={"retrievalEngine": "hybrid_v1", "enableGraphChannel": False},
        )
        out_off = agent_main._search(route, req_off)
        assert [r["id"] for r in out_off] == [1]

        # 2. enableGraphChannel=True 时融合图谱扩展召回 ach_graph=2，同时硬约束过滤 draft ach_blocked=3
        req_on = ChatRequest(
            message="找激光视觉成果",
            strategySnapshot={"retrievalEngine": "hybrid_v1", "enableGraphChannel": True},
        )
        out_on = agent_main._search(route, req_on)
        ids_on = [r["id"] for r in out_on]
        assert 1 in ids_on
        assert 2 in ids_on
        assert 3 not in ids_on
        item2 = next(r for r in out_on if r["id"] == 2)
        assert "graph" in item2["_hybrid_provenance"]["channels"]
