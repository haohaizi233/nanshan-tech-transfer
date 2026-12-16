"""Phase P4-R2 Batch A: 管理员 Step-up 二次认证真实签发、防篡改与原子核销验证。"""

from __future__ import annotations

import time
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import app
from core.jwt_utils import sign_access_token
from core.password import hash_password
from core.rbac_enforcer import AuthorizationContext
from core.step_up_policy import (
    ADMIN_STEP_UP_PURPOSES,
    SECURITY_OPERATION_POLICIES,
)
from modules.security import step_up


def _make_state(password="AdminPass!234", authz_ver=1):
    sid = str(uuid.uuid4())
    return {
        "sid": sid,
        "users": {
            1: {
                "user_status": "active",
                "deleted_at": None,
                "session_version": 1,
                "cred_status": "active",
                "password_configured": True,
                "password_hash": hash_password(password),
                "privileged": True,
            }
        },
        "authz": {
            1: AuthorizationContext(
                user_id=1,
                role_code="super_admin",
                permissions=frozenset({"*"}),
                data_scope="all",
                organization_ids=(),
                is_super_admin=True,
                authorization_version=authz_ver,
            )
        },
        "grants": {},
        "challenges": {},
        "contacts": {
            (1, "email"): "admin@nanshan.example.com",
            (1, "phone"): "13800138000",
        },
    }


class _StepUpCur:
    def __init__(self, state):
        self.s = state
        self._one = None
        self._all = []
        self.rowcount = 0

    def execute(self, sql, params=()):
        self._one = None
        self._all = []
        self.rowcount = 0
        if "FROM app_user au" in sql:
            uid = int(params[0])
            self._one = self.s["users"].get(uid)
        elif "FROM admin_role WHERE code" in sql:
            self._one = {"code": params[0], "status": "active", "permissions": ["business.read"]}
        elif "SELECT id, user_no, status, deleted_at FROM app_user" in sql:
            self._one = {"id": 50, "user_no": "U050", "status": "active", "deleted_at": None}
        elif "SELECT * FROM admin_user_role WHERE user_id" in sql:
            self._one = {"role_code": "platform_operator", "status": "active", "authorization_version": 1}
        elif "SELECT * FROM platform_config_version" in sql:
            self._one = {"version_no": "cfg-test", "status": "draft", "config_data": {}}
        elif "SELECT id, user_id, purpose, method, session_fingerprint" in sql:
            gh = params[0]
            self._one = self.s["grants"].get(gh)
        elif "UPDATE step_up_grant SET status='revoked' WHERE user_id=%s" in sql:
            uid, purpose = int(params[0]), params[1]
            for g in self.s["grants"].values():
                if g["user_id"] == uid and g["purpose"] == purpose and g["status"] == "active":
                    g["status"] = "revoked"
        elif "INSERT INTO step_up_grant" in sql:
            (
                gid,
                uid,
                purpose,
                method,
                eff_fp,
                sid,
                target_fp,
                req_digest,
                authz_ver,
                gh,
                ttl,
            ) = params
            self.s["grants"][gh] = {
                "id": gid,
                "user_id": int(uid),
                "purpose": purpose,
                "method": method,
                "session_fingerprint": eff_fp,
                "session_id": sid,
                "target_fingerprint": target_fp,
                "request_digest": req_digest,
                "authorization_version": authz_ver,
                "grant_hash": gh,
                "status": "active",
                "expires_at": datetime.now(UTC) + timedelta(seconds=int(ttl)),
            }
            self.rowcount = 1
        elif "UPDATE step_up_grant SET status='consumed'" in sql:
            gid = params[0]
            for g in self.s["grants"].values():
                if g["id"] == gid and g["status"] == "active":
                    g["status"] = "consumed"
                    self.rowcount = 1
                    break
        elif "UPDATE step_up_grant SET status=" in sql:
            gid = params[0]
            for g in self.s["grants"].values():
                if g["id"] == gid:
                    g["status"] = "revoked" if "'revoked'" in sql else "expired"
                    self.rowcount = 1
        elif "FROM account_contact" in sql:
            uid, ctype = int(params[0]), params[1]
            val = self.s["contacts"].get((uid, ctype))
            self._one = {"normalized_value": val, "verification_method": "manual"} if val else None
        elif "FROM auth_challenge" in sql and "FOR UPDATE" in sql:
            cid, uid = params[0], int(params[1])
            ch = self.s["challenges"].get(cid)
            self._one = ch if ch and ch["user_id"] == uid else None
        elif "UPDATE auth_challenge SET status='consumed'" in sql:
            cid = params[0]
            if cid in self.s["challenges"]:
                self.s["challenges"][cid]["status"] = "consumed"

    def fetchone(self):
        return self._one

    def fetchall(self):
        return self._all


