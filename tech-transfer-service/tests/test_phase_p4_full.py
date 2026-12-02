"""Phase P4 全量测试（Batch B-F）：RBAC、平台配置、第三方服务、推荐策略/词库/实验室/反馈。"""

from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import app  # noqa: E402
from core.middleware import admin_identity, identity  # noqa: E402


def _admin_user():
    return {"userId": 32, "userNo": "ADMINADMIN", "roles": ["admin"]}


def _normal_user():
    return {"userId": 100, "userNo": "U202600100", "roles": ["user"]}


def test_p4_full_requires_auth():
    client = TestClient(app)
    for method, path in (
        ("GET", "/api/tech-transfer/v1/admin/system/roles"),
        ("GET", "/api/tech-transfer/v1/admin/system/administrators"),
        ("GET", "/api/tech-transfer/v1/admin/system/config"),
        ("GET", "/api/tech-transfer/v1/admin/system/integrations"),
        ("GET", "/api/tech-transfer/v1/admin/ai/strategies"),
        ("GET", "/api/tech-transfer/v1/admin/ai/taxonomy"),
        ("GET", "/api/tech-transfer/v1/admin/ai/feedback"),
        ("POST", "/api/tech-transfer/v1/ai/recommendations/t1/feedback"),
    ):
        resp = client.request(method, path)
        assert resp.status_code == 401, f"{method} {path} expected 401, got {resp.status_code}"


def test_strategy_validation_and_config_whitelist():
    from modules.recommendation_ops.ops_service import validate_strategy_params
    from modules.system_management.config_service import _validate_config_data

    ok, errs, cleaned = validate_strategy_params({"titleWeight": 8, "defaultTopK": 6, "maxTopK": 10})
    assert ok is True and errs == []
    assert cleaned["titleWeight"] == 8

    bad_ok, bad_errs, _ = validate_strategy_params({"defaultTopK": 12, "maxTopK": 5})
    assert bad_ok is False
    assert any("默认返回数量" in e for e in bad_errs)

    cfg = _validate_config_data({"platformName": "南山科转通", "JWT_SECRET": "hacked", "cooperationValidDays": 45})
    assert "JWT_SECRET" not in cfg
    assert cfg["cooperationValidDays"] == 45


def test_integrations_never_leak_secrets(monkeypatch):
    from modules.system_management import config_service as cfg_svc

    @contextmanager
    def _empty_cur(commit=False):
        class C:
            def execute(self, *a, **kw):
                pass
            def fetchone(self):
                return {"rel": None}
            def fetchall(self):
                return []
        yield C()

    monkeypatch.setattr(cfg_svc, "get_cursor", _empty_cur)
    app.dependency_overrides[admin_identity] = _admin_user
    try:
        client = TestClient(app)
        resp = client.get("/api/tech-transfer/v1/admin/system/integrations")
        assert resp.status_code == 200
        assert "SMTP_PASSWORD" not in resp.text
        assert "SENDCLOUD_SMS_KEY" not in resp.text
        assert "AI_INTERNAL_SERVICE_KEY" not in resp.text
    finally:
        app.dependency_overrides.pop(admin_identity, None)


def test_last_super_admin_protection(monkeypatch):
    from modules.system_management import rbac

    @contextmanager
    def _single_super_cur(commit=False):
        class C:
            def __init__(self):
                self._sql = ""
            def execute(self, sql, params=None):
                self._sql = sql
            def fetchone(self):
                return {"user_id": 32, "role_code": "super_admin", "status": "active"}
            def fetchall(self):
                return [{"user_id": 32}]
        yield C()

    monkeypatch.setattr(rbac, "get_cursor", _single_super_cur)
    app.dependency_overrides[admin_identity] = _admin_user
    try:
        client = TestClient(app)
        resp = client.post("/api/tech-transfer/v1/admin/system/administrators/32/disable", json={"reason": "test"})
        assert resp.status_code == 409
    finally:
        app.dependency_overrides.pop(admin_identity, None)


def test_feedback_ownership_enforced(monkeypatch):
    from modules.recommendation_ops import ops_service

    @contextmanager
    def _other_owner_cur(commit=False):
        class C:
            def execute(self, sql, params=None):
                pass
            def fetchone(self):
                return {"user_id": 999, "cards": []}
        yield C()

    monkeypatch.setattr(ops_service, "get_cursor", _other_owner_cur)
    app.dependency_overrides[identity] = _normal_user
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/tech-transfer/v1/ai/recommendations/turn-other/feedback",
            json={"feedbackType": "unhelpful", "reasonCode": "irrelevant"},
        )
        assert resp.status_code == 403
    finally:
        app.dependency_overrides.pop(identity, None)
