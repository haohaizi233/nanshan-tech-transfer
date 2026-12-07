"""Phase P5-P8-R2 Batch D tests: embedding stale-content guard & bidirectional match scoring."""

from __future__ import annotations

from contextlib import contextmanager

from modules.ai import embedding_worker
from modules.transfer_ops.service import compute_bidirectional_matches


def test_d04_embedding_worker_deactivates_if_entity_unpublished_mid_flight(monkeypatch):
    executed_sqls: list[str] = []

    class _MidFlightCur:
        def __init__(self):
            self._sql = ""
            self._select_step = 0

        def execute(self, sql, params=()):
            self._sql = sql
            executed_sqls.append(sql)

        def fetchone(self):
            if "SELECT content_hash, status FROM ai_embedding_record" in self._sql:
                return None
            if "UPDATE ai_embedding_job" in self._sql:
                return {"id": 11}
            return None

    @contextmanager
    def _fake_cur(commit=False):
        yield _MidFlightCur()

    states = [
        {"id": 101, "title": "公开成果", "status": "published", "deleted_at": None},
        {"id": 101, "title": "公开成果", "status": "offline", "deleted_at": None},
    ]

    monkeypatch.setattr(embedding_worker, "get_cursor", _fake_cur)
    monkeypatch.setattr(embedding_worker, "_load_entity", lambda cur, et, eid: states.pop(0))

    res = embedding_worker.process_embedding_job(
        {"id": 11, "entity_type": "achievement", "entity_id": 101, "worker_id": "w1", "execution_version": 1}
    )
    assert res["status"] == "succeeded"
    assert res["action"] == "deactivated"
    assert any("UPDATE ai_embedding_record" in s and "inactive" in s for s in executed_sqls)
    assert not any("INSERT INTO ai_embedding_record" in s for s in executed_sqls)


def test_d05_bidirectional_matches_enforces_budget_hard_constraints_and_emits_signals():
    achievement = {
        "id": 1,
        "title": "智能工业视觉缺陷检测算法与系统",
        "tech_intro": "高精度表面缺陷识别算法，适用于半导体晶圆检测",
        "application_fields": ["智能制造", "半导体"],
        "price_min_wan": 100,
        "price_max_wan": 150,
        "owner_user_id": 10,
        "status": "published",
        "deleted_at": None,
    }
    candidates = [
        # Valid match with compatible budget & vector similarity
        {
            "id": 201,
            "title": "半导体晶圆视觉检测需求",
            "description": "寻找高精度表面缺陷识别系统",
            "region": "南山区",
            "budget_min_wan": 80,
            "budget_max_wan": 140,
            "owner_user_id": 20,
            "status": "published",
            "deleted_at": None,
            "_vector_similarity": 0.82,
        },
        # Excluded: budget far below price (budget_max 20 * 1.5 = 30 < 100)
        {
            "id": 202,
            "title": "半导体晶圆视觉检测低预算需求",
            "description": "高精度表面缺陷识别",
            "budget_min_wan": 10,
            "budget_max_wan": 20,
            "owner_user_id": 21,
            "status": "published",
            "deleted_at": None,
        },
        # Excluded: same owner
        {
            "id": 203,
            "title": "半导体晶圆视觉检测自建需求",
            "description": "高精度表面缺陷识别",
            "budget_min_wan": 100,
            "budget_max_wan": 150,
            "owner_user_id": 10,
            "status": "published",
            "deleted_at": None,
        },
    ]
    matches = compute_bidirectional_matches("achievement", achievement, candidates, min_score=0.15, limit=10)
    assert [m["targetId"] for m in matches] == [201]
    assert matches[0]["matchSignals"]["vectorSimilarity"] == 0.82
    assert matches[0]["matchSignals"]["budgetBonus"] > 0
    assert len(matches[0]["reasons"]) >= 2
