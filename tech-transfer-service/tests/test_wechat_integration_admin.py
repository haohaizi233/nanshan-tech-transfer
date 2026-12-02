"""微信小程序身份认证与后台第三方服务管理接线测试。"""

from __future__ import annotations

import io
import json
import threading
import time
import urllib.error
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app import app
from core.middleware import admin_identity


def _admin_user():
    return {"userId": 1, "userNo": "ADMINADMIN", "roles": ["admin"], "status": "active"}


def _reset_wechat_state():
    from modules.identity import wechat
    from modules.system_management import config_service

    with wechat._health_lock:
        wechat._last_health_snapshot = None
        wechat._last_health_key = None
        wechat._last_health_at = 0.0
        wechat._health_inflight_event = None
    with wechat._token_lock:
        wechat._token_cache.clear()
    with config_service._WECHAT_METRICS_LOCK:
        config_service._WECHAT_METRICS_CACHE = None
        config_service._WECHAT_METRICS_AT = 0.0


def test_wechat_config_status_matrix(monkeypatch):
    from config import settings
    from modules.identity import wechat

    _reset_wechat_state()

    # 1. Both AppID and Secret present, login disabled, web absent
    monkeypatch.setattr(settings, "WECHAT_APPID", "wx2a1234567890c508")
    monkeypatch.setattr(settings, "WECHAT_APP_SECRET", "super_secret_value_123")
    monkeypatch.setattr(settings, "WECHAT_LOGIN_ENABLED", False)
    monkeypatch.setattr(settings, "WECHAT_OPEN_ENABLED", False)
    monkeypatch.setattr(settings, "WECHAT_OPEN_APPID", "")
    monkeypatch.setattr(settings, "WECHAT_OPEN_APP_SECRET", "")

    st = wechat.get_wechat_miniapp_config_status()
    assert st.configured is True
    assert st.enabled is False
    assert st.appid_configured is True
    assert st.secret_configured is True
    assert st.appid_masked == "wx2a**********c508"
    assert "super_secret_value_123" not in st.model_dump_json()

    # 2. Only AppID
    monkeypatch.setattr(settings, "WECHAT_APP_SECRET", "")
    monkeypatch.setattr(settings, "WECHAT_LOGIN_ENABLED", True)
    st2 = wechat.get_wechat_miniapp_config_status()
    assert st2.configured is False
    assert st2.enabled is False
    assert st2.appid_configured is True
    assert st2.secret_configured is False

    # 3. Only Secret
    monkeypatch.setattr(settings, "WECHAT_APPID", "")
    monkeypatch.setattr(settings, "WECHAT_APP_SECRET", "sec")
    st3 = wechat.get_wechat_miniapp_config_status()
    assert st3.configured is False
    assert st3.enabled is False
    assert st3.appid_configured is False
    assert st3.secret_configured is True

    # 4. Neither present
    monkeypatch.setattr(settings, "WECHAT_APP_SECRET", "")
    st4 = wechat.get_wechat_miniapp_config_status()
    assert st4.configured is False
    assert st4.appid_masked is None

    # 5. Enabled with both present, web absent does not affect miniapp
    monkeypatch.setattr(settings, "WECHAT_APPID", "wx2a1234567890c508")
    monkeypatch.setattr(settings, "WECHAT_APP_SECRET", "sec")
    monkeypatch.setattr(settings, "WECHAT_LOGIN_ENABLED", True)
    st5 = wechat.get_wechat_miniapp_config_status()
    assert st5.configured is True
    assert st5.enabled is True
    assert wechat.wechat_login_enabled() is True
    assert wechat.get_wechat_web_config_status() == {"configured": False, "enabled": False}


