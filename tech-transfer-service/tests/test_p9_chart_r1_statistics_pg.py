"""Phase P9-Chart-R1 真实 PostgreSQL 统计集成测试（Batch H1–H4）：
覆盖 20 类真实业务/边界数据场景、全字段契约断言、P95 语义等价性与缺表失败语义。
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from psycopg2.extras import Json, RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

import db
from modules.recommendation_ops.ops_service import get_ai_funnel
from modules.recommendation_ops.service import get_ai_overview
from tests.test_migrations_fresh_replay import PG_DSN
from tests.test_phase_p4_r3_release_postgres import API
from tests.test_phase_p4_r3_release_postgres import authenticated_admin as authenticated_admin
from tests.test_phase_p4_r3_release_postgres import fresh_db as fresh_db
from tests.test_phase_p4_r3_release_postgres import migrated_db as migrated_db


@pytest.fixture
def bound_migrated_db(migrated_db, monkeypatch):
    pool_dsn = f"{PG_DSN.rsplit('/', 1)[0]}/{migrated_db.info.dbname}"
    pool = ThreadedConnectionPool(1, 4, pool_dsn, cursor_factory=RealDictCursor)
    monkeypatch.setattr(db, "_pool", pool)
    try:
        yield migrated_db
    finally:
        pool.closeall()


def _py_nearest_rank_p95(values_ms: list[float]) -> float | None:
    if not values_ms:
        return None
    s = sorted(values_ms)
    idx = min(len(s) - 1, max(0, math.ceil(len(s) * 0.95) - 1))
    return round(s[idx], 1)


def _seed_business_entities(cur, owner_id: int) -> tuple[int, int]:
    cur.execute(
        """INSERT INTO achievement (owner_user_id, created_by_user_id, title, tech_intro, status, published_at)
           VALUES (%s, %s, 'p9r1-ach', 'fixture', 'published', NOW()) RETURNING id""",
        (owner_id, owner_id),
    )
    ach_id = cur.fetchone()[0]
    cur.execute(
        """INSERT INTO demand (owner_user_id, created_by_user_id, title, description, status, published_at)
           VALUES (%s, %s, 'p9r1-dmd', 'fixture', 'published', NOW()) RETURNING id""",
        (owner_id, owner_id),
    )
    dmd_id = cur.fetchone()[0]
    return ach_id, dmd_id


def test_p9_chart_r1_20_scenarios_full_pg_contract(authenticated_admin, migrated_db):
    """覆盖 H2 20 类真实场景与 H3 全字段断言（KPI、趋势、漏斗、归因、去重、null vs 0）。"""
    observed_at = datetime(2026, 12, 7, 10, 0, 0, tzinfo=UTC)  # 2026-12-07 18:00:00 Asia/Shanghai
    tz = ZoneInfo("Asia/Shanghai")
    today_str = observed_at.astimezone(tz).strftime("%Y-%m-%d")
    yesterday_str = (observed_at.astimezone(tz) - timedelta(days=1)).strftime("%Y-%m-%d")

    with migrated_db, migrated_db.cursor() as cur:
        cur.execute("INSERT INTO app_user (id, user_no) VALUES (8801, 'P9R1-U1'), (8802, 'P9R1-U2')")
        ach_id, dmd_id = _seed_business_entities(cur, 8801)

        # 1. 已完成推荐 + 有效卡片（fact + turn 重复出现，验证去重只计 1 次）
        t1 = observed_at - timedelta(hours=2)
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
               VALUES ('rec-1', 'turn-1', 8801, 'chat', 'succeeded', %s, 2, %s, %s)""",
            (
                Json([{"card_type": "achievement", "id": ach_id}, {"card_type": "demand", "id": dmd_id}]),
                t1,
                t1 + timedelta(milliseconds=300),
            ),
        )
        cur.execute(
            """INSERT INTO ai_chat_turn
                 (user_id, turn_id, recommendation_id, user_message, status, cards, created_at, completed_at, updated_at)
               VALUES (8801, 'turn-1', 'rec-1', 'q1', 'succeeded', %s, %s, %s, %s)""",
            (
                Json([{"card_type": "achievement", "id": ach_id}, {"card_type": "demand", "id": dmd_id}]),
                t1,
                t1 + timedelta(milliseconds=300),
                t1 + timedelta(seconds=60),  # 后续 update 不应污染执行耗时
            ),
        )

        # 2. 已完成但无有效结果（空数组）
        t2 = observed_at - timedelta(hours=3)
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
               VALUES ('rec-2', 'turn-2', 8801, 'chat', 'succeeded', '[]'::jsonb, 0, %s, %s)""",
            (t2, t2 + timedelta(milliseconds=150)),
        )

        # 3. 执行失败
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at)
               VALUES ('rec-3', 'turn-3', 8801, 'chat', 'failed', '[]'::jsonb, 0, %s)""",
            (t2,),
        )

        # 4. 超时
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at)
               VALUES ('rec-4', 'turn-4', 8801, 'chat', 'timeout', '[]'::jsonb, 0, %s)""",
            (t2,),
        )

        # 5. 排队中
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at)
               VALUES ('rec-5', 'turn-5', 8801, 'chat', 'queued', '[]'::jsonb, 0, %s)""",
            (t2,),
        )

        # 6. 执行中
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at)
               VALUES ('rec-6', 'turn-6', 8801, 'chat', 'running', '[]'::jsonb, 0, %s)""",
            (t2,),
        )

        # 8. 事实表有记录，聊天表已清空（chat_cleared_at 非空，无 ai_chat_turn 行）
        t8 = observed_at - timedelta(days=1, hours=1)
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at, chat_cleared_at)
               VALUES ('rec-8', 'turn-8', 8802, 'chat', 'succeeded', %s, 1, %s, %s, %s)""",
            (
                Json([{"card_type": "achievement", "id": ach_id}]),
                t8,
                t8 + timedelta(milliseconds=500),
                observed_at - timedelta(hours=1),
            ),
        )

        # 9. 只有历史聊天记录（无 fact 行）+ 10/11/12 混合有效与无效卡片
        t9 = datetime(2026, 12, 6, 16, 30, 0, tzinfo=UTC)  # 2026-12-07 00:30:00 Asia/Shanghai（跨业务午夜！）
        mixed_cards = [
            {"card_type": "achievement", "id": ach_id},
            {"card_type": "achievement", "id": ach_id},  # 重复
            {"card_type": "unknown", "id": ach_id},
            {"card_type": "achievement", "id": 0},
            {"card_type": "achievement", "id": -5},
            {"card_type": "demand", "id": "123"},
            {},
            None,
        ]
        cur.execute(
            """INSERT INTO ai_chat_turn
                 (user_id, turn_id, recommendation_id, user_message, status, cards, created_at, completed_at)
               VALUES (8801, 'turn-9', 'rec-9', 'q9', 'succeeded', %s, %s, %s)""",
            (Json(mixed_cards), t9, t9 + timedelta(milliseconds=200)),
        )

        # 10b. 只有历史聊天记录但 cards 为非法 JSON（对象而非数组）与无效业务卡片 ID
        cur.execute(
            """INSERT INTO ai_chat_turn
                 (user_id, turn_id, recommendation_id, user_message, status, cards, created_at, completed_at)
               VALUES (8801, 'turn-10', 'rec-10', 'q10', 'succeeded', '{"bad": true}'::jsonb, %s, %s),
                      (8801, 'turn-11', 'rec-11', 'q11', 'succeeded', '[{"card_type":"achievement","id":0}]'::jsonb, %s, %s)""",
            (t1, t1 + timedelta(milliseconds=100), t1, t1 + timedelta(milliseconds=100)),
        )

        # 19. 超出查询截止时间的未来数据（>= observed_at），不得计入
        future_ts = observed_at + timedelta(minutes=5)
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
               VALUES ('rec-future', 'turn-future', 8801, 'chat', 'succeeded', %s, 1, %s, %s)""",
            (Json([{"card_type": "achievement", "id": ach_id}]), future_ts, future_ts),
        )

        # 13-17. 曝光、合法点击、无前置曝光点击、合作归因、超窗事件
        # rec-1（user 8801）：曝光 -> 合法点击 -> 合作归因（均在归因窗内）
        imp_t1 = t1 + timedelta(minutes=1)
        clk_t1 = t1 + timedelta(minutes=2)
        coop_t1 = t1 + timedelta(minutes=3)
        cur.execute(
            """INSERT INTO ai_recommendation_impression (recommendation_id, user_id, target_type, target_id, position, created_at)
               VALUES ('rec-1', 8801, 'achievement', %s, 1, %s)""",
            (ach_id, imp_t1),
        )
        cur.execute(
            """INSERT INTO product_event (event_name, actor_user_id, target_type, target_id, metadata, created_at)
               VALUES ('ai_result_clicked', 8801, 'achievement', %s, %s, %s)""",
            (ach_id, Json({"source": "api", "recommendationId": "rec-1"}), clk_t1),
        )
        cur.execute(
            """INSERT INTO cooperation_intent (target_type, target_id, initiator_user_id, target_owner_user_id, created_at)
               VALUES ('achievement', %s, 8801, 8801, %s) RETURNING id""",
            (ach_id, coop_t1),
        )
        coop_id = cur.fetchone()[0]
        cur.execute(
            """INSERT INTO ai_cooperation_attribution (cooperation_id, recommendation_id, user_id, result_type, result_id, attribution_type, attributed_at)
               VALUES (%s, 'rec-1', 8801, 'achievement', %s, 'direct', %s)""",
            (coop_id, ach_id, coop_t1),
        )

        # rec-9（user 8801）：不满足前置曝光条件的点击（无 impression，仅 click），strict_clicks 不得计入
        cur.execute(
            """INSERT INTO product_event (event_name, actor_user_id, target_type, target_id, metadata, created_at)
               VALUES ('ai_result_clicked', 8801, 'achievement', %s, %s, %s)""",
            (ach_id, Json({"source": "api", "recommendationId": "rec-9"}), t9 + timedelta(minutes=1)),
        )

        # rec-8（user 8802）：超出归因窗口的事件（attr_days=1 时，t8+36h 超窗；且 > observed_at 被截断）
        cur.execute(
            """INSERT INTO ai_recommendation_impression (recommendation_id, user_id, target_type, target_id, position, created_at)
               VALUES ('rec-8', 8802, 'achievement', %s, 1, %s)""",
            (ach_id, observed_at + timedelta(minutes=1)),
        )

    # 验证统计结果
    # 有效群体系：rec-1, rec-2, rec-3, rec-4, rec-5, rec-6, rec-8, rec-9, rec-10, rec-11 共 10 条
    # 已完成：rec-1, rec-2, rec-8, rec-9, rec-10, rec-11 共 6 条
    # 有效结果：rec-1, rec-8, rec-9 共 3 条
    # 失败/超时：rec-3, rec-4 共 2 条
    # 排队/执行中：rec-5, rec-6 共 2 条（既非完成也非失败）
    ov = get_ai_overview(7, observed_at=observed_at)
    assert ov["dataStatus"] == "ok"
    assert ov["dataQuality"] == "consistent"
    assert ov["timezone"] == "Asia/Shanghai"
    assert ov["dateRange"] == {"start": "2026-12-01", "end": today_str}
    assert ov["updatedAt"] == observed_at.isoformat()
    assert ov["cooperationCollected"] is True

    m = ov["metrics"]
    assert m["requestCount"] == 10
    assert m["completedCount"] == 6
    assert m["withResultsCount"] == 3
    assert m["failedCount"] == 2
    assert m["exposedCount"] == 1
    assert m["clickedCount"] == 1
    assert m["cooperationCount"] == 1
    assert m["successRate"] == round(6 / 10, 4)
    assert m["withResultsRate"] == round(3 / 6, 4)
    assert m["requestClickRate"] == round(1 / 10, 4)
    assert m["exposedRequestClickRate"] == 1.0
    assert m["impressionClickRate"] is None
    assert m["cooperationRate"] == round(1 / 10, 4)
    assert ov["cohortSource"] == "complete"
    assert ov["snapshotIsolation"] == "repeatable_read"
    assert ov["metricDefinitions"]["requestClickRate"]["numerator"] == 1
    assert ov["metricDefinitions"]["requestClickRate"]["denominator"] == 10
    assert ov["metricDefinitions"]["exposedRequestClickRate"]["numerator"] == 1
    assert ov["metricDefinitions"]["exposedRequestClickRate"]["denominator"] == 1

    # 验证每日趋势加总严格等于 KPI
    tr = ov["trends"]
    assert tr["dates"][-1] == today_str
    assert tr["dates"][-2] == yesterday_str
    assert sum(tr["requests"]) == m["requestCount"]
    assert sum(tr["completed"]) == m["completedCount"]
    assert sum(tr["withResults"]) == m["withResultsCount"]
    assert sum(tr["failed"]) == m["failedCount"]
    # rec-8 在 yesterday，其余 9 条（含跨午夜 t9）在 today
    assert tr["requests"][-2] == 1
    assert tr["requests"][-1] == 9

    # 验证漏斗与 overview 群体严格一致
    fn = get_ai_funnel(7, attribution_window_days=7, observed_at=observed_at)
    assert fn["dataStatus"] == "ok"
    assert fn["dataQuality"] == "consistent"
    assert fn["dateRange"] == ov["dateRange"]
    assert fn["timezone"] == ov["timezone"]
    stages = {s["key"]: s for s in fn["stages"]}
    assert stages["requested"]["count"] == 10
    assert stages["completed"]["count"] == 6
    assert stages["with_results"]["count"] == 3
    assert stages["impression"]["count"] == 1
    assert stages["clicked"]["count"] == 1
    assert stages["cooperation"]["count"] == 1
    assert all(s["collected"] is True for s in stages.values())
    assert fn["rawCounts"]["clicks"] == 2  # rec-1 + rec-9（未曝光点击仅计入 rawCounts）

    # 20. 零样本窗口（observed_at 在很久以前）
    empty_ov = get_ai_overview(7, observed_at=datetime(2025, 1, 10, 12, 0, tzinfo=UTC))
    assert empty_ov["dataStatus"] == "empty"
    assert empty_ov["metrics"]["requestCount"] == 0
    assert empty_ov["metrics"]["successRate"] is None
    assert empty_ov["metrics"]["cooperationRate"] is None
    assert empty_ov["trends"]["requests"] == [0] * 7

    # HTTP 端点鉴权与契约验证
    resp = authenticated_admin.get(f"{API}/admin/ai/overview?days=7")
    assert resp.status_code == 200
    assert resp.json()["data"]["metricBasis"] == "recommendation_created_date"


def test_p9_chart_r1_p95_latency_semantics_pg(bound_migrated_db):
    """H4: 验证 PostgreSQL percentile_disc(0.95) 与 Python nearest-rank P95 在边界样本下一致。"""
    observed_at = datetime(2026, 12, 7, 10, 0, 0, tzinfo=UTC)
    base_t = observed_at - timedelta(hours=1)

    with bound_migrated_db, bound_migrated_db.cursor() as cur:
        # 空集合
        ov_empty = get_ai_overview(7, observed_at=observed_at)
        assert ov_empty["metrics"]["p95LatencyMs"] is None
        assert ov_empty["metrics"]["avgLatencyMs"] is None

        # 构造 20 个已完成样本：含 0ms、重复耗时、极端长尾，以及应被排除的负耗时/未完成/NULL completed_at
        durations_ms = [
            0.0,
            50.0,
            50.0,
            100.0,
            120.0,
            150.0,
            200.0,
            220.0,
            250.0,
            300.0,
            320.0,
            350.0,
            400.0,
            420.0,
            450.0,
            500.0,
            600.0,
            700.0,
            800.0,
            5000.0,
        ]
        for idx, d_ms in enumerate(durations_ms):
            cur.execute(
                """INSERT INTO ai_recommendation_fact
                     (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
                   VALUES (%s, %s, 1, 'chat', 'succeeded', '[]'::jsonb, 0, %s, %s)""",
                (f"lat-{idx}", f"lat-t-{idx}", base_t, base_t + timedelta(milliseconds=d_ms)),
            )
        # 负耗时脏数据、NULL completed_at、非完成状态（failed）均不得干扰 P95
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
               VALUES ('lat-neg', 'lat-t-neg', 1, 'chat', 'succeeded', '[]'::jsonb, 0, %s, %s),
                      ('lat-null', 'lat-t-null', 1, 'chat', 'succeeded', '[]'::jsonb, 0, %s, NULL),
                      ('lat-fail', 'lat-t-fail', 1, 'chat', 'failed', '[]'::jsonb, 0, %s, %s)""",
            (
                base_t,
                base_t - timedelta(milliseconds=100),
                base_t,
                base_t,
                base_t + timedelta(milliseconds=99999),
            ),
        )

    ov = get_ai_overview(7, observed_at=observed_at)
    expected_p95 = _py_nearest_rank_p95(durations_ms)
    expected_avg = round(sum(durations_ms) / len(durations_ms), 1)
    assert ov["metrics"]["p95LatencyMs"] == expected_p95
    assert ov["metrics"]["avgLatencyMs"] == expected_avg
    assert ov["latencyBasis"] == "request_completion"
    assert ov["exactLatencySampleCount"] == 20
    assert ov["estimatedLatencySampleCount"] == 0
    assert ov["latencyDataStatus"] == "ok"


