"""Phase P9-Chart-R1 真实 PostgreSQL 业务时区与时间窗口边界测试（Batch B1/B2）。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from psycopg2.extras import Json

from modules.recommendation_ops.ops_service import get_ai_funnel
from modules.recommendation_ops.service import get_ai_overview
from tests.test_p9_chart_r1_statistics_pg import bound_migrated_db as bound_migrated_db
from tests.test_phase_p4_r3_release_postgres import fresh_db as fresh_db
from tests.test_phase_p4_r3_release_postgres import migrated_db as migrated_db


def test_cross_midnight_and_year_boundary_half_open_window_pg(bound_migrated_db):
    """验证跨年/跨月/跨业务午夜与半开区间 `[start_at_utc, end_at_utc)` 精确边界。"""
    # 业务时区 Asia/Shanghai 2027-01-01 08:00:00 == 2027-01-01 00:00:00 UTC
    observed_at = datetime(2027, 1, 1, 0, 0, 0, tzinfo=UTC)
    # 7 天窗口起止（Asia/Shanghai）: 2026-12-26 00:00:00+08:00 == 2026-12-25 16:00:00 UTC
    window_start_utc = datetime(2026, 12, 25, 16, 0, 0, tzinfo=UTC)

    with bound_migrated_db, bound_migrated_db.cursor() as cur:
        rows = [
            # 1秒在窗口前（2026-12-25 23:59:59+08:00），不得计入
            ("b-before", window_start_utc - timedelta(seconds=1)),
            # 刚好在窗口起点（2026-12-26 00:00:00+08:00），必须计入 2026-12-26
            ("b-start", window_start_utc),
            # 2026-12-31 16:00:00 UTC == 2027-01-01 00:00:00+08:00，必须计入 2027-01-01
            ("b-newyear", datetime(2026, 12, 31, 16, 0, 0, tzinfo=UTC)),
            # 刚好等于 observed_at（半开区间右边界），不得计入
            ("b-at-end", observed_at),
        ]
        for rec_id, ts in rows:
            cur.execute(
                """INSERT INTO ai_recommendation_fact
                     (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
                   VALUES (%s, %s, 1, 'chat', 'succeeded', '[]'::jsonb, 0, %s, %s)""",
                (rec_id, f"t-{rec_id}", ts, ts),
            )

    ov = get_ai_overview(7, observed_at=observed_at)
    assert ov["dateRange"] == {"start": "2026-12-26", "end": "2027-01-01"}
    assert ov["metrics"]["requestCount"] == 2
    assert ov["trends"]["dates"] == [
        "2026-12-26",
        "2026-12-27",
        "2026-12-28",
        "2026-12-29",
        "2026-12-30",
        "2026-12-31",
        "2027-01-01",
    ]
    assert ov["trends"]["requests"] == [1, 0, 0, 0, 0, 0, 1]


def test_funnel_attribution_window_capped_at_observed_at_pg(bound_migrated_db):
    """验证 B2：请求群体窗口与后续归因窗口分离，且归因截止时间不超过 observed_at。"""
    observed_at = datetime(2026, 12, 7, 10, 0, 0, tzinfo=UTC)
    req_ts = observed_at - timedelta(days=3)

    with bound_migrated_db, bound_migrated_db.cursor() as cur:
        cur.execute("INSERT INTO app_user (id, user_no) VALUES (7901, 'P9R1-TW')")
        cur.execute(
            """INSERT INTO achievement (owner_user_id, created_by_user_id, title, tech_intro, status, published_at)
               VALUES (7901, 7901, 'tw-ach', 'fixture', 'published', NOW()) RETURNING id"""
        )
        ach_id = cur.fetchone()[0]
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
               VALUES ('tw-rec', 'tw-turn', 7901, 'chat', 'succeeded', %s, 1, %s, %s)""",
            (Json([{"card_type": "achievement", "id": ach_id}]), req_ts, req_ts),
        )
        # 曝光发生在请求后第 2 天（在 7 天归因窗内，但在 1 天归因窗外）
        cur.execute(
            """INSERT INTO ai_recommendation_impression
                 (recommendation_id, user_id, target_type, target_id, position, created_at)
               VALUES ('tw-rec', 7901, 'achievement', %s, 1, %s)""",
            (ach_id, req_ts + timedelta(days=2)),
        )

    fn_attr_1 = get_ai_funnel(7, attribution_window_days=1, observed_at=observed_at)
    s1 = {s["key"]: s["count"] for s in fn_attr_1["stages"]}
    assert s1["requested"] == 1
    assert s1["impression"] == 0

    fn_attr_7 = get_ai_funnel(7, attribution_window_days=7, observed_at=observed_at)
    s7 = {s["key"]: s["count"] for s in fn_attr_7["stages"]}
    assert s7["requested"] == 1
    assert s7["impression"] == 1