def _patch_step_up_env(monkeypatch, state):
    @contextmanager
    def fake_tx():
        yield _StepUpCur(state), {"business_writes_started": False}

    @contextmanager
    def fake_cur(commit=False):
        yield _StepUpCur(state)

    monkeypatch.setattr("modules.security.service._challenge_transaction", fake_tx)
    monkeypatch.setattr(step_up, "get_cursor", fake_cur)
    monkeypatch.setattr(step_up, "audit_record", lambda *a, **kw: None)
    monkeypatch.setattr(
        step_up,
        "resolve_authorization_context",
        lambda uid, cur=None: state["authz"].get(int(uid)),
    )
    monkeypatch.setattr("routes.admin_step_up.resolve_authorization_context", lambda uid: state["authz"].get(int(uid)))
    monkeypatch.setattr(
        "modules.system_management.rbac.resolve_authorization_context",
        lambda uid, cur=None: state["authz"].get(int(uid)),
    )
    monkeypatch.setattr("modules.system_management.rbac.get_cursor", fake_cur)
    monkeypatch.setattr("modules.system_management.config_service.get_cursor", fake_cur)
    monkeypatch.setattr(
        step_up,
        "validate_session_state",
        lambda uid, sid, ver, **kw: SimpleNamespace(
            state="active",
            is_usable_normal=True,
            session_version=1,
        ),
    )
    monkeypatch.setattr(step_up, "raise_for_session_state", lambda res, **kw: None)
    monkeypatch.setattr(step_up, "_session_revoked_in_db", lambda cur, uid, sid, *, token_ver: token_ver != 1)
    monkeypatch.setattr("core.middleware._user_is_active", lambda uid: True)
    monkeypatch.setattr("core.middleware._user_session_version", lambda uid: 1)
    monkeypatch.setattr("core.middleware._session_is_active", lambda uid, sid: True)
    monkeypatch.setattr("routes.me.limiter.check", lambda *a, **kw: None)


def _token(uid=1, sid=""):
    return sign_access_token(uid, f"U{uid:03d}", ["admin"], sid=sid, session_version=1, auth_time=int(time.time()))


def test_a00_target_normalization_is_idempotent_and_policies_unified():
    for purpose in ADMIN_STEP_UP_PURPOSES:
        assert purpose in SECURITY_OPERATION_POLICIES
        pol = SECURITY_OPERATION_POLICIES[purpose]
        assert pol.requires_modern_sid is True
        assert pol.single_use is True

    n1 = step_up._normalize_target_contact("admin_grant", "50")
    n2 = step_up._normalize_target_contact("admin_grant", n1)
    assert n1 == "target:admin_grant:50"
    assert n2 == n1
    assert step_up._target_fingerprint("50", purpose="admin_grant") == step_up._target_fingerprint(
        n1, purpose="admin_grant"
    )
    # A13: contact normalization unchanged
    assert step_up._normalize_target_contact("bind_email", "Admin@Example.COM ") == "admin@example.com"


