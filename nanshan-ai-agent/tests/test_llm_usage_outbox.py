from app import llm_usage_outbox


def test_usage_outbox_retains_calls_until_ack_and_rejects_stale_ack(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_LLM_USAGE_SPOOL", str(tmp_path / "usage.sqlite"))
    original = {"llmCallId": "llm-1", "usageSource": "unavailable", "status": "unavailable"}
    llm_usage_outbox.enqueue(original)
    first = llm_usage_outbox.pending()
    assert len(first) == 1

    updated = {**original, "usageSource": "provider_reported", "status": "succeeded", "totalTokens": 88}
    llm_usage_outbox.enqueue(updated)
    llm_usage_outbox.acknowledge([{"llmCallId": "llm-1", "revision": first[0]["revision"]}])
    second = llm_usage_outbox.pending()
    assert [row["event"] for row in second] == [updated]
    assert llm_usage_outbox.pending() == second
    llm_usage_outbox.acknowledge([{"llmCallId": "llm-1", "revision": second[0]["revision"]}])
    assert llm_usage_outbox.pending() == []
