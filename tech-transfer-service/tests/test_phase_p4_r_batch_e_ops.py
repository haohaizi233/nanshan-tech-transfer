"""Phase P4-R Batch E 测试：实验室召回边界标注、词库版本化发布与幂等 Token 计量。"""

from __future__ import annotations

from contextlib import contextmanager


def test_publish_taxonomy_version_creates_snapshot(monkeypatch):
    from modules.recommendation_ops import ops_service

    class _Cur:
        def __init__(self):
            self._one = None
            self._all = [
                {
                    "id": 1,
                    "standard_term": "人工智能",
                    "category": "电子信息",
                    "relation_type": "synonym",
                    "synonyms": ["AI"],
                    "related_terms": [],
                    "en_abbr": "AI",
                    "en_name": "Artificial Intelligence",
                }
            ]

        def execute(self, sql, params=()):
            s = " ".join(sql.split())
            if s.startswith("INSERT INTO ai_taxonomy_version"):
                self._one = {"id": 10, "version_no": params[0], "published_at": "2026-12-02T10:00:00Z"}

        def fetchone(self):
            return self._one

        def fetchall(self):
            return self._all

    @contextmanager
    def fake_cur(commit=False):
        yield _Cur()

    monkeypatch.setattr(ops_service, "get_cursor", fake_cur)
    monkeypatch.setattr(ops_service, "audit_record", lambda *a, **kw: None)
    monkeypatch.setattr(ops_service, "require_admin_step_up", lambda *a, **kw: {"id": "g1"})
    res = ops_service.publish_taxonomy_version({"userId": 1, "userNo": "SUPER1"}, reason="release v1")
    assert res["id"] == 10
    assert res["termCount"] == 1
    assert res["versionNo"].startswith("tax-v")


def test_llm_usage_event_idempotent_and_get_ai_usage(monkeypatch):
    from modules.recommendation_ops import ops_service

    seen_calls = set()

    class _Cur:
        def __init__(self):
            self.rowcount = 0
            self._one = None

        def execute(self, sql, params=()):
            s = " ".join(sql.split())
            self._one = None
            if s.startswith("INSERT INTO ai_llm_usage_event"):
                cid = params[0]
                if cid in seen_calls:
                    self.rowcount = 0
                else:
                    seen_calls.add(cid)
                    self.rowcount = 1
            elif "FROM ai_chat_turn" in s:
                self._one = {"c": 3}
            elif "FROM ai_task" in s:
                self._one = {"c": 1}
            elif "to_regclass('ai_llm_usage_event')" in s:
                self._one = {"rel": "ai_llm_usage_event"}
            elif "FROM ai_llm_usage_event" in s:
                self._one = {
                    "total_calls": len(seen_calls),
                    "ok_calls": len(seen_calls),
                    "err_calls": 0,
                    "rep_calls": len(seen_calls),
                    "pt": 120,
                    "ct": 80,
                    "cat": 0,
                    "tt": 200,
                }

        def fetchone(self):
            return self._one

        def fetchall(self):
            return []

    @contextmanager
    def fake_cur(commit=False):
        yield _Cur()

    monkeypatch.setattr(ops_service, "get_cursor", fake_cur)
    ev = {
        "llmCallId": "call-abc-1",
        "recommendationId": "rec-1",
        "promptTokens": 120,
        "completionTokens": 80,
        "totalTokens": 200,
        "usageSource": "provider_reported",
    }
    assert ops_service.record_llm_usage_event(ev) is True
    assert ops_service.record_llm_usage_event(ev) is False  # idempotent duplicate

    usage = ops_service.get_ai_usage(days=7)
    assert usage["usageSource"] == "provider_reported"
    assert usage["promptTokens"] == 120
    assert usage["totalTokens"] == 200
    assert usage["estimatedCost"] is None
