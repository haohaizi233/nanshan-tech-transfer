"""Phase P4-R2 Batch G: 平台配置多 Worker 安全失败、注册开关门禁与第三方 4 维状态测试。"""

from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

import pytest

from core.errors import BizError
from modules.identity import service as identity_svc
from modules.identity.provider import ExternalIdentity
from modules.system_management import config_service


def test_g1_registration_switch_blocks_new_user_but_allows_existing_user(monkeypatch):
    ext = ExternalIdentity(
        issuer="wechat_miniapp", tenant_id="app1", external_subject="openid-1", display_name="测试用户"
    )
    state = {"existing": None}

    class _Cur:
        def execute(self, sql, params=()):
            pass

        def fetchone(self):
            return state["existing"]

        def fetchall(self):
            return []

    @contextmanager
    def fake_cur(commit=False):
        yield _Cur()

    monkeypatch.setattr(identity_svc, "get_cursor", fake_cur)
    with patch(
        "core.platform_config.get_effective_platform_config",
        return_value={"config": {"enableNewUserRegistration": False}},
    ):
        # New user creation blocked
        with pytest.raises(BizError) as exc:
            identity_svc.find_or_create_user(ext)
        assert exc.value.http_status == 403

        # Existing user login still succeeds
        state["existing"] = {"user_id": 42, "display_name_snapshot": "老用户"}
        monkeypatch.setattr(identity_svc, "_get_roles", lambda cur, uid: ["user"])
        ctx, is_new = identity_svc.find_or_create_user(ext)
        assert is_new is False
        assert ctx.userId == 42


def test_g2_fail_closed_never_falls_back_to_stale_enabled_cache(monkeypatch):
    from core import platform_config

    # Populate stale in-process cache with enabled=True
    platform_config._LAST_TRUSTED_CFG = {"versionNo": "v1", "config": {"enableNewUserRegistration": True}}

    @contextmanager
    def broken_cur():
        raise RuntimeError("db unavailable")
        yield  # pragma: no cover

    monkeypatch.setattr(config_service, "get_cursor", broken_cur)
    with pytest.raises(BizError) as exc:
        config_service.get_effective_platform_config(fail_closed_on_error=True)
    assert exc.value.http_status == 503


def test_g3_check_integration_never_reports_healthy_from_env_alone_and_exposes_4_dimensions(monkeypatch):
    monkeypatch.setattr(config_service.settings, "SENDCLOUD_SMS_USER", "u")
    monkeypatch.setattr(config_service.settings, "SENDCLOUD_SMS_KEY", "k")
    monkeypatch.setattr(config_service, "audit_record", lambda *a, **kw: None)

    res = config_service.check_integration({"userId": 1, "userNo": "U001"}, "sendcloud_sms")
    assert res["status"] == "configured"
    assert res["status"] != "healthy"
    for dim in ("configurationStatus", "connectivityStatus", "authenticationStatus", "capabilityStatus"):
        assert dim in res["dimensions"]
    assert res["dimensions"]["connectivityStatus"] == "not_probed"
    assert res["dimensions"]["authenticationStatus"] == "not_probed"
    assert res["dimensions"]["capabilityStatus"] == "not_probed"
