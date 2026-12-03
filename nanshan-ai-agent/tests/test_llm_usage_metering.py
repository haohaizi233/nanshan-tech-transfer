"""Phase P4-R2 Batch E: Agent 真实模型调用 Token 采集与不可用标记测试。"""

from __future__ import annotations

from types import SimpleNamespace

from app import llm_client
from app.runtime_trace import emit_stage, get_llm_usages, request_trace


def test_request_boundary_attaches_usage_to_evaluation_response(monkeypatch):
    from app import main
    from app.runtime_trace import trace_llm_usage
    from app.schemas import ChatRequest, ChatResponse

    def evaluate(_request):
        trace_llm_usage({"llmCallId": "llm-eval", "totalTokens": 19})
        return ChatResponse(success=True, intent="evaluate_achievement", message="Evaluation", data=[])

    monkeypatch.setattr(main, "_process_ai_chat", evaluate)
    result = main._run_ai_chat(ChatRequest(message="评估成果"))
    assert result.llmUsages == [{"llmCallId": "llm-eval", "totalTokens": 19}]


def test_agent_llm_client_captures_provider_reported_and_unavailable_usages(monkeypatch):
    responses = [
        SimpleNamespace(
            status_code=200,
            text="{}",
            headers={"Content-Type": "application/json"},
            raise_for_status=lambda: None,
            json=lambda: {
                "model": "qwen-plus",
                "choices": [{"message": {"content": '{"intent":"search_achievement"}'}}],
                "usage": {"prompt_tokens": 80, "completion_tokens": 20, "total_tokens": 100},
            },
        ),
        SimpleNamespace(
            status_code=200,
            text="{}",
            headers={"Content-Type": "application/json"},
            raise_for_status=lambda: None,
            json=lambda: {
                "model": "qwen-plus",
                "choices": [{"message": {"content": '{"results":[{"id":1}]}'}}],
                # No usage returned by provider -> must mark unavailable, never fake 0
            },
        ),
    ]
    idx = {"i": 0}

    def fake_post(*args, **kwargs):
        r = responses[idx["i"]]
        idx["i"] += 1
        return r

    monkeypatch.setattr(llm_client.requests, "post", fake_post)
    monkeypatch.setattr(llm_client, "_write_call_log", lambda *a, **kw: None)

    with request_trace("trace-e2e-1"):
        emit_stage("routing")
        llm_client.chat_completion([{"role": "user", "content": "找AI成果"}])
        emit_stage("reranking")
        llm_client.chat_completion([{"role": "user", "content": "重排"}])
        usages = get_llm_usages()

    assert len(usages) == 2
    assert usages[0]["stage"] == "routing"
    assert usages[0]["usageSource"] == "provider_reported"
    assert usages[0]["promptTokens"] == 80
    assert usages[0]["totalTokens"] == 100
    assert usages[0]["llmCallId"].startswith("llm-")

    assert usages[1]["stage"] == "reranking"
    assert usages[1]["usageSource"] == "unavailable"
    assert usages[1]["promptTokens"] is None
    assert usages[1]["totalTokens"] is None
