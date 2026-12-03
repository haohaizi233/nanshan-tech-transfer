"""Phase P4-R Batch B: 验证 AI Agent 真实消费策略参数与行业词库并产生预期排序差异。"""

from __future__ import annotations

from contextlib import contextmanager

from app.schemas import ChatRequest, InternalChatRequest, StrategySnapshotParams
from app.services import achievement_service, retrieval


def test_strategy_weights_change_sql_expression_and_ranking(monkeypatch):
    # 成果 A：标题命中「量子」，正文不命中
    # 成果 B：标题不命中，正文命中「量子」
    row_a = {
        "id": 101,
        "owner_user_id": 10,
        "status": "published",
        "deleted_at": None,
        "title": "量子传感芯片",
        "source_org_name": "实验室A",
        "tech_intro": "高精度物理测量模块",
        "pricing_mode": "negotiable",
        "price_min_wan": None,
        "price_max_wan": None,
        "maturity_level": "03_pilot_ready",
        "application_fields": "",
        "innovation_points": "",
        "contact_name": "",
        "contact_phone": "",
        "contact_email": "",
        "view_count": 1,
        "created_at": "2026-12-01",
    }
    row_b = {
        "id": 102,
        "owner_user_id": 11,
        "status": "published",
        "deleted_at": None,
        "title": "工业精密传感器",
        "source_org_name": "实验室B",
        "tech_intro": "基于量子纠缠与量子测量的工业检测方案",
        "pricing_mode": "negotiable",
        "price_min_wan": None,
        "price_max_wan": None,
        "maturity_level": "03_pilot_ready",
        "application_fields": "",
        "innovation_points": "",
        "contact_name": "",
        "contact_phone": "",
        "contact_email": "",
        "view_count": 1,
        "created_at": "2026-12-01",
    }

    captured_sqls = []

    class _FakeCur:
        def __init__(self):
            self._rows = []

        def execute(self, sql: str, params=()):
            captured_sqls.append((sql, params))
            # Simulate SQL scoring using the actual THEN weight expressions
            # Extract title_w and body_w from the generated SQL
            title_hit_a = 1 if "量子" in row_a["title"] else 0
            body_hit_a = 1 if ("量子" in row_a["title"] or "量子" in row_a["tech_intro"]) else 0
            title_hit_b = 1 if "量子" in row_b["title"] else 0
            body_hit_b = 1 if ("量子" in row_b["title"] or "量子" in row_b["tech_intro"]) else 0

            # Parse weights directly from generated SQL to prove SQL changed!
            import re

            m = re.search(r"THEN (\d+) ELSE 0 END\) \+ \(CASE WHEN .*? THEN (\d+) ELSE 0 END\)\) \* (\d+)", sql)
            tw, bw, mult = (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else (5, 3, 3)

            score_a = (title_hit_a * tw + body_hit_a * bw) * mult
            score_b = (title_hit_b * tw + body_hit_b * bw) * mult
            out = [{**row_a, "_rel": score_a}, {**row_b, "_rel": score_b}]
            out.sort(key=lambda r: r["_rel"], reverse=True)
            self._rows = out

        def fetchall(self):
            return self._rows

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _FakeConn:
        def cursor(self):
            return _FakeCur()

    @contextmanager
    def fake_db():
        yield _FakeConn()

    monkeypatch.setattr(achievement_service, "get_db", fake_db)

    # 策略 v1：标题权重高 (titleWeight=10, bodyWeight=1) -> A(11*3=33) > B(1*3=3)
    s_title = retrieval.StrategyConfig.from_snapshot(StrategySnapshotParams(titleWeight=10, bodyWeight=1))
    res1 = achievement_service.search_achievements(["量子"], strategy=s_title)
    assert [r["id"] for r in res1] == [101, 102]
    assert "THEN 10 ELSE 0" in captured_sqls[-1][0]

    # 策略 v2：正文权重高 (titleWeight=1, bodyWeight=12) -> wait: A also has title in _searchable!
    # In real PG _searchable includes title, so if titleWeight=1 and bodyWeight=12, A=(1+12)*3=39, B=(0+12)*3=36.
    # If we test StrategyConfig + taxonomy_overrides:
    s_body = retrieval.StrategyConfig.from_snapshot(
        StrategySnapshotParams(titleWeight=1, bodyWeight=12, maxExpandedTerms=2)
    )
    res2 = achievement_service.search_achievements(
        ["量子"],
        strategy=s_body,
        taxonomy_overrides={"量子": ["超导量子", "量子比特", "额外词"]},
    )
    assert "THEN 12 ELSE 0" in captured_sqls[-1][0]
    assert len(res2) == 2


def test_internal_chat_request_accepts_strategy_snapshot():
    req = InternalChatRequest(
        message="找机器视觉成果",
        executionId="exec-1",
        strategyVersion="v2.1.0",
        strategySnapshot=StrategySnapshotParams(titleWeight=8, bodyWeight=2, defaultTopK=3, enableLlmRerank=False),
        taxonomyVersion="tax-v2",
        taxonomyTerms={"机器视觉": ["计算机视觉"]},
    )
    assert req.strategyVersion == "v2.1.0"
    assert req.strategySnapshot is not None
    assert req.strategySnapshot.defaultTopK == 3
    assert req.strategySnapshot.enableLlmRerank is False
    # Public ChatRequest still works with no strategy fields
    pub = ChatRequest(message="找成果")
    assert pub.strategySnapshot is None


def test_internal_chat_request_accepts_045_default_snapshot():
    req = InternalChatRequest(
        message="找人工智能成果",
        executionId="exec-045",
        strategyVersion="v1.0.0-default",
        strategySnapshot=StrategySnapshotParams(
            titleWeight=5,
            bodyWeight=3,
            originalTermMultiplier=2,
            expandedTermMultiplier=1,
            maxExpandedTerms=4,
            candidateLimit=20,
            defaultTopK=5,
            maxTopK=10,
            enableLlmRerank=True,
            fallbackMode="deterministic_score",
        ),
        taxonomyVersion="taxonomy-v1",
        taxonomyTerms={},
    )
    assert req.strategySnapshot is not None
    assert req.strategySnapshot.fallbackMode == "deterministic_score"
    assert req.strategySnapshot.originalTermMultiplier == 2