def test_a01_a03_a04_a05_a06_a07_a08_a09_a10_a11_admin_step_up_api_and_consumption(monkeypatch):
    state = _make_state()
    _patch_step_up_env(monkeypatch, state)
    client = TestClient(app)
    tok = _token(1, state["sid"])

    # A03: unauthenticated rejected
    assert client.post("/api/tech-transfer/v1/me/security/step-up/verify", json={}).status_code == 401

    # Non-admin rejected from issuing admin_grant
    state["authz"][2] = None
    state["users"][2] = dict(state["users"][1])
    tok2 = _token(2, state["sid"])
    r_non_admin = client.post(
        "/api/tech-transfer/v1/me/security/step-up/verify",
        headers={"Authorization": f"Bearer {tok2}"},
        json={
            "purpose": "admin_grant",
            "method": "password",
            "currentPassword": "AdminPass!234",
            "targetResource": "50",
        },
    )
    assert r_non_admin.status_code == 403

    # A01: real API issues admin_grant bound to target & requestDigest
    operation = {"roleCode": "platform_operator", "dataScope": "all", "reason": "fixture"}
    prepared = client.post(
        "/api/tech-transfer/v1/me/security/step-up/prepare",
        headers={"Authorization": f"Bearer {tok}"},
        json={"purpose": "admin_grant", "targetResource": "50", "operation": operation},
    )
    assert prepared.status_code == 200, prepared.text
    digest = prepared.json()["data"]["requestDigest"]
    operation_context = {
        "role": {"code": "platform_operator", "status": "active", "permissions": ["business.read"]},
        "dataScope": "all",
        "department": "",
    }
    r_ok = client.post(
        "/api/tech-transfer/v1/me/security/step-up/verify",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "purpose": "admin_grant",
            "method": "password",
            "currentPassword": "AdminPass!234",
            "targetResource": "50",
            "requestDigest": digest,
            "operation": operation,
        },
    )
    assert r_ok.status_code == 200, r_ok.text
    grant = r_ok.json()["data"]["stepUpGrant"]
    assert grant

    req_mock = SimpleNamespace(
        headers={"Authorization": f"Bearer {tok}", "X-Step-Up-Grant": grant},
    )
    cur = _StepUpCur(state)

    # A05: wrong purpose rejected
    with pytest.raises(Exception) as e_purp:
        step_up.require_admin_step_up(
            cur,
            req_mock,
            {"userId": 1},
            purpose="admin_disable",
            target_resource="50",
            operation_context={},
        )
    assert getattr(e_purp.value, "http_status", None) == 403

    # A06: wrong target rejected
    with pytest.raises(Exception) as e_tgt:
        step_up.require_admin_step_up(
            cur,
            req_mock,
            {"userId": 1},
            purpose="admin_grant",
            target_resource="51",
            operation_context=operation_context,
        )
    assert getattr(e_tgt.value, "http_status", None) == 403

    # A08: tampered critical business param rejected
    with pytest.raises(Exception) as e_tamper:
        step_up.require_admin_step_up(
            cur,
            req_mock,
            {"userId": 1},
            purpose="admin_grant",
            target_resource="50",
            operation_context={**operation_context, "dataScope": "self"},
        )
    assert getattr(e_tamper.value, "http_status", None) == 403

    # A07: cross-session rejected
    other_tok = _token(1, str(uuid.uuid4()))
    req_other_sess = SimpleNamespace(headers={"Authorization": f"Bearer {other_tok}", "X-Step-Up-Grant": grant})
    with pytest.raises(Exception) as e_sess:
        step_up.require_admin_step_up(
            cur,
            req_other_sess,
            {"userId": 1},
            purpose="admin_grant",
            target_resource="50",
            operation_context=operation_context,
        )
    assert getattr(e_sess.value, "http_status", None) == 403

    # A04: valid grant consumes once
    consumed = step_up.require_admin_step_up(
        cur,
        req_mock,
        {"userId": 1},
        purpose="admin_grant",
        target_resource="50",
        operation_context=operation_context,
    )
    assert consumed["purpose"] == "admin_grant"

    # A09 / A10: replay / second concurrent consumer rejected
    with pytest.raises(Exception) as e_replay:
        step_up.require_admin_step_up(
            cur,
            req_mock,
            {"userId": 1},
            purpose="admin_grant",
            target_resource="50",
            operation_context=operation_context,
        )
    assert getattr(e_replay.value, "http_status", None) == 403

    # A11: authorization_version bump invalidates unconsumed grant
    prepared = client.post(
        "/api/tech-transfer/v1/me/security/step-up/prepare",
        headers={"Authorization": f"Bearer {tok}"},
        json={"purpose": "admin_disable", "targetResource": "50", "operation": {}},
    )
    assert prepared.status_code == 200, prepared.text
    r_ok2 = client.post(
        "/api/tech-transfer/v1/me/security/step-up/verify",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "purpose": "admin_disable",
            "method": "password",
            "currentPassword": "AdminPass!234",
            "targetResource": "50",
            "operation": {},
            "requestDigest": prepared.json()["data"]["requestDigest"],
        },
    )
    assert r_ok2.status_code == 200
    grant2 = r_ok2.json()["data"]["stepUpGrant"]
    state["authz"][1] = AuthorizationContext(
        user_id=1,
        role_code="super_admin",
        permissions=frozenset({"*"}),
        data_scope="all",
        organization_ids=(),
        is_super_admin=True,
        authorization_version=2,
    )
    req2 = SimpleNamespace(headers={"Authorization": f"Bearer {tok}", "X-Step-Up-Grant": grant2})
    with pytest.raises(Exception) as e_ver:
        step_up.require_admin_step_up(
            cur,
            req2,
            {"userId": 1},
            purpose="admin_disable",
            target_resource="50",
            operation_context={"role_code": "platform_operator", "status": "active", "authorization_version": 1},
        )
    assert getattr(e_ver.value, "http_status", None) == 403