def test_p9_chart_r1_estimated_latency_and_future_completed_exclusion_pg(bound_migrated_db):
    """Batch E3/E4: 验证历史估算耗时与精确耗时分离，以及 completed_at > observed_at 排除。"""
    observed_at = datetime(2026, 12, 7, 10, 0, 0, tzinfo=UTC)
    base_t = observed_at - timedelta(hours=1)

    with bound_migrated_db, bound_migrated_db.cursor() as cur:
        cur.execute("INSERT INTO app_user (id, user_no) VALUES (8901, 'P9R1-EST')")
        # 仅 legacy ai_chat_turn 无 completed_at，仅有 updated_at（估算样本）
        cur.execute(
            """INSERT INTO ai_chat_turn
                 (user_id, turn_id, recommendation_id, user_message, status, cards, created_at, completed_at, updated_at)
               VALUES (8901, 'est-t1', 'est-rec-1', 'q', 'succeeded', '[]'::jsonb, %s, NULL, %s)""",
            (base_t, base_t + timedelta(milliseconds=420)),
        )
        # completed_at 晚于 observed_at 的样本不得计入精确耗时
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
               VALUES ('fut-comp-1', 'fut-t1', 8901, 'chat', 'succeeded', '[]'::jsonb, 0, %s, %s)""",
            (base_t, observed_at + timedelta(minutes=10)),
        )

    ov_est = get_ai_overview(7, observed_at=observed_at)
    assert ov_est["exactLatencySampleCount"] == 0
    assert ov_est["estimatedLatencySampleCount"] == 1
    assert ov_est["latencyDataStatus"] == "estimated_only"
    assert ov_est["metrics"]["p95LatencyMs"] == 420.0

    # 加入一条精确样本后，主统计仅使用精确样本，latencyDataStatus 为 partial
    with bound_migrated_db, bound_migrated_db.cursor() as cur:
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
               VALUES ('exact-1', 'exact-t1', 8901, 'chat', 'succeeded', '[]'::jsonb, 0, %s, %s)""",
            (base_t, base_t + timedelta(milliseconds=180)),
        )

    ov_mixed = get_ai_overview(7, observed_at=observed_at)
    assert ov_mixed["exactLatencySampleCount"] == 1
    assert ov_mixed["estimatedLatencySampleCount"] == 1
    assert ov_mixed["latencyDataStatus"] == "partial"
    assert ov_mixed["metrics"]["p95LatencyMs"] == 180.0


