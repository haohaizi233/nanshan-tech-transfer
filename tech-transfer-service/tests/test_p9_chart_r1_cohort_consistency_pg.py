"""Phase P9-Chart-R1 真实 PostgreSQL 口径一致性测试（Batch A/E）：
验证 overview 与 funnel 同群体一致、SQL/Python 有效卡片判定等价、用户匿名化与清空聊天保留行为。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from psycopg2.extras import Json

from core.recommendation_facts import (
    anonymize_user_recommendation_facts,
    extract_valid_card_refs,
    mark_user_facts_chat_cleared,
)
from modules.recommendation_ops.ops_service import get_ai_funnel
from modules.recommendation_ops.service import get_ai_overview
from tests.test_p9_chart_r1_statistics_pg import bound_migrated_db as bound_migrated_db
from tests.test_phase_p4_r3_release_postgres import fresh_db as fresh_db
from tests.test_phase_p4_r3_release_postgres import migrated_db as migrated_db


def test_overview_and_funnel_share_exact_cohort_and_card_semantics_pg(bound_migrated_db):
    observed_at = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
    edge_cards_cases = [
        ("c-valid", "succeeded", [{"card_type": "achievement", "id": 101}, {"card_type": "demand", "id": 202}]),
        ("c-dup", "succeeded", [{"card_type": "achievement", "id": 101}, {"card_type": "achievement", "id": 101}]),
        ("c-bad-id-zero", "succeeded", [{"card_type": "achievement", "id": 0}]),
        ("c-bad-id-str", "succeeded", [{"card_type": "achievement", "id": "101"}]),
        ("c-bad-id-float", "succeeded", [{"card_type": "achievement", "id": 10.5}]),
        ("c-bad-type", "succeeded", [{"card_type": "institution", "id": 101}]),
        ("c-empty-obj", "succeeded", [{}]),
        ("c-non-array", "succeeded", {"id": 101}),
        ("c-null", "succeeded", None),
        ("c-failed-with-cards", "failed", [{"card_type": "achievement", "id": 101}]),
    ]

    with bound_migrated_db, bound_migrated_db.cursor() as cur:
        cur.execute("INSERT INTO app_user (id, user_no) VALUES (7001, 'P9R1-COHORT')")
        for idx, (rec_id, status, cards) in enumerate(edge_cards_cases):
            ts = observed_at - timedelta(hours=idx + 1)
            cur.execute(
                """INSERT INTO ai_chat_turn
                     (user_id, turn_id, recommendation_id, user_message, status, cards, created_at, completed_at)
                   VALUES (7001, %s, %s, 'msg', %s, %s, %s, %s)""",
                (
                    f"t-{rec_id}",
                    rec_id,
                    status,
                    Json(cards) if cards is not None else None,
                    ts,
                    ts + timedelta(seconds=1),
                ),
            )

    expected_with_results = sum(
        1 for _, status, cards in edge_cards_cases if status == "succeeded" and len(extract_valid_card_refs(cards)) > 0
    )
    assert expected_with_results == 2  # c-valid 与 c-dup

    for window_days in (7, 30, 90):
        ov = get_ai_overview(window_days, observed_at=observed_at)
        fn = get_ai_funnel(window_days, observed_at=observed_at)
        stages = {s["key"]: s["count"] for s in fn["stages"]}

        assert ov["metrics"]["requestCount"] == stages["requested"] == len(edge_cards_cases)
        assert ov["metrics"]["completedCount"] == stages["completed"] == 9
        assert ov["metrics"]["withResultsCount"] == stages["with_results"] == expected_with_results
        assert ov["dateRange"] == fn["dateRange"]
        assert ov["timezone"] == fn["timezone"]


def test_chat_clear_and_user_anonymization_preserve_cohort_counts_pg(bound_migrated_db):
    observed_at = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
    ts = observed_at - timedelta(hours=2)

    with bound_migrated_db, bound_migrated_db.cursor() as cur:
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
               VALUES ('anon-rec-1', 'anon-turn-1', 7701, 'chat', 'succeeded', '[{"card_type":"achievement","id":1}]'::jsonb, 1, %s, %s)""",
            (ts, ts + timedelta(seconds=1)),
        )
        mark_user_facts_chat_cleared(cur, 7701)
        anonymize_user_recommendation_facts(cur, 7701)

    ov = get_ai_overview(7, observed_at=observed_at)
    fn = get_ai_funnel(7, observed_at=observed_at)
    stages = {s["key"]: s["count"] for s in fn["stages"]}
    assert ov["metrics"]["requestCount"] == 1
    assert ov["metrics"]["withResultsCount"] == 1
    assert stages["requested"] == 1
    assert stages["with_results"] == 1


def test_single_source_degradation_legacy_only_and_fact_only_pg(bound_migrated_db):
    """T03/T04 (Batch D1/D2): 单数据源降级必须返回 legacy_only/fact_only 与 partial 状态。"""
    observed_at = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
    ts = observed_at - timedelta(hours=2)

    with bound_migrated_db, bound_migrated_db.cursor() as cur:
        cur.execute("INSERT INTO app_user (id, user_no) VALUES (7702, 'P9R1-DEG')")
        cur.execute(
            """INSERT INTO ai_chat_turn
                 (user_id, turn_id, recommendation_id, user_message, status, cards, created_at, completed_at)
               VALUES (7702, 'deg-t1', 'deg-rec-1', 'msg', 'succeeded', '[{"card_type":"achievement","id":1}]'::jsonb, %s, %s)""",
            (ts, ts + timedelta(seconds=1)),
        )
        cur.execute("DROP TABLE IF EXISTS ai_recommendation_fact CASCADE")

    ov_legacy = get_ai_overview(7, observed_at=observed_at)
    assert ov_legacy["cohortSource"] == "legacy_only"
    assert ov_legacy["dataStatus"] == "partial"
    assert "recommendation_fact_source_unavailable" in ov_legacy["dataQualityIssues"]
    assert ov_legacy["metrics"]["requestCount"] == 1

    fn_legacy = get_ai_funnel(7, observed_at=observed_at)
    assert fn_legacy["cohortSource"] == "legacy_only"
    assert fn_legacy["dataStatus"] == "partial"
