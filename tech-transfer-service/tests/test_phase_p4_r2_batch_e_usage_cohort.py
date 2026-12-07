"""Phase P4-R2 Batch E: 真实 LLM 计量幂等落库、零/未采集区分与同 Cohort 漏斗测试。"""

from __future__ import annotations

from contextlib import contextmanager

from core.llm_usage import persist_agent_llm_usages
from modules.recommendation_ops import ops_service


def test_e01_to_e05_llm_usage_idempotent_and_unavailable_not_faked_zero(monkeypatch):
    seen = {}

    class _Cur:
        def __init__(self):
            self.rowcount = 0

        def execute(self, sql, params=()):
            s = " ".join(sql.split())
            if s.startswith("INSERT INTO ai_llm_usage_event"):
                call_id = params[0]
                if call_id in seen:
                    self.rowcount = 0
                else:
                    seen[call_id] = params
                    self.rowcount = 1

    @contextmanager
    def fake_cur(commit=False):
        yield _Cur()

    monkeypatch.setattr("db.get_cursor", fake_cur)
    usages = [
        {
            "llmCallId": "llm-1",
            "stage": "routing",
            "model": "qwen-max",
            "promptTokens": 120,
            "completionTokens": 30,
            "cachedTokens": 20,
            "totalTokens": 150,
            "usageSource": "provider_reported",
            "latencyMs": 320,
            "status": "succeeded",
        },
        {
            "llmCallId": "llm-2",
            "stage": "reranking",
            "model": "qwen-max",
            "promptTokens": None,
            "completionTokens": None,
            "totalTokens": None,
            "usageSource": "unavailable",
            "latencyMs": 180,
            "status": "succeeded",
        },
    ]
    assert persist_agent_llm_usages(usages, recommendation_id="rec-1", execution_id="exec-1", scene="chat") == 2
    # E05: duplicate delivery does NOT duplicate
    assert persist_agent_llm_usages(usages, recommendation_id="rec-1", execution_id="exec-1", scene="chat") == 0
    assert seen["llm-2"][8] is None  # promptTokens stays None, never faked 0


def test_e08_to_e12_cohort_funnel_excludes_non_cohort_clicks_and_preserves_zero(monkeypatch):
    class _Cur:
        def __init__(self):
            self._sql = ""

        def execute(self, sql, params=()):
            self._sql = sql
            if "to_regclass(" in sql:
                return
            assert "WITH bounds AS" in sql
            assert "e.created_at BETWEEN v.starts_at AND v.ends_at" in sql
            assert "i.created_at <= c.created_at" in sql
            assert "c.created_at <= a.attributed_at" in sql
            assert params[-1] == "chat"

        def fetchone(self):
            if "to_regclass('ai_recommendation_fact')" in self._sql:
                return {"rel": "ai_recommendation_fact"}
            if "to_regclass('ai_chat_turn')" in self._sql:
                return {"rel": "ai_chat_turn"}
            if "to_regclass" in self._sql:
                return {
                    "imp": "ai_recommendation_impression",
                    "evt": "product_event",
                    "attr": "ai_cooperation_attribution",
                    "coop": "cooperation_intent",
                }
            return {
                "requested": 3,
                "completed": 2,
                "with_results": 2,
                "impressions": 0,
                "clicks": 0,
                "cooperations": 0,
                "raw_clicks": 3,
                "raw_cooperations": 1,
            }

    @contextmanager
    def fake_cur(commit=False):
        yield _Cur()

    monkeypatch.setattr(ops_service, "get_cursor", fake_cur)
    funnel = ops_service.get_ai_funnel(7, scene="chat")
    assert funnel["dataStatus"] == "ok"
    stages = {s["key"]: s for s in funnel["stages"]}
    assert stages["requested"]["count"] == 3
    assert stages["completed"]["count"] == 2
    assert stages["with_results"]["count"] == 2
    # E11: 0 impressions is 0 with collected=True (distinct from unavailable None)
    assert stages["impression"]["count"] == 0
    assert stages["impression"]["collected"] is True
    # Independent events remain visible when the strict funnel has no impressions.
    assert stages["clicked"]["count"] == 0
    assert funnel["rawCounts"]["clicks"] == 3
    assert stages["cooperation"]["count"] == 0
    assert funnel["rawCounts"]["cooperations"] == 1
