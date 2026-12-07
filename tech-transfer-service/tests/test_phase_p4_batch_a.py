"""Phase P4 Batch A 接口测试：系统管理概况/版本迁移与 AI 推荐运营概览/记录。"""

from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import app  # noqa: E402
from core.middleware import admin_identity  # noqa: E402


class _EmptyCursor:
    def execute(self, sql, params=None):
        self._sql = sql

    def fetchone(self):
        if "to_regclass" in self._sql:
            return {"rel": None, "w": None, "r": None}
        if "SELECT 1" in self._sql:
            return {"?column?": 1}
        return {"c": 0}

    def fetchall(self):
        return []


@contextmanager
def _fake_cursor(commit=False):
    yield _EmptyCursor()


def _admin_user():
    return {"userId": 1, "userNo": "ADMINADMIN", "roles": ["admin"]}


def test_p4_batch_a_requires_admin_auth():
    client = TestClient(app)
    for path in (
        "/api/tech-transfer/v1/admin/system/overview",
        "/api/tech-transfer/v1/admin/system/services",
        "/api/tech-transfer/v1/admin/system/versions",
        "/api/tech-transfer/v1/admin/system/migrations",
        "/api/tech-transfer/v1/admin/ai/overview",
        "/api/tech-transfer/v1/admin/ai/recommendations",
    ):
        resp = client.get(path)
        assert resp.status_code == 401, f"{path} expected 401, got {resp.status_code}"


def test_system_overview_and_versions_with_admin(monkeypatch):
    from modules.ops import health_diagnostics
    from modules.system_management import service as sys_svc

    monkeypatch.setattr(
        health_diagnostics,
        "collect_ai_chat_health",
        lambda: {
            "apiAlive": True,
            "databaseReady": True,
            "schemaCompatible": True,
            "redisReady": None,
            "agentReachable": False,
            "agentModelConfigured": None,
            "agentProtocolCompatible": None,
            "chatWorkerAlive": False,
            "chatWorkerHeartbeatFresh": False,
            "chatWorkerCapacity": 0,
            "evaluationWorkerAlive": "unknown",
            "executionSlotsAvailable": 0,
            "oldestQueuedTaskAgeSeconds": None,
            "oldestRunningTaskAgeSeconds": None,
            "securityDeliveryConsumerAlive": True,
            "readiness": {
                "serviceAlive": True,
                "businessReady": True,
                "aiChatReady": False,
                "aiEvalReady": False,
                "securityDeliveryReady": True,
            },
        },
    )
    monkeypatch.setattr(sys_svc, "get_cursor", _fake_cursor)
    monkeypatch.setattr(sys_svc.schema_gate, "read_actual_schema_version", lambda cur=None: "044")

    app.dependency_overrides[admin_identity] = _admin_user
    try:
        client = TestClient(app)
        resp = client.get("/api/tech-transfer/v1/admin/system/overview")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert len(data["services"]) == 10
        by_id = {s["id"]: s for s in data["services"]}
        assert by_id["redis"]["status"] == "disabled"
        assert "configReady" in by_id["ai_chat_worker"]["details"]
        assert "AI_INTERNAL_SERVICE_KEY" not in resp.text

        missing = client.get("/api/tech-transfer/v1/admin/system/services/nonexistent")
        assert missing.status_code == 404

        ver = client.get("/api/tech-transfer/v1/admin/system/versions")
        assert ver.status_code == 200
        vdata = ver.json()["data"]
        assert vdata["actualSchemaVersion"] == "044"
        assert vdata["aiAgent"] == "unreported"

        mig = client.get("/api/tech-transfer/v1/admin/system/migrations")
        assert mig.status_code == 200
        assert mig.json()["data"]["available"] is False
    finally:
        app.dependency_overrides.pop(admin_identity, None)