def test_wechat_health_check_upstream_scenarios_and_no_secret_leak(monkeypatch):
    from config import settings
    from modules.identity import wechat

    monkeypatch.setattr(settings, "WECHAT_APPID", "wx2a1234567890c508")
    monkeypatch.setattr(settings, "WECHAT_APP_SECRET", "TOP_SECRET_VALUE_999")
    monkeypatch.setattr(settings, "WECHAT_LOGIN_ENABLED", True)

    def _mock_resp(payload: bytes | str, status: int = 200):
        resp = MagicMock()
        resp.status = status
        raw = payload.encode("utf-8") if isinstance(payload, str) else payload
        resp.read.return_value = raw
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = False
        return resp

    # 1. Success
    _reset_wechat_state()
    monkeypatch.setattr(
        wechat.urllib.request,
        "urlopen",
        lambda req, timeout=4.0: _mock_resp(
            json.dumps({"access_token": "SECRET_ACCESS_TOKEN_XYZ", "expires_in": 7200})
        ),
    )
    ok_res = wechat.check_wechat_miniapp_health(request_id="req-ok", force=True)
    assert ok_res["status"] == "healthy"
    assert ok_res["success"] is True
    assert ok_res["cached"] is False
    assert "SECRET_ACCESS_TOKEN_XYZ" not in json.dumps(ok_res)
    assert "TOP_SECRET_VALUE_999" not in json.dumps(ok_res)

    # 2. Cooldown cache hit
    cached_res = wechat.check_wechat_miniapp_health(request_id="req-cached")
    assert cached_res["cached"] is True
    assert cached_res["status"] == "healthy"

    # 3. Official error codes
    for errcode, expected_code in [
        (40013, "INVALID_APPID"),
        (40125, "INVALID_SECRET"),
        (40164, "IP_NOT_ALLOWED"),
        (45009, "RATE_LIMITED"),
    ]:
        _reset_wechat_state()
        monkeypatch.setattr(
            wechat.urllib.request,
            "urlopen",
            lambda req, timeout=4.0, c=errcode: _mock_resp(json.dumps({"errcode": c, "errmsg": "err"})),
        )
        r = wechat.check_wechat_miniapp_health(force=True)
        assert r["success"] is False
        assert r["errorCode"] == expected_code
        assert r["upstreamErrCode"] == errcode

    # 4. Timeout
    _reset_wechat_state()
    monkeypatch.setattr(
        wechat.urllib.request,
        "urlopen",
        lambda req, timeout=4.0: (_ for _ in ()).throw(TimeoutError("timed out")),
    )
    r_timeout = wechat.check_wechat_miniapp_health(force=True)
    assert r_timeout["errorCode"] == "TIMEOUT"
    assert r_timeout["status"] == "unavailable"

    # 5. Network error
    _reset_wechat_state()
    monkeypatch.setattr(
        wechat.urllib.request,
        "urlopen",
        lambda req, timeout=4.0: (_ for _ in ()).throw(urllib.error.URLError("dns fail")),
    )
    r_net = wechat.check_wechat_miniapp_health(force=True)
    assert r_net["errorCode"] == "NETWORK_ERROR"

    # 6. HTTP 5xx
    _reset_wechat_state()
    monkeypatch.setattr(
        wechat.urllib.request,
        "urlopen",
        lambda req, timeout=4.0: (_ for _ in ()).throw(
            urllib.error.HTTPError("https://api.weixin.qq.com", 502, "Bad Gateway", {}, io.BytesIO(b""))
        ),
    )
    r_5xx = wechat.check_wechat_miniapp_health(force=True)
    assert r_5xx["errorCode"] == "UPSTREAM_ERROR"

    # 7. Invalid JSON
    _reset_wechat_state()
    monkeypatch.setattr(wechat.urllib.request, "urlopen", lambda req, timeout=4.0: _mock_resp(b"not-json"))
    r_json = wechat.check_wechat_miniapp_health(force=True)
    assert r_json["errorCode"] == "UPSTREAM_ERROR"

    # 8. Missing access_token / expires_in
    _reset_wechat_state()
    monkeypatch.setattr(
        wechat.urllib.request, "urlopen", lambda req, timeout=4.0: _mock_resp(json.dumps({"errcode": 0}))
    )
    r_missing = wechat.check_wechat_miniapp_health(force=True)
    assert r_missing["errorCode"] == "UPSTREAM_ERROR"


