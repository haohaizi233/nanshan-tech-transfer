from unittest.mock import patch

import pytest

from app import router
from app.main import _process_ai_chat
from app.conversation import resolve_context
from app.schemas import ChatRequest, ConversationContext, RouteResult
from app.services import retrieval, taxonomy
from app.services.topic_relevance import build_topic_relevance


@pytest.mark.parametrize(
    ("message", "terms", "titles", "expected"),
    [
        ("找图像识别或仓储调度的技术需求", ["图像识别", "仓储调度"],
         ["图像识别质检", "仓储调度改造", "工业能耗优化"], [1, 2]),
        ("找同时满足图像识别、仓储调度、能耗优化的技术需求", ["图像识别", "仓储调度", "能耗优化"],
         ["图像识别与仓储调度", "仓储调度、图像识别和能耗优化"], [2]),
    ],
)
def test_explicit_topic_semantics_apply_to_candidate_selection(message, terms, titles, expected):
    rows = [{"id": i, "title": title} for i, title in enumerate(titles, 1)]
    with (
        patch("app.router._classify_intent_llm", return_value=RouteResult(intent="search_demand", keywords=terms)),
        patch("app.main._search", return_value=rows),
    ):
        result = _process_ai_chat(ChatRequest(message=message))
    assert [card["id"] for card in result.data] == expected


@pytest.mark.parametrize("message", ["找给工厂设备做预测性维护的需求", "找能识别电梯困人和门锁异常的需求"])
def test_conversational_phrase_is_not_a_single_heuristic_term(message):
    assert router.try_heuristic_classify(message) is None


def test_later_literals_survive_tokenization_and_synonym_caps():
    keywords = ["人工智能", "跨车间动态调度与实时监控", "锻造", "断点续传"]
    plan = retrieval.build_term_plan(keywords, taxonomy.KEYWORD_EXPANSIONS, max_expanded_terms=1)
    assert plan.literal == tuple(keywords)
    assert len(plan.expanded) == 1
    assert len(plan.fragments) <= taxonomy.MAX_FRAGMENT_TERMS


def test_followup_retains_alternatives_while_applying_a_budget():
    previous = RouteResult(intent="search_demand", keywords=["激光扫描", "光学成像"], keyword_match="any")
    context = ConversationContext(schemaVersion=1, generation=0, queryPlan=previous.model_dump())
    followup = resolve_context(ChatRequest(message="预算不超过50万元", context=context))
    assert followup.route.keyword_match == "any"
    assert followup.route.max_budget_wan == 50


def test_topic_object_and_action_can_appear_in_either_order_in_source():
    matches = build_topic_relevance(
        ["视频", "焊点缺陷识别"], retrieval.StrategyConfig(), None, kind="demand", mode="all",
    )
    assert matches({"title": "视频质检", "description": "基于视觉识别产线上的焊点缺陷。"})
    assert not matches({"title": "视频质检", "description": "识别装配偏差。后续可能引入焊点缺陷样本。"})