def test_ai_overview_honest_nulls_and_records(monkeypatch):
    from modules.ops import health_diagnostics
    from modules.recommendation_ops import service as rec_svc

    class _EmptyTablesCursor:
        def execute(self, sql, params=None):
            self._sql = sql

        def fetchone(self):
            if "to_regclass('ai_recommendation_fact')" in self._sql:
                return {"rel": "ai_recommendation_fact"}
            if "to_regclass('ai_chat_turn')" in self._sql:
                return {"rel": "ai_chat_turn"}
            if "to_regclass" in self._sql:
                return {"imp": None, "evt": None, "attr": None, "coop": None}
            if "SELECT 1" in self._sql:
                return {"?column?": 1}
            if "exact_cnt" in self._sql:
                return {"exact_cnt": 0, "est_cnt": 0}
            return {"c": 0}

        def fetchall(self):
            return []

    @contextmanager
    def _empty_tables_cursor(commit=False):
        yield _EmptyTablesCursor()

    monkeypatch.setattr(health_diagnostics, "collect_ai_chat_health", lambda: {"readiness": {"aiChatReady": False}})
    monkeypatch.setattr(
        health_diagnostics, "collect_ai_chat_health_cached", lambda: {"readiness": {"aiChatReady": False}}
    )

    app.dependency_overrides[admin_identity] = _admin_user
    try:
        client = TestClient(app)

        # 1. 表存在但真实零请求：empty + 0，转化率与耗时为 None
        monkeypatch.setattr(rec_svc, "get_cursor", _empty_tables_cursor)
        ov_empty = client.get("/api/tech-transfer/v1/admin/ai/overview?days=7")
        assert ov_empty.status_code == 200
        d_empty = ov_empty.json()["data"]
        assert d_empty["dataStatus"] == "empty"
        m_empty = d_empty["metrics"]
        assert m_empty["requestCount"] == 0
        assert m_empty["successRate"] is None
        assert m_empty["requestClickRate"] is None
        assert m_empty["impressionClickRate"] is None
        assert m_empty["cooperationRate"] is None

        # 2. 必要统计表缺失：unavailable + None，绝不伪装为 0
        monkeypatch.setattr(rec_svc, "get_cursor", _fake_cursor)
        ov_missing = client.get("/api/tech-transfer/v1/admin/ai/overview?days=7")
        assert ov_missing.status_code == 200
        d_missing = ov_missing.json()["data"]
        assert d_missing["dataStatus"] == "unavailable"
        assert d_missing["unavailableReason"] == "table_missing"
        assert d_missing["updatedAt"] is None
        assert d_missing["metrics"]["requestCount"] is None

        rec = client.get("/api/tech-transfer/v1/admin/ai/recommendations?page=1&pageSize=10")
        assert rec.status_code == 200
        assert rec.json()["data"]["list"] == []

        det = client.get("/api/tech-transfer/v1/admin/ai/recommendations/turn-missing")
        assert det.status_code == 404
    finally:
        app.dependency_overrides.pop(admin_identity, None)


def test_health_diagnostics_cache_and_force_refresh(monkeypatch):
    from modules.ops import health_diagnostics

    calls = {"n": 0}

    def fake_probe():
        calls["n"] += 1
        return {"apiAlive": True, "probeNo": calls["n"], "readiness": {"businessReady": True}}

    monkeypatch.setattr(health_diagnostics, "collect_ai_chat_health", fake_probe)

    first = health_diagnostics.collect_ai_chat_health_cached(ttl_seconds=10.0)
    second = health_diagnostics.collect_ai_chat_health_cached(ttl_seconds=10.0)
    forced = health_diagnostics.collect_ai_chat_health_cached(force_refresh=True, ttl_seconds=10.0)
    assert first["probeNo"] == 1
    assert second["probeNo"] == 1
    assert forced["probeNo"] == 2
    assert calls["n"] == 2


def test_version_payload_falls_back_to_structural_schema_check(monkeypatch):
    from modules.system_management import service as sys_svc

    monkeypatch.setattr(sys_svc.schema_gate, "read_actual_schema_version", lambda cur=None: None)
    monkeypatch.setattr(sys_svc.schema_gate, "check_required_security_schema", lambda cur=None: {"ok": True})
    monkeypatch.setattr(sys_svc.schema_gate, "check_required_application_schema", lambda cur=None: {"ok": True})

    payload = sys_svc._read_version_payload()
    assert payload["actualSchemaVersion"] == "unverified"
    assert payload["schemaCompatible"] is True


def test_system_overview_force_refresh_query_param(monkeypatch):
    from modules.system_management import service as sys_svc

    seen = []

    def fake_overview(force_refresh: bool = False):
        seen.append(force_refresh)
        return {"platformStatus": "healthy", "services": []}

    monkeypatch.setattr("routes.system_management.get_system_overview", fake_overview)
    monkeypatch.setattr(sys_svc, "get_system_overview", fake_overview)
    app.dependency_overrides[admin_identity] = _admin_user
    try:
        client = TestClient(app)
        resp = client.get("/api/tech-transfer/v1/admin/system/overview?forceRefresh=true")
        assert resp.status_code == 200
        assert seen == [True]
    finally:
        app.dependency_overrides.pop(admin_identity, None)
