"""Phase P4-R Batch C 测试：平台业务配置真实生效、DB 异常不绕过停用策略与第三方检测维度。"""

from __future__ import annotations

from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from app import app
from core.errors import BizError
from core.middleware import identity


def test_effective_platform_config_retains_disabled_snapshot_on_db_error(monkeypatch):
    from core import platform_config
    from modules.system_management import config_service

    with platform_config._TRUSTED_CFG_LOCK:
        platform_config._LAST_TRUSTED_CFG = None

    class _OkCur:
        def execute(self, sql, params=()):
            pass

        def fetchone(self):
            return {"version_no": "cfg-v1", "config_data": {"enableNewUserRegistration": False}}

    @contextmanager
    def ok_cm():
        yield _OkCur()

    monkeypatch.setattr(config_service, "get_cursor", ok_cm)
    first = config_service.get_effective_platform_config()
    assert first["config"]["enableNewUserRegistration"] is False
    assert first["degraded"] is False

    # DB fails -> must retain disabled state, never silently re-enable
    @contextmanager
    def err_cm():
        raise RuntimeError("db down")
        yield

    monkeypatch.setattr(config_service, "get_cursor", err_cm)
    with pytest.raises(BizError) as exc_info:
        config_service.get_effective_platform_config(fail_closed_on_error=True)
    assert exc_info.value.http_status == 503
    second = config_service.get_effective_platform_config(fail_closed_on_error=False)
    assert second["degraded"] is True
    assert second["config"]["enableNewUserRegistration"] is False


def test_feature_toggles_enforce_403_on_registration_eval_and_capital(monkeypatch):
    from modules.system_management import config_service

    monkeypatch.setattr(
        config_service,
        "get_effective_platform_config",
        lambda *a, **kw: {
            "versionNo": "cfg-v2",
            "config": {
                "enableNewUserRegistration": False,
                "enableAiEvaluation": False,
                "enableCapitalService": False,
            },
            "degraded": False,
        },
    )

    client = TestClient(app)
    r_reg = client.post(
        "/api/tech-transfer/v1/auth/register",
        json={
            "phone": "13800138000",
            "challengeId": "00000000-0000-4000-8000-000000000001",
            "code": "123456",
            "password": "Password123!",
            "displayName": "TestUser",
        },
    )
    assert r_reg.status_code == 403

    r_cap = client.get("/api/invest-orgs")
    assert r_cap.status_code == 403

    app.dependency_overrides[identity] = lambda: {"userId": 10, "userNo": "U10", "roles": ["user"]}
    try:
        r_eval = client.post("/api/tech-transfer/v1/ai/evaluation-tasks", json={"achievementId": 1})
        assert r_eval.status_code == 403
    finally:
        app.dependency_overrides.pop(identity, None)


def test_integration_check_returns_explicit_verification_dimensions(monkeypatch):
    from config import settings
    from modules.system_management import config_service

    monkeypatch.setattr(settings, "SENDCLOUD_SMS_USER", "u")
    monkeypatch.setattr(settings, "SENDCLOUD_SMS_KEY", "k")
    monkeypatch.setattr(config_service, "audit_record", lambda *a, **kw: None)

    res = config_service.check_integration({"userId": 1, "userNo": "SUPER1"}, "sendcloud_sms")
    assert res["status"] == "configured"
    assert res["dimensions"]["configurationStatus"] == "configured"
    assert res["dimensions"]["connectivityStatus"] == "not_probed"
    assert res["dimensions"]["authenticationStatus"] == "not_probed"
    assert res["dimensions"]["capabilityStatus"] == "not_probed"
