"""P5-A / A02：AI 会话生命周期与推荐运营统计事实解耦测试。"""

import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.recommendation_attribution import resolve_recommendation
from modules.ai.recommendation_facts import (
    anonymize_user_recommendation_facts,
    backfill_recommendation_facts,
    diff_recommendation_facts,
    extract_valid_card_refs,
    mark_user_facts_chat_cleared,
    upsert_recommendation_fact,
)
from modules.recommendation_ops.ops_service import get_ai_funnel, get_ai_usage


class _FakeFactCursor:
    """模拟 PostgreSQL 最小推荐事实表与聊天表生命周期。"""

    def __init__(self, *, has_fact_table: bool = True):
        self.has_fact_table = has_fact_table
        self.facts: dict[str, dict] = {}
        self.turns: list[dict] = []
        self.messages: list[dict] = []
        self.rowcount = 0
        self._one = None
        self._all: list = []

    def execute(self, sql: str, params=()):
        q = " ".join(sql.split())
        self.rowcount = 0
        self._one = None
        self._all = []

        if "SELECT to_regclass('ai_recommendation_fact')" in q:
            self._one = {"rel": "ai_recommendation_fact" if self.has_fact_table else None}
            return
        if "SELECT to_regclass('ai_llm_usage_event')" in q:
            self._one = {"rel": None}
            return
        if q.startswith("INSERT INTO ai_recommendation_fact"):
            rec_id = params[0]
            if "ON CONFLICT (recommendation_id) DO NOTHING" in q:
                if rec_id in self.facts:
                    self.rowcount = 0
                    return
                self.facts[rec_id] = {
                    "recommendation_id": rec_id,
                    "turn_id": params[1],
                    "user_id": params[2],
                    "scene": params[3],
                    "strategy_version": params[4],
                    "taxonomy_version": params[5],
                    "status": params[6],
                    "valid_cards": params[7].adapted if hasattr(params[7], "adapted") else params[7],
                    "card_count": params[8],
                    "data_source": "backfill",
                    "chat_cleared_at": None,
                    "anonymized_at": None,
                }
                self.rowcount = 1
                return
            existing = self.facts.get(rec_id)
            next_status = params[6]
            refs = params[7].adapted if hasattr(params[7], "adapted") else params[7]
            has_cards = params[13]
            if existing is None:
                self.facts[rec_id] = {
                    "recommendation_id": rec_id,
                    "turn_id": params[1],
                    "user_id": params[2],
                    "scene": params[3],
                    "strategy_version": params[4],
                    "taxonomy_version": params[5],
                    "status": next_status,
                    "valid_cards": refs,
                    "card_count": params[8],
                    "data_source": params[10],
                    "chat_cleared_at": None,
                    "anonymized_at": None,
                }
            else:
                if existing["status"] == "succeeded":
                    pass
                elif existing["status"] == "failed" and next_status in ("queued", "running"):
                    pass
                else:
                    existing["status"] = next_status
                if has_cards:
                    existing["valid_cards"] = refs
                    existing["card_count"] = params[8]
            self.rowcount = 1
            return
        if q.startswith("UPDATE ai_recommendation_fact SET chat_cleared_at"):
            uid = params[0]
            cnt = 0
            for row in self.facts.values():
                if row["user_id"] == uid and row["chat_cleared_at"] is None:
                    row["chat_cleared_at"] = "2026-12-04T00:00:00Z"
                    cnt += 1
            self.rowcount = cnt
            return
        if q.startswith("UPDATE ai_recommendation_fact SET user_id = NULL"):
            uid = params[0]
            cnt = 0
            for row in self.facts.values():
                if row["user_id"] == uid:
                    row["user_id"] = None
                    row["turn_id"] = None
                    row["anonymized_at"] = "2026-12-04T00:00:00Z"
                    cnt += 1
            self.rowcount = cnt
            return
        if "FROM ai_recommendation_fact WHERE user_id = %s AND (recommendation_id = %s OR turn_id = %s)" in q:
            uid, ref1, ref2 = params
            self._all = [
                {
                    "id": None,
                    "turn_id": f["turn_id"],
                    "recommendation_id": f["recommendation_id"],
                    "cards": f["valid_cards"],
                    "scene": f["scene"],
                    "status": f["status"],
                }
                for f in self.facts.values()
                if f["user_id"] == uid and (f["recommendation_id"] == ref1 or f["turn_id"] == ref2)
            ][:2]
            return
        if "FROM ai_chat_turn WHERE user_id = %s AND (turn_id = %s OR recommendation_id = %s)" in q:
            uid, ref1, ref2 = params
            self._all = [
                t
                for t in self.turns
                if t["user_id"] == uid and (t["turn_id"] == ref1 or t["recommendation_id"] == ref2)
            ][:2]
            return
        if q.startswith("SELECT recommendation_id, turn_id, user_id, scene"):
            self._all = [t for t in self.turns if t.get("recommendation_id")]
            return
        if q.startswith("SELECT COUNT(*) AS c FROM ai_chat_turn WHERE recommendation_id IS NOT NULL AND NOT EXISTS"):
            self._one = {
                "c": sum(
                    1 for t in self.turns if t.get("recommendation_id") and t["recommendation_id"] not in self.facts
                )
            }
            return
        if q.startswith("SELECT COUNT(*) AS c FROM ai_chat_turn WHERE recommendation_id IS NOT NULL"):
            self._one = {"c": sum(1 for t in self.turns if t.get("recommendation_id"))}
            return
        if q.startswith("SELECT COUNT(*) AS c FROM ai_recommendation_fact WHERE chat_cleared_at IS NOT NULL"):
            self._one = {"c": sum(1 for f in self.facts.values() if f["chat_cleared_at"] is not None)}
            return
        if q.startswith("SELECT COUNT(*) AS c FROM ai_recommendation_fact"):
            self._one = {"c": len(self.facts)}
            return
        if q.startswith("SELECT COUNT(*) AS c FROM ai_task"):
            self._one = {"c": 0}
            return

    def fetchone(self):
        return self._one

    def fetchall(self):
        return self._all


