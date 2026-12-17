from unittest.mock import patch

from app.main import _process_ai_chat
from app.router import classify_intent, is_evaluation_request
from app.schemas import ChatRequest, RouteResult


def test_technical_evaluation_word_does_not_trigger_achievement_tool():
    message = "有没有企业需要做储能电池健康度评估和热失控预警？请在技术需求里找。"
    keywords = ["储能电池", "健康度评估", "热失控预警"]
    item = {
        "id": 1,
        "title": "储能电站电池健康度评估与预警平台",
        "description": "建设适用于工商业储能场站的 SOH 评估及热失控早期预警平台。",
    }
    with (
        patch("app.router._classify_intent_llm", return_value=RouteResult(intent="search_demand", keywords=keywords)),
        patch("app.main._search", return_value=[item]),
        patch("app.main._evaluation_reply") as evaluation,
    ):
        result = _process_ai_chat(ChatRequest(message=message))
    evaluation.assert_not_called()
    assert result.intent == "search_demand"
    assert [card["id"] for card in result.data] == [1]
    assert is_evaluation_request("帮我评估刚才那个成果")


def test_model_cannot_send_explicit_demand_search_to_achievement_tool():
    message = "请在技术需求里找储能电池健康度评估。"
    with patch("app.router._classify_intent_llm", return_value=RouteResult(intent="evaluate_achievement")):
        assert classify_intent(message).intent == "search_demand"


def test_only_demands_with_topic_evidence_are_returned_and_rechecked():
    query = ChatRequest(
        message="找食品生产线异物检测和分拣的技术需求",
        strategySnapshot={"enableLlmRerank": False},
    )
    route = RouteResult(intent="search_demand", keywords=["食品生产线异物检测和分拣"])
    relevant = {"id": 1, "title": "食品生产线异物检测与分拣设备"}
    irrelevant = {"id": 2, "title": "半导体封装产线AOI检测改造", "description": "识别焊点异物"}
    changed = {"id": 3, "title": "食品生产线异物检测设备与分拣系统"}
    with (
        patch("app.main.classify_intent", return_value=route),
        patch("app.main._search", return_value=[irrelevant, relevant, changed]),
        patch("app.main.get_visible_records", return_value=[relevant, {**changed, "title": "产线能耗管理"}]) as load,
    ):
        result = _process_ai_chat(query)
    load.assert_called_once_with("demand", [1, 3], None)
    assert [card["id"] for card in result.data] == [1]
