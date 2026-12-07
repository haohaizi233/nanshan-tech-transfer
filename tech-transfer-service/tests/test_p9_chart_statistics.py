"""Phase P9-Chart 后端统计准确性、业务时区与异常区分测试。"""

from __future__ import annotations

import sys
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import app  # noqa: E402
from core.middleware import admin_identity  # noqa: E402


def _admin_user():
    return {"userId": 1, "userNo": "ADMINADMIN", "roles": ["admin"]}


def _cm(cur):
    @contextmanager
    def _factory(commit=False):
        yield cur

    return _factory


def test_ai_overview_real_requests_and_consistency(monkeypatch):
    from modules.ops import health_diagnostics
    from modules.recommendation_ops import service as rec_svc

    tz = ZoneInfo("Asia/Shanghai")
    today_local = datetime.now(tz).date()
    today_str = today_local.strftime("%Y-%m-%d")
    yesterday_str = (today_local - timedelta(days=1)).strftime("%Y-%m-%d")

    class _AggCursor:
        def __init__(self):
            self._sql = ""

        def execute(self, sql, params=None):
            self._sql = sql

        def fetchone(self):
            if "to_regclass('ai_recommendation_fact')" in self._sql:
                return {"rel": "ai_recommendation_fact"}
            if "to_regclass('ai_chat_turn')" in self._sql:
                return {"rel": "ai_chat_turn"}
            if "to_regclass('ai_recommendation_impression')" in self._sql:
                return {
                    "imp": "ai_recommendation_impression",
                    "evt": "product_event",
                    "attr": "ai_cooperation_attribution",
                    "coop": "cooperation_intent",
                }
            if "exact_cnt" in self._sql:
                return {"exact_cnt": 4, "est_cnt": 0, "exact_avg_ms": 124.5, "exact_p95_ms": 240.0}
            if "exposed_cnt" in self._sql:
                return {"exposed_cnt": 3, "clicked_cnt": 2, "coop_cnt": 1}
            return {}

        def fetchall(self):
            if "GROUP BY 1, 2, 3" in self._sql:
                return [
                    {"day_key": yesterday_str, "raw_status": "succeeded", "has_results": 1, "cnt": 3},
                    {"day_key": today_str, "raw_status": "succeeded", "has_results": 0, "cnt": 1},
                    {"day_key": today_str, "raw_status": "failed", "has_results": 0, "cnt": 1},
                ]
            return []

    monkeypatch.setattr(rec_svc, "get_cursor", _cm(_AggCursor()))
    monkeypatch.setattr(
        health_diagnostics, "collect_ai_chat_health_cached", lambda: {"readiness": {"aiChatReady": True}}
    )

    res = rec_svc.get_ai_overview(7)
    assert res["dataStatus"] == "ok"
    assert res["cohortSource"] == "complete"
    assert res["dataQuality"] == "consistent"
    assert res["timezone"] == "Asia/Shanghai"
    assert res["metricBasis"] == "recommendation_created_date"
    assert res["latencyBasis"] == "request_completion"
    assert res["updatedAt"] is not None
    assert res["metrics"]["requestCount"] == 5
    assert res["metrics"]["completedCount"] == 4
    assert res["metrics"]["withResultsCount"] == 3
    assert res["metrics"]["failedCount"] == 1
    assert res["metrics"]["requestClickRate"] == 0.4
    assert res["metrics"]["exposedRequestClickRate"] == round(2 / 3, 4)
    assert res["metrics"]["impressionClickRate"] is None
    assert res["metrics"]["cooperationRate"] == 0.2
    assert res["metrics"]["avgLatencyMs"] == 124.5
    assert res["metrics"]["p95LatencyMs"] == 240.0
    assert len(res["trends"]["labels"]) == 7
    assert len(res["trends"]["dates"]) == 7
    assert res["trends"]["requests"][-1] == 2
    assert res["trends"]["requests"][-2] == 3
    assert res["trends"]["failed"][-1] == 1


def test_ai_overview_real_zero_requests_returns_empty_status(monkeypatch):
    from modules.ops import health_diagnostics
    from modules.recommendation_ops import service as rec_svc

    class _ZeroCursor:
        def __init__(self):
            self._sql = ""

        def execute(self, sql, params=None):
            self._sql = sql

        def fetchone(self):
            if "to_regclass('ai_recommendation_fact')" in self._sql:
                return {"rel": "ai_recommendation_fact"}
            if "to_regclass('ai_chat_turn')" in self._sql:
                return {"rel": "ai_chat_turn"}
            if "to_regclass('ai_recommendation_impression')" in self._sql:
                return {"imp": None, "evt": None, "attr": None, "coop": None}
            return {}

        def fetchall(self):
            return []

    monkeypatch.setattr(rec_svc, "get_cursor", _cm(_ZeroCursor()))
    monkeypatch.setattr(health_diagnostics, "collect_ai_chat_health_cached", lambda: {"readiness": {}})

    res = rec_svc.get_ai_overview(7)
    assert res["dataStatus"] == "empty"
    assert res["cohortSource"] == "complete"
    assert res["updatedAt"] is not None
    assert res["metrics"]["requestCount"] == 0
    assert res["metrics"]["successRate"] is None
    assert res["trends"]["requests"] == [0] * 7


