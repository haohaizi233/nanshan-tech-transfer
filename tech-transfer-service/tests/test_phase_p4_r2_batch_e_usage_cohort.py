"""Phase P4-R2 Batch E: 真实 LLM 计量幂等落库、零/未采集区分与同 Cohort 漏斗测试。"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime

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
    cohort_turns = [
        {"rec_id": "rec-c1", "status": "succeeded", "cards": [{"id": 10}], "created_at": datetime.now(UTC)},
        {"rec_id": "rec-c2", "status": "succeeded", "cards": [{"id": 20}], "created_at": datetime.now(UTC)},
        {"rec_id": "rec-c3", "status": "failed", "cards": [], "created_at": datetime.now(UTC)},
    ]

    class _Cur:
        def __init__(self):
            self._one = None
            self._all = []

        def execute(self, sql, params=()):
            s = " ".join(sql.split())
            self._one = None
            self._all = []
            if "FROM ai_chat_turn" in s:
                self._all = cohort_turns
            elif "to_regclass('ai_recommendation_impression')" in s:
                self._one = {"rel": "ai_recommendation_impression"}
            elif "FROM ai_recommendation_impression" in s:
                # Only rec-c1 and rec-c2 are in target_ids; simulate 0 impressions (must return 0, NOT None!)
                self._one = {"raw_cnt": 0, "dedup_cnt": 0}
            elif "FROM product_event" in s:
                # Verify cohort filter ANY(%s) is passed with ONLY with_results cohort
                assert set(params[1]) == {"rec-c1", "rec-c2"}
                self._one = {"raw_cnt": 3, "dedup_cnt": 1}
            elif "to_regclass('ai_cooperation_attribution')" in s:
                self._one = {"rel": "ai_cooperation_attribution"}
            elif "FROM ai_cooperation_attribution" in s:
                assert set(params[1]) == {"rec-c1", "rec-c2"}
                self._one = {"raw_cnt": 1, "dedup_cnt": 1}

        def fetchone(self):
            return self._one

        def fetchall(self):
            return self._all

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
    # E09: raw clicks=3, deduplicated cohort clicks=1
    assert stages["clicked"]["count"] == 1
    assert funnel["rawCounts"]["clicks"] == 3
    assert stages["cooperation"]["count"] == 1
