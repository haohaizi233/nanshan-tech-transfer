"""Phase P5-P8-R2 Batch D tests: independent multi-channel recall, target_ids hydration & strategy flags."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

from app.services import achievement_service, demand_service
from app.services.embedding_service import DeterministicHashEmbeddingProvider
from app.services.hybrid_retrieval import HybridRetrievalEngine, RecallHit
from app.services.retrieval import StrategyConfig


def test_d02_target_ids_hydration_not_truncated_and_skips_keyword_filter(monkeypatch):
    captured_ach_sql: list[tuple[str, tuple]] = []
    captured_dem_sql: list[tuple[str, tuple]] = []

    class _FakeCur:
        def __init__(self, sink):
            self._sink = sink

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params=()):
            self._sink.append((sql, params))

        def fetchall(self):
            return []

    class _FakeConn:
        def __init__(self, sink):
            self._sink = sink

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def cursor(self):
            return _FakeCur(self._sink)

    target_ids = list(range(101, 126))  # 25 IDs > 10

    monkeypatch.setattr(achievement_service, "get_db", lambda: _FakeConn(captured_ach_sql))
    achievement_service.search_achievements(
        keywords=["量子计算"],
        exclude_owner_user_id=9,
        min_price_wan=10.0,
        limit=25,
        target_ids=target_ids,
    )
    assert len(captured_ach_sql) == 1
    ach_sql, ach_params = captured_ach_sql[0]
    assert "id = ANY(%s)" in ach_sql
    assert ach_params[0] == target_ids  # not truncated to [:10]
    assert "(owner_user_id IS NULL OR owner_user_id <> %s)" in ach_sql
    # Keyword LIKE filter must NOT be applied in outer WHERE when hydrating target_ids
    assert "WHERE " not in ach_sql.split("FROM base")[1]

    monkeypatch.setattr(demand_service, "get_db", lambda: _FakeConn(captured_dem_sql))
    demand_service.search_demands(
        keywords=["传感器"],
        exclude_owner_user_id=9,
        region="南山",
        limit=25,
        target_ids=target_ids,
    )
    assert len(captured_dem_sql) == 1
    dem_sql, dem_params = captured_dem_sql[0]
    assert "id = ANY(%s)" in dem_sql
    assert dem_params[0] == target_ids
    # Region hard constraint still in base_conditions, but keyword LIKE condition skipped
    assert "status = 'published'" in dem_sql
    assert "deleted_at IS NULL" in dem_sql
    assert "WHERE " not in dem_sql.split("FROM base")[1]


def test_d01_d03_hybrid_engine_uses_external_vector_hits_and_strategy_flags(monkeypatch):
    corpus = [
        {
            "id": 1,
            "title": "高效硅基光电子调制器",
            "tech_intro": "低功耗高速光通信调制器件",
            "application_fields": ["光通信"],
            "innovation_points": ["低插损"],
            "maturity_level": "小试",
            "status": "published",
            "deleted_at": None,
        },
        {
            "id": 2,
            "title": "海洋防腐复合材料",
            "tech_intro": "用于深海平台的耐盐雾涂层",
            "application_fields": ["海洋工程"],
            "innovation_points": ["长寿命"],
            "maturity_level": "中试",
            "status": "published",
            "deleted_at": None,
        },
    ]

    class _BoomProvider:
        model_version = "boom"
        dims = 64

        def embed(self, text: str) -> list[float]:
            raise AssertionError("Should not recompute embeddings when vector_hits are supplied")

    engine = HybridRetrievalEngine(embedding_provider=_BoomProvider())
    out = engine.search(
        entity_type="achievement",
        query="光通信芯片",
        corpus=corpus,
        keywords=["光通信芯片"],
        vector_hits=[
            RecallHit(item_id=2, channel="semantic_vector", raw_score=0.91, rank=1, reason="pgvector(0.91)"),
        ],
        enable_vector_channel=True,
        enable_trigram_channel=False,
        rrf_k=20,
        rerank_limit=10,
        score_threshold=0.0,
    )
    assert "trigram" in out["diagnostics"]["disabledChannels"]
    assert out["diagnostics"]["channelCounts"]["trigram"] == 0
    assert out["diagnostics"]["channelCounts"]["semantic_vector"] == 1
    returned_ids = [r["id"] for r in out["results"]]
    assert 2 in returned_ids

    # Disabling vector channel prevents BoomProvider from running and empties semantic_vector
    out_no_vec = engine.search(
        entity_type="achievement",
        query="光电子",
        corpus=corpus,
        keywords=["光电子"],
        enable_vector_channel=False,
        enable_trigram_channel=True,
    )
    assert "semantic_vector" in out_no_vec["diagnostics"]["disabledChannels"]
    assert out_no_vec["diagnostics"]["channelCounts"]["semantic_vector"] == 0

    # High score_threshold filters out low-scoring matches
    out_thresh = engine.search(
        entity_type="achievement",
        query="海洋",
        corpus=corpus,
        keywords=["海洋"],
        enable_vector_channel=False,
        score_threshold=999.0,
    )
    assert out_thresh["results"] == []


def test_d03_embedding_model_version_changes_vector_space():
    p1 = DeterministicHashEmbeddingProvider(dims=64, model_version="hash-ngram-v1")
    p2 = DeterministicHashEmbeddingProvider(dims=64, model_version="hash-ngram-v2")
    v1 = p1.embed("高性能激光雷达模组")
    v2 = p2.embed("高性能激光雷达模组")
    assert v1 != v2
    cfg = StrategyConfig.from_snapshot({"rerankLimit": 15, "scoreThreshold": 2.5, "rrfK": 45})
    assert cfg.rerank_limit == 15
    assert cfg.score_threshold == 2.5
    assert cfg.rrf_k == 45