def test_a02_admin_step_up_via_otp_challenge_and_verify(monkeypatch):
    state = _make_state()
    _patch_step_up_env(monkeypatch, state)
    monkeypatch.setattr("modules.security.step_up.settings.EMAIL_ENABLED", True)

    def fake_send_email(user_id, dest, purpose, channel, cid, ctx, **kw):
        from modules.security.service import _hmac_code

        state["challenges"][cid] = {
            "id": cid,
            "user_id": user_id,
            "purpose": "step_up_auth",
            "channel": "email_otp",
            "destination_fingerprint": kw["source_contact_fingerprint"],
            "code_hash": _hmac_code(cid, "step_up_auth", dest, "654321"),
            "status": "pending",
            "attempt_count": 0,
            "max_attempts": 5,
            "expires_at": datetime.now(UTC) + timedelta(minutes=5),
            "send_state": "accepted",
            "session_id": kw["session_id"],
            "session_version": kw["session_version"],
            "sub_purpose": kw["sub_purpose"],
            "target_fingerprint": kw["target_fingerprint"],
            "source_contact_fingerprint": kw["source_contact_fingerprint"],
        }

    with patch("modules.security.email_gateway._send_email", side_effect=fake_send_email):
        with patch("routes.me.email_request_gate", return_value=None):
            client = TestClient(app, base_url="https://testserver")
            tok = _token(1, state["sid"])
            prepared = client.post(
                "/api/tech-transfer/v1/me/security/step-up/prepare",
                headers={"Authorization": f"Bearer {tok}"},
                json={"purpose": "admin_config_publish", "targetResource": "12", "operation": {}},
            )
            assert prepared.status_code == 200, prepared.text
            digest = prepared.json()["data"]["requestDigest"]
            ch_resp = client.post(
                "/api/tech-transfer/v1/me/security/step-up/challenge",
                headers={"Authorization": f"Bearer {tok}"},
                json={
                    "purpose": "admin_config_publish",
                    "method": "old_email_otp",
                    "targetResource": "12",
                    "operation": {},
                    "requestDigest": digest,
                },
            )
            assert ch_resp.status_code == 200, ch_resp.text
            cid = ch_resp.json()["data"]["challengeId"]

            ver_resp = client.post(
                "/api/tech-transfer/v1/me/security/step-up/verify",
                headers={"Authorization": f"Bearer {tok}"},
                json={
                    "purpose": "admin_config_publish",
                    "method": "old_email_otp",
                    "challengeId": cid,
                    "code": "654321",
                    "targetResource": "12",
                    "operation": {},
                    "requestDigest": digest,
                },
            )
            assert ver_resp.status_code == 200, ver_resp.text
            assert ver_resp.json()["data"]["purpose"] == "admin_config_publish"
            assert ver_resp.json()["data"]["stepUpGrant"]
