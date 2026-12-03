"""Phase P4-R2 Batch C: Agent fallbackMode 与显式数量 / defaultTopK 区分测试。"""

from __future__ import annotations

import pytest

from app import main as agent_main
from app import reranker


def test_c09_explicit_limit_extraction():
    assert agent_main._extract_explicit_limit("推荐前3个视觉成果") == 3
    assert agent_main._extract_explicit_limit("帮我找top 4的人工智能项目") == 4
    assert agent_main._extract_explicit_limit("帮我查找人工智能相关成果") is None


def test_c12_all_four_fallback_modes_behave_distinctly(monkeypatch):
    candidates = [
        {"id": 1, "title": "普通成果", "_rel": 10.0, "maturity_level": "01_idea"},
        {"id": 2, "title": "高分成果", "_rel": 50.0, "maturity_level": "02_lab"},
        {"id": 3, "title": "偏好加分成果", "_rel": 20.0, "maturity_level": "06_mass_done", "price_wan": 10},
        {"id": 4, "title": "第四条成果", "_rel": 5.0, "maturity_level": "01_idea"},
    ]

    def boom(_content):
        raise RuntimeError("llm down")

    monkeypatch.setattr(reranker, "_call_reranker", boom)

    # 1. retrieval_only: preserves raw candidate order
    r_ret = reranker.rerank_results("search_achievement", "找成果", candidates, top_n=3, fallback_mode="retrieval_only")
    assert [x["id"] for x in r_ret] == [1, 2, 3]

    # 2. deterministic_score: sorts by _rel descending
    r_det = reranker.rerank_results(
        "search_achievement", "找成果", candidates, top_n=3, preferences=["prefer_mature"], fallback_mode="deterministic_score"
    )
    assert [x["id"] for x in r_det] == [2, 3, 1]

    # 3. rule_rerank: sorts by preference bonus then _rel
    r_rule = reranker.rerank_results(
        "search_achievement", "找成熟成果", candidates, top_n=3, preferences=["prefer_mature"], fallback_mode="rule_rerank"
    )
    assert [x["id"] for x in r_rule] == [3, 2, 1]

    # 4. fail_closed: raises RerankFailClosedError
    with pytest.raises(reranker.RerankFailClosedError):
        reranker.rerank_results("search_achievement", "找成果", candidates, top_n=3, fallback_mode="fail_closed")
