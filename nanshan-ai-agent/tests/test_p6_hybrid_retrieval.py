"""Phase P6 tests: embedding lifecycle, 4-path hybrid recall, RRF, hard-constraint non-override, and eval gate."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services.embedding_service import (
    DeterministicHashEmbeddingProvider,
    compute_content_hash,
    cosine_similarity,
    sync_embedding_record,
)
from app.services.hybrid_retrieval import (
    HybridRetrievalEngine,
    RecallHit,
    build_grounded_evidence_chain,
    rrf_fuse,
    verify_hard_constraints,
)
from evaluation.runners.run_p6_eval_gate import run_eval_gate


def test_embedding_content_hash_idempotency_and_dimension_guard():
    provider = DeterministicHashEmbeddingProvider(dims=32)
    item = {
        "id": 10,
        "title": "高精度工业机器视觉检测系统",
        "tech_intro": "基于深度学习的亚像素检测算法",
        "application_fields": ["智能制造"],
    }
    rec1, action1 = sync_embedding_record(None, "achievement", item, provider)
    assert action1 == "updated"
    assert rec1.status == "ready"
    assert rec1.dims == 32
    assert rec1.content_hash == compute_content_hash("achievement", item)

    rec2, action2 = sync_embedding_record(rec1, "achievement", item, provider)
    assert action2 == "unchanged"
    assert rec2 == rec1

    with pytest.raises(ValueError, match="dimension mismatch"):
        cosine_similarity([1.0, 0.0], [1.0, 0.0, 0.0])


def test_embedding_sync_records_failed_state_on_provider_error():
    class FailingProvider:
        model_version = "broken-v1"
        dims = 16

        def embed(self, text: str) -> list[float]:
            raise RuntimeError("upstream timeout")

    rec, action = sync_embedding_record(
        None,
        "demand",
        {"id": 99, "title": "测试需求", "description": "需要热管理仿真"},
        FailingProvider(),
    )
    assert action == "failed"
    assert rec.status == "failed"
    assert "upstream timeout" in (rec.error_message or "")


def test_rrf_fuse_preserves_provenance():
    fused = rrf_fuse(
        {
            "keyword": [RecallHit(101, "keyword", 9.0, 1, "关键词命中")],
            "semantic_vector": [
                RecallHit(102, "semantic_vector", 0.91, 1, "语义向量"),
                RecallHit(101, "semantic_vector", 0.85, 2, "语义向量"),
            ],
        }
    )
    assert fused[0]["id"] == 101
    assert set(fused[0]["channels"]) == {"keyword", "semantic_vector"}
    assert fused[0]["channelRanks"] == {"keyword": 1, "semantic_vector": 2}


def test_hard_constraints_cannot_be_overridden_by_high_semantic_similarity():
    class PerfectVectorProvider:
        model_version = "mock-perfect"
        dims = 4

        def embed(self, text: str) -> list[float]:
            return [1.0, 0.0, 0.0, 0.0]

    corpus = [
        {
            "id": 1,
            "title": "视觉质检草稿成果",
            "tech_intro": "高精度视觉检测",
            "status": "draft",
            "deleted_at": None,
            "maturity_level": "05_mass_ready",
            "price_min_wan": 20,
            "price_max_wan": 50,
        },
        {
            "id": 2,
            "title": "视觉质检实验室样机",
            "tech_intro": "高精度视觉检测",
            "status": "published",
            "deleted_at": None,
            "maturity_level": "02_lab",
            "price_min_wan": 20,
            "price_max_wan": 50,
        },
        {
            "id": 3,
            "title": "视觉质检高价中试方案",
            "tech_intro": "高精度视觉检测 大模型",
            "status": "published",
            "deleted_at": None,
            "maturity_level": "04_pilot_done",
            "price_min_wan": 200,
            "price_max_wan": 300,
        },
        {
            "id": 4,
            "title": "视觉质检合规成熟方案",
            "tech_intro": "高精度视觉检测，已落地产线",
            "status": "published",
            "deleted_at": None,
            "maturity_level": "04_pilot_done",
            "price_min_wan": 30,
            "price_max_wan": 60,
        },
    ]
    engine = HybridRetrievalEngine(embedding_provider=PerfectVectorProvider())
    out = engine.search(
        entity_type="achievement",
        query="视觉检测",
        corpus=corpus,
        constraints={"min_maturity": "04_pilot_done", "max_price_wan": 80, "negated_terms": ["大模型"]},
    )
    assert [r["id"] for r in out["results"]] == [4]
    filtered_reasons = {f["id"]: f["reason"] for f in out["diagnostics"]["filteredByHardConstraint"]}
    assert filtered_reasons[1] == "unpublished_or_deleted"
    assert filtered_reasons[2] == "maturity_below_min"
    assert filtered_reasons[3].startswith("negated_term:")


def test_hybrid_engine_degrades_gracefully_when_semantic_fails():
    class BrokenProvider:
        model_version = "broken"
        dims = 8

        def embed(self, text: str) -> list[float]:
            raise ConnectionError("embedding service down")

    corpus = [
        {
            "id": 11,
            "title": "工业视觉检测系统",
            "tech_intro": "工业缺陷视觉检测",
            "status": "published",
            "deleted_at": None,
            "maturity_level": "04_pilot_done",
        }
    ]
    engine = HybridRetrievalEngine(embedding_provider=BrokenProvider())
    out = engine.search(entity_type="achievement", query="工业视觉检测", corpus=corpus)
    assert [r["id"] for r in out["results"]] == [11]
    assert out["diagnostics"]["degradedChannels"] == ["semantic_vector"]


def test_grounded_evidence_chain_quotes_only_allowed_factual_fields():
    item = {
        "id": 7,
        "title": "动力电池BMS热管理",
        "tech_intro": "液冷均衡控制精度达到0.5度",
        "secret_internal_note": "内部底价5万",
    }
    ev = build_grounded_evidence_chain("热管理", "achievement", item, {"channels": ["keyword"]}, terms=("热管理",))
    assert ev
    for entry in ev:
        assert entry["field"] != "secret_internal_note"
        assert entry["quote"] in str(item[entry["field"]])


def test_verify_hard_constraints_demand_region_and_coop_mode():
    dmd = {
        "id": 50,
        "title": "PCB视觉检测需求",
        "status": "published",
        "deleted_at": None,
        "region": "深圳南山",
        "coop_mode": ["联合研发"],
        "budget_min_wan": 40,
        "budget_max_wan": 80,
    }
    assert verify_hard_constraints("demand", dmd, {"region": "南山", "coop_modes": ["联合研发"]}) == (True, "ok")
    assert verify_hard_constraints("demand", dmd, {"region": "宝安"})[0] is False
    assert verify_hard_constraints("demand", dmd, {"coop_modes": ["技术转让"]})[0] is False


def test_p6_eval_gate_passes_end_to_end(tmp_path: Path):
    report = run_eval_gate(output_path=tmp_path / "p6_report.json")
    assert report["passed"] is True
    assert report["summary"]["hardConstraintViolationRate"] == 0.0
    assert report["summary"]["zeroResultAccuracy"] == 1.0


def test_p6_200_sample_pool_eval_passes_end_to_end(tmp_path: Path):
    pool_file = Path(__file__).resolve().parents[1] / "evaluation" / "datasets" / "v3_p6_200_pool.json"
    report = run_eval_gate(
        dataset_path=pool_file,
        split="frozen_test",
        output_path=tmp_path / "p6_200_frozen.json",
    )
    assert report["passed"] is True
    assert report["summary"]["totalQueries"] == 120
    assert report["summary"]["hardConstraintViolationRate"] == 0.0


def test_agent_search_uses_hybrid_engine_when_strategy_is_hybrid_v1(monkeypatch):
    from app import main as agent_main
    from app.schemas import ChatRequest, RouteResult, StrategySnapshotParams

    sample_items = [
        {
            "id": 101,
            "title": "高精度工业机器视觉缺陷检测系统",
            "tech_intro": "机器视觉亚像素缺陷检测",
            "status": "published",
            "deleted_at": None,
            "maturity_level": "04_pilot_done",
        }
    ]
    monkeypatch.setattr(agent_main, "search_achievements", lambda **_kwargs: sample_items)
    req = ChatRequest(
        message="工业机器视觉缺陷检测",
        strategySnapshot=StrategySnapshotParams(retrievalEngine="hybrid_v1", enableVectorChannel=False),
    )
    route = RouteResult(intent="search_achievement", keywords=["机器视觉"])
    res = agent_main._search(route, req)
    assert len(res) == 1
    assert "_hybrid_provenance" in res[0]
    assert "_hybrid_evidence" in res[0]