def test_ai_overview_table_missing_vs_query_failure(monkeypatch):
    from modules.ops import health_diagnostics
    from modules.recommendation_ops import service as rec_svc

    monkeypatch.setattr(health_diagnostics, "collect_ai_chat_health_cached", lambda: {"readiness": {}})

    class _BrokenCursor:
        def execute(self, sql, params=None):
            raise RuntimeError("psycopg2: password=secret connection refused")

        def fetchone(self):
            return None

        def fetchall(self):
            return []

    monkeypatch.setattr(rec_svc, "get_cursor", _cm(_BrokenCursor()))
    res = rec_svc.get_ai_overview(7)
    assert res["dataStatus"] == "unavailable"
    assert res["unavailableReason"] == "query_failed"
    assert res["updatedAt"] is None
    assert res["metrics"]["requestCount"] is None
    assert all(v is None for v in res["trends"]["requests"])
    assert "secret" not in str(res)


def test_ai_overview_partial_when_non_core_check_fails(monkeypatch):
    from modules.ops import health_diagnostics
    from modules.recommendation_ops import service as rec_svc

    class _ZeroCursor:
        def execute(self, sql, params=None):
            self._sql = sql

        def fetchone(self):
            if "to_regclass('ai_recommendation_fact')" in self._sql:
                return {"rel": "ai_recommendation_fact"}
            if "to_regclass('ai_chat_turn')" in self._sql:
                return {"rel": "ai_chat_turn"}
            if "to_regclass('ai_recommendation_impression')" in self._sql:
                return {"imp": None, "evt": None, "attr": None, "coop": None}
            return {}

        def fetchall(self):
            return []

    monkeypatch.setattr(rec_svc, "get_cursor", _cm(_ZeroCursor()))
    monkeypatch.setattr(
        health_diagnostics,
        "collect_ai_chat_health_cached",
        lambda: (_ for _ in ()).throw(RuntimeError("health probe down")),
    )

    res = rec_svc.get_ai_overview(7)
    assert res["dataStatus"] == "partial"
    assert "runtime_health" in res["degradedComponents"]
    assert res["updatedAt"] is not None


def test_business_timezone_midnight_bucketing(monkeypatch):
    from modules.recommendation_ops import service as rec_svc

    tz = ZoneInfo("Asia/Shanghai")
    # 2026-12-06 16:30 UTC == 2026-12-07 00:30 Asia/Shanghai
    dt_utc = datetime(2026, 12, 6, 16, 30, tzinfo=UTC)
    assert rec_svc._to_business_day_key(dt_utc, tz) == "2026-12-07"
    # 2026-12-06 15:30 UTC == 2026-12-06 23:30 Asia/Shanghai
    dt_prev = datetime(2026, 12, 6, 15, 30, tzinfo=UTC)
    assert rec_svc._to_business_day_key(dt_prev, tz) == "2026-12-06"


def test_dashboard_trend_timezone_and_window_bounds():
    from modules.admin.dashboard import dashboard_trend

    tz = ZoneInfo("Asia/Shanghai")
    today_str = datetime.now(tz).date().strftime("%Y-%m-%d")

    class _DashCursor:
        def __init__(self):
            self.queries = []

        def execute(self, sql, params=None):
            self.queries.append((sql, params))

        def fetchall(self):
            return [{"day": today_str, "c": 4}]

    cur = _DashCursor()
    res = dashboard_trend(30, get_cursor_fn=_cm(cur))
    assert res["days"] == 30
    assert res["timezone"] == "Asia/Shanghai"
    assert len(res["labels"]) == 30
    assert len(res["dates"]) == 30
    assert res["users"][-1] == 4
    assert res["dateRange"]["end"] == today_str


def test_admin_ai_overview_http_backward_compatible(monkeypatch):
    from modules.ops import health_diagnostics
    from modules.recommendation_ops import service as rec_svc

    class _EmptyCursor:
        def execute(self, sql, params=None):
            self._sql = sql

        def fetchone(self):
            return {"rel": None}

        def fetchall(self):
            return []

    monkeypatch.setattr(rec_svc, "get_cursor", _cm(_EmptyCursor()))
    monkeypatch.setattr(health_diagnostics, "collect_ai_chat_health_cached", lambda: {"readiness": {}})

    app.dependency_overrides[admin_identity] = _admin_user
    try:
        client = TestClient(app)
        resp = client.get("/api/tech-transfer/v1/admin/ai/overview?days=90")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["windowDays"] == 90
        assert data["dataStatus"] == "unavailable"
        assert data["unavailableReason"] == "table_missing"
        assert data["metrics"]["requestCount"] is None
        assert data["updatedAt"] is None
        assert data["runtime"]["executionSlotsAvailable"] is None
        assert len(data["trends"]["labels"]) == 90
    finally:
        app.dependency_overrides.pop(admin_identity, None)