def test_wechat_health_check_single_flight_concurrency(monkeypatch):
    from config import settings
    from modules.identity import wechat

    _reset_wechat_state()
    monkeypatch.setattr(settings, "WECHAT_APPID", "wx2a1234567890c508")
    monkeypatch.setattr(settings, "WECHAT_APP_SECRET", "sec")
    monkeypatch.setattr(settings, "WECHAT_LOGIN_ENABLED", True)

    calls = {"n": 0}

    def slow_urlopen(req, timeout=4.0):
        calls["n"] += 1
        time.sleep(0.08)
        resp = MagicMock()
        resp.status = 200
        resp.read.return_value = json.dumps({"access_token": "tok", "expires_in": 7200}).encode()
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = False
        return resp

    monkeypatch.setattr(wechat.urllib.request, "urlopen", slow_urlopen)

    results = []
    threads = [threading.Thread(target=lambda: results.append(wechat.check_wechat_miniapp_health())) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert calls["n"] == 1
    assert len(results) == 5
    assert all(r["status"] == "healthy" for r in results)


def test_admin_integration_endpoints_auth_and_wiring(monkeypatch):
    from config import settings
    from modules.identity import wechat
    from modules.system_management import config_service

    _reset_wechat_state()
    monkeypatch.setattr(settings, "WECHAT_APPID", "wx2a1234567890c508")
    monkeypatch.setattr(settings, "WECHAT_APP_SECRET", "TOP_SECRET_999")
    monkeypatch.setattr(settings, "WECHAT_LOGIN_ENABLED", False)
    monkeypatch.setattr(settings, "WECHAT_OPEN_ENABLED", False)
    monkeypatch.setattr(settings, "WECHAT_OPEN_APPID", "")
    monkeypatch.setattr(settings, "WECHAT_OPEN_APP_SECRET", "")
    monkeypatch.setattr(config_service, "audit_record", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        config_service,
        "_collect_wechat_metrics",
        lambda force_refresh=False: {
            "loginToday": None,
            "loginSuccessToday": None,
            "loginFailedToday": None,
            "loginSuccessRate": None,
            "boundUsers": 0,
            "lastLoginSuccessAt": None,
        },
    )

    client = TestClient(app)
    # Unauthorized without admin
    unauth = client.post("/api/tech-transfer/v1/admin/system/integrations/wechat_auth/check")
    assert unauth.status_code == 401

    app.dependency_overrides[admin_identity] = _admin_user
    try:
        listed = client.get("/api/tech-transfer/v1/admin/system/integrations")
        assert listed.status_code == 200
        wx_item = next(x for x in listed.json()["data"]["list"] if x["id"] == "wechat_auth")
        assert wx_item["configured"] is True
        assert wx_item["enabled"] is False
        assert wx_item["details"]["appidMasked"] == "wx2a**********c508"
        assert wx_item["details"]["secretConfigured"] is True
        assert wx_item["health"]["status"] == "disabled"
        assert wx_item["metrics"]["boundUsers"] == 0
        assert "TOP_SECRET_999" not in listed.text

        chk = client.post("/api/tech-transfer/v1/admin/system/integrations/wechat_auth/check")
        assert chk.status_code == 200
        cdata = chk.json()["data"]
        assert cdata["integrationId"] == "wechat_auth"
        assert cdata["status"] == "disabled"
        assert cdata["errorCode"] == "DISABLED"
        assert "TOP_SECRET_999" not in chk.text

        # Now enable and mock upstream
        monkeypatch.setattr(settings, "WECHAT_LOGIN_ENABLED", True)
        assert wechat.get_last_wechat_health_snapshot()["status"] == "unverified"
    finally:
        app.dependency_overrides.pop(admin_identity, None)