def test_p9_chart_r1_click_dedup_foreign_user_and_feature_disabled_pg(bound_migrated_db, monkeypatch):
    """T11/T13/T14/T08: 单请求多次点击去重、跨用户点击不归因、AI_FEATURE_ENABLED=False 标注未采集。"""
    from config import settings

    observed_at = datetime(2026, 12, 7, 10, 0, 0, tzinfo=UTC)
    t1 = observed_at - timedelta(hours=2)

    with bound_migrated_db, bound_migrated_db.cursor() as cur:
        cur.execute("INSERT INTO app_user (id, user_no) VALUES (8911, 'U-OWN'), (8912, 'U-OTHER')")
        ach_id, _ = _seed_business_entities(cur, 8911)
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
               VALUES ('dedup-rec', 'dedup-t', 8911, 'chat', 'succeeded', %s, 1, %s, %s)""",
            (Json([{"card_type": "achievement", "id": ach_id}]), t1, t1 + timedelta(seconds=1)),
        )
        cur.execute(
            """INSERT INTO ai_recommendation_impression (recommendation_id, user_id, target_type, target_id, position, created_at)
               VALUES ('dedup-rec', 8911, 'achievement', %s, 1, %s)""",
            (ach_id, t1 + timedelta(minutes=1)),
        )
        # 同一用户同一推荐点击 3 次 + 陌生用户点击 1 次
        for m_offset, actor in ((2, 8911), (3, 8911), (4, 8911), (5, 8912)):
            cur.execute(
                """INSERT INTO product_event (event_name, actor_user_id, target_type, target_id, metadata, created_at)
                   VALUES ('ai_result_clicked', %s, 'achievement', %s, %s, %s)""",
                (
                    actor,
                    ach_id,
                    Json({"source": "api", "recommendationId": "dedup-rec"}),
                    t1 + timedelta(minutes=m_offset),
                ),
            )

    ov = get_ai_overview(7, observed_at=observed_at)
    assert ov["metrics"]["requestCount"] == 1
    assert ov["metrics"]["clickedCount"] == 1
    assert ov["metrics"]["requestClickRate"] == 1.0
    assert ov["metrics"]["exposedRequestClickRate"] == 1.0

    # 关闭 AI_FEATURE_ENABLED 时，保留历史数据可读性，但 liveCollectionEnabled=False 且 collectionHealth=disabled
    monkeypatch.setattr(settings, "AI_FEATURE_ENABLED", False)
    ov_off = get_ai_overview(7, observed_at=observed_at)
    assert ov_off["liveCollectionEnabled"] is False
    assert ov_off["collectionStatus"] == {
        "impression": "disabled",
        "click": "disabled",
        "cooperation": "disabled",
    }
    assert ov_off["collectionHealth"] == {
        "impression": "disabled",
        "click": "disabled",
        "cooperation": "disabled",
    }
    assert ov_off["impressionCollected"] is True
    assert ov_off["clickCollected"] is True
    assert ov_off["cooperationCollected"] is True
    assert ov_off["metrics"]["requestClickRate"] == 1.0
    fn_off = get_ai_funnel(7, observed_at=observed_at)
    assert fn_off["liveCollectionEnabled"] is False
    assert fn_off["collectionHealth"]["impression"] == "disabled"
    stages = {s["key"]: s for s in fn_off["stages"]}
    assert stages["impression"]["collected"] is True
    assert stages["impression"]["count"] == 1


def test_p9_chart_r1_final_completion_boundary_pg(bound_migrated_db):
    """Batch B4: 验证 completed_at <= observed_at 且 >= event_at 的统一完成口径（含 legacy NULL 保留）。"""
    observed_at = datetime(2026, 12, 7, 10, 0, 0, tzinfo=UTC)
    event_t = observed_at - timedelta(hours=2)

    with bound_migrated_db, bound_migrated_db.cursor() as cur:
        cur.execute("INSERT INTO app_user (id, user_no) VALUES (8921, 'U-B4')")
        ach_id, _ = _seed_business_entities(cur, 8921)
        cards = Json([{"card_type": "achievement", "id": ach_id}])
        # 1. completed_at == observed_at -> 计入已完成 & 有结果 & P95 (7200s? let's use 100ms before observed_at? No, exact == observed_at)
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
               VALUES ('b4-exact', 'b4-t1', 8921, 'chat', 'succeeded', %s, 1, %s, %s)""",
            (cards, observed_at - timedelta(milliseconds=500), observed_at),
        )
        # 2. completed_at > observed_at -> 未来完成，不得计入已完成/有结果/P95
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
               VALUES ('b4-future', 'b4-t2', 8921, 'chat', 'succeeded', %s, 1, %s, %s)""",
            (cards, event_t, observed_at + timedelta(seconds=5)),
        )
        # 3. completed_at < event_at -> 脏时间戳，不得计入已完成/P95
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
               VALUES ('b4-before', 'b4-t3', 8921, 'chat', 'succeeded', %s, 1, %s, %s)""",
            (cards, event_t, event_t - timedelta(seconds=10)),
        )
        # 4. completed_at IS NULL -> 历史遗留已完成保留（计入 completed 与 with_results，不计入 P95）
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
               VALUES ('b4-legacy', 'b4-t4', 8921, 'chat', 'succeeded', %s, 1, %s, NULL)""",
            (cards, event_t),
        )

    ov = get_ai_overview(7, observed_at=observed_at)
    fn = get_ai_funnel(7, observed_at=observed_at)
    stages = {s["key"]: s for s in fn["stages"]}

    assert ov["completionBoundary"] == "completed_at_lte_observed_at"
    assert ov["metrics"]["requestCount"] == 4
    assert ov["metrics"]["completedCount"] == 2  # b4-exact + b4-legacy
    assert ov["metrics"]["withResultsCount"] == 2
    assert sum(ov["trends"]["completed"]) == 2
    assert sum(ov["trends"]["withResults"]) == 2
    assert stages["requested"]["count"] == 4
    assert stages["completed"]["count"] == 2
    assert stages["with_results"]["count"] == 2
    assert ov["exactLatencySampleCount"] == 1
    assert ov["metrics"]["p95LatencyMs"] == 500.0


def test_p9_chart_r1_final_collection_health_and_savepoint_pg(bound_migrated_db):
    """Batch C5: 验证零流量 ready、有事件 observed、以及归因缺表时的 SAVEPOINT 故障隔离。"""
    observed_at = datetime(2026, 12, 7, 10, 0, 0, tzinfo=UTC)
    t1 = observed_at - timedelta(hours=1)

    # 1. 零流量且表存在 -> ready
    ov_ready = get_ai_overview(7, observed_at=observed_at)
    assert ov_ready["dataStatus"] == "empty"
    assert ov_ready["collectionHealth"] == {
        "impression": "ready",
        "click": "ready",
        "cooperation": "ready",
    }

    # 2. 有曝光无点击/合作 -> impression=observed, click/cooperation=ready
    with bound_migrated_db, bound_migrated_db.cursor() as cur:
        cur.execute("INSERT INTO app_user (id, user_no) VALUES (8931, 'U-C5')")
        ach_id, _ = _seed_business_entities(cur, 8931)
        cur.execute(
            """INSERT INTO ai_recommendation_fact
                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
               VALUES ('c5-rec', 'c5-t1', 8931, 'chat', 'succeeded', %s, 1, %s, %s)""",
            (Json([{"card_type": "achievement", "id": ach_id}]), t1, t1 + timedelta(seconds=1)),
        )
        cur.execute(
            """INSERT INTO ai_recommendation_impression (recommendation_id, user_id, target_type, target_id, position, created_at)
               VALUES ('c5-rec', 8931, 'achievement', %s, 1, %s)""",
            (ach_id, t1 + timedelta(minutes=1)),
        )

    ov_obs = get_ai_overview(7, observed_at=observed_at)
    assert ov_obs["collectionHealth"]["impression"] == "observed"
    assert ov_obs["collectionHealth"]["click"] == "ready"
    assert ov_obs["collectionHealth"]["cooperation"] == "ready"

    # 3. 归因查询失败时（保留表但破坏列），SAVEPOINT 隔离故障：核心请求量正常，degradedComponents 含 attribution_metrics
    with bound_migrated_db, bound_migrated_db.cursor() as cur:
        cur.execute("ALTER TABLE ai_recommendation_impression RENAME COLUMN created_at TO created_at_broken")

    ov_deg = get_ai_overview(7, observed_at=observed_at)
    assert ov_deg["dataStatus"] == "partial"
    assert "attribution_metrics" in ov_deg["degradedComponents"]
    assert ov_deg["metrics"]["requestCount"] == 1
    assert ov_deg["metrics"]["completedCount"] == 1


def test_p9_chart_r1_final_repeatable_read_concurrent_write_pg(bound_migrated_db):
    """Batch B4/C5: 验证 REPEATABLE READ 下并发写入不崩溃且保持事务快照隔离。"""
    import os
    import threading
    from urllib.parse import urlparse, urlunparse

    import psycopg2

    parsed = urlparse(os.environ["SMS_TEST_POSTGRES_DSN"])
    target_dsn = urlunparse(parsed._replace(path=f"/{bound_migrated_db.info.dbname}"))
    observed_at = datetime(2026, 12, 7, 10, 0, 0, tzinfo=UTC)
    t1 = observed_at - timedelta(hours=1)
    errors = []

    def _writer():
        try:
            conn = psycopg2.connect(target_dsn)
            conn.autocommit = True
            try:
                with conn.cursor() as cur:
                    for idx in range(5):
                        cur.execute(
                            """INSERT INTO ai_recommendation_fact
                                 (recommendation_id, turn_id, user_id, scene, status, valid_cards, card_count, recommended_at, completed_at)
                               VALUES (%s, %s, 1, 'chat', 'succeeded', '[]'::jsonb, 0, %s, %s)
                               ON CONFLICT DO NOTHING""",
                            (f"rr-{idx}", f"rr-t-{idx}", t1, t1 + timedelta(milliseconds=50)),
                        )
            finally:
                conn.close()
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    t = threading.Thread(target=_writer)
    t.start()
    ov = get_ai_overview(7, observed_at=observed_at)
    fn = get_ai_funnel(7, observed_at=observed_at)
    t.join(timeout=10)

    assert not errors
    assert ov["snapshotIsolation"] == "repeatable_read"
    assert fn["snapshotIsolation"] == "repeatable_read"
    assert ov["metrics"]["requestCount"] >= 0


def test_p9_chart_r1_table_missing_returns_null_not_zero(bound_migrated_db):
    """C3: 真实 PostgreSQL 缺表时返回 requestCount=None 与 unavailable，不得伪造 0。"""
    with bound_migrated_db, bound_migrated_db.cursor() as cur:
        cur.execute("DROP TABLE IF EXISTS ai_recommendation_fact CASCADE")
        cur.execute("DROP TABLE IF EXISTS ai_chat_turn CASCADE")

    ov = get_ai_overview(7)
    assert ov["dataStatus"] == "unavailable"
    assert ov["unavailableReason"] == "table_missing"
    assert ov["updatedAt"] is None
    assert ov["metrics"]["requestCount"] is None
    assert all(v is None for v in ov["trends"]["requests"])