class TestA02RecommendationFacts:
    def test_extract_valid_card_refs_strips_text_and_pii(self):
        cards = [
            {
                "card_type": "achievement",
                "id": 101,
                "title": "敏感成果标题",
                "phone": "13800138000",
                "reason": "完整模型解释原文",
            },
            {"card_type": "demand", "id": 202, "summary": "需求摘要"},
            {"card_type": "achievement", "id": 101},  # duplicate
            {"card_type": "institution", "id": 303},  # non-attribution card
            {"card_type": "achievement", "id": "bad"},
        ]
        refs = extract_valid_card_refs(cards)
        assert refs == [{"card_type": "achievement", "id": 101}, {"card_type": "demand", "id": 202}]

    def test_delayed_worker_cannot_downgrade_succeeded_fact(self):
        cur = _FakeFactCursor()
        assert upsert_recommendation_fact(
            cur,
            recommendation_id="rec-1",
            turn_id="turn-1",
            user_id=7,
            status="succeeded",
            cards=[{"card_type": "achievement", "id": 88}],
            completed_at_now=True,
        )
        # Delayed worker tries to write 'running' without cards
        upsert_recommendation_fact(
            cur,
            recommendation_id="rec-1",
            turn_id="turn-1",
            user_id=7,
            status="running",
            cards=None,
        )
        assert cur.facts["rec-1"]["status"] == "succeeded"
        assert cur.facts["rec-1"]["valid_cards"] == [{"card_type": "achievement", "id": 88}]

    def test_chat_clear_deletes_chat_but_preserves_attribution_fact(self):
        cur = _FakeFactCursor()
        upsert_recommendation_fact(
            cur,
            recommendation_id="rec-keep",
            turn_id="turn-keep",
            user_id=9,
            scene="chat",
            strategy_version="v2",
            taxonomy_version="tax-1",
            status="succeeded",
            cards=[{"card_type": "achievement", "id": 501}],
            completed_at_now=True,
        )
        # Simulate chat clear: turns/messages are deleted, fact is marked chat_cleared_at
        cur.turns.clear()
        cur.messages.clear()
        cleared = mark_user_facts_chat_cleared(cur, 9)
        assert cleared == 1
        assert cur.facts["rec-keep"]["chat_cleared_at"] is not None

        # Attribution & ops resolution still work after chat history is cleared!
        resolved = resolve_recommendation(cur, 9, "rec-keep")
        assert resolved["recommendation_id"] == "rec-keep"
        assert resolved["cards"] == [{"card_type": "achievement", "id": 501}]

    def test_account_deletion_anonymizes_facts(self):
        cur = _FakeFactCursor()
        upsert_recommendation_fact(
            cur,
            recommendation_id="rec-anon",
            turn_id="turn-anon",
            user_id=12,
            status="succeeded",
            cards=[{"card_type": "demand", "id": 601}],
        )
        assert anonymize_user_recommendation_facts(cur, 12) == 1
        fact = cur.facts["rec-anon"]
        assert fact["user_id"] is None
        assert fact["turn_id"] is None
        assert fact["anonymized_at"] is not None

    def test_backfill_and_diff_are_idempotent(self):
        cur = _FakeFactCursor()
        cur.turns.append(
            {
                "recommendation_id": "rec-legacy",
                "turn_id": "turn-legacy",
                "user_id": 5,
                "scene": "chat",
                "strategy_version": "v1",
                "taxonomy_version": "t1",
                "status": "succeeded",
                "cards": [{"card_type": "achievement", "id": 77, "title": "secret"}],
                "created_at": "2026-12-01T00:00:00Z",
                "completed_at": "2026-12-01T00:00:05Z",
            }
        )
        first = backfill_recommendation_facts(cur)
        second = backfill_recommendation_facts(cur)
        assert first["inserted"] == 1
        assert second["inserted"] == 0
        assert cur.facts["rec-legacy"]["data_source"] == "backfill"
        assert cur.facts["rec-legacy"]["valid_cards"] == [{"card_type": "achievement", "id": 77}]
        diff = diff_recommendation_facts(cur)
        assert diff == {"turnCount": 1, "factCount": 1, "missingInFact": 0, "clearedPreservedInFact": 0}

    def test_ops_funnel_and_usage_prefer_fact_table(self):
        executed_sql: list[str] = []

        class _OpsCursor:
            def execute(self, sql, params=()):
                executed_sql.append(" ".join(sql.split()))

            def fetchone(self):
                last = executed_sql[-1]
                if "to_regclass('ai_recommendation_fact')" in last:
                    return {"rel": "ai_recommendation_fact"}
                if "to_regclass('ai_chat_turn')" in last:
                    return {"rel": "ai_chat_turn"}
                if "to_regclass('ai_recommendation_impression')" in last:
                    return {
                        "imp": "ai_recommendation_impression",
                        "evt": "product_event",
                        "attr": "ai_cooperation_attribution",
                        "coop": "cooperation_intent",
                    }
                if "to_regclass('ai_llm_usage_event')" in last:
                    return {"rel": None}
                if last.startswith("SELECT COUNT(*) AS c FROM ai_recommendation_fact"):
                    return {"c": 12}
                if "FROM ai_task" in last:
                    return {"c": 3}
                return {
                    "requested": 12,
                    "completed": 10,
                    "with_results": 8,
                    "impressions": 6,
                    "clicks": 4,
                    "cooperations": 2,
                    "raw_impressions": 9,
                    "raw_clicks": 5,
                    "raw_cooperations": 2,
                }

        cur = _OpsCursor()
        cm = type("_CM", (), {"__enter__": lambda s: cur, "__exit__": lambda s, *a: False})()
        with patch("modules.recommendation_ops.ops_service.get_cursor", return_value=cm):
            funnel = get_ai_funnel(7)
            usage = get_ai_usage(7)

        assert funnel["dataStatus"] == "ok"
        assert funnel["stages"][0]["count"] == 12
        assert usage["chatTurns"] == 12
        assert any("FROM ai_recommendation_fact" in sql for sql in executed_sql)

    def test_migration_048_contains_minimal_schema_without_sensitive_text(self):
        sql = (
            Path(__file__).resolve().parent.parent / "migrations" / "pg" / "048_phase_p5_a_recommendation_fact.sql"
        ).read_text(encoding="utf-8")
        ddl = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
        assert "CREATE TABLE IF NOT EXISTS ai_recommendation_fact" in ddl
        assert "ON CONFLICT (recommendation_id) DO NOTHING" in ddl
        assert "user_message" not in ddl
        assert "prompt" not in ddl.lower()
