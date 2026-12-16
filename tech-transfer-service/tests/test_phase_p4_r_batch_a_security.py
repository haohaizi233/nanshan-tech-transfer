"""Phase P4-R Batch A 安全止血验收测试（R0-R3 + R7）。

严格禁止使用 `app.dependency_overrides[admin_identity]` 伪造管理员身份，
直接通过真实 JWT + `core.middleware` + `rbac_enforcer` + `step_up` + `rbac` 验证。
"""

from __future__ import annotations

import hashlib
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import app
from core.errors import BizError
from core.jwt_utils import sign_access_token
from modules.security import rbac_enforcer, step_up


class _SecurityFakeCursor:
    """支持 RBAC、Step-up 与 R7 隔离测试的轻量内存假游标。"""

    def __init__(self, state: dict):
        self.state = state
        self._one = None
        self._all = []
        self.rowcount = 0

    def execute(self, sql: str, params=()):
        s = " ".join(sql.split())
        self._one = None
        self._all = []
        self.rowcount = 0

        if "SELECT ur.user_id FROM user_role ur" in s:
            res = []
            for uid in self.state["legacy_admins"]:
                u = self.state["users"].get(uid, {})
                if (
                    uid not in self.state["admin_user_roles"]
                    and u.get("status") == "active"
                    and u.get("deleted_at") is None
                ):
                    res.append({"user_id": uid})
            self._all = res
            return

        if "pg_advisory_xact_lock" in s or s.startswith("SELECT 1 FROM"):
            if "FROM user_role WHERE user_id = %s AND role_code = 'admin'" in s:
                uid = int(params[0])
                self._one = {"?column?": 1} if uid in self.state["legacy_admins"] else None
            return

        if "SELECT status, deleted_at, session_version FROM app_user" in s:
            u = self.state["users"].get(int(params[0]))
            self._one = dict(u) if u else None
            return

        if "SELECT 1 FROM app_user WHERE id = %s AND status = 'active'" in s:
            u = self.state["users"].get(int(params[0]))
            self._one = {"?column?": 1} if (u and u["status"] == "active" and u["deleted_at"] is None) else None
            return

        if "FROM organization_membership m" in s:
            uid = int(params[0])
            self._all = [{"org_id": oid} for oid in self.state["org_memberships"].get(uid, [])]
            return

        if "SELECT aur.user_id FROM admin_user_role aur" in s:
            res = []
            for uid, aur in self.state["admin_user_roles"].items():
                r = self.state["admin_roles"].get(aur["role_code"], {})
                u = self.state["users"].get(uid, {})
                if (
                    aur["role_code"] == "super_admin"
                    and aur["status"] == "active"
                    and r.get("status") == "active"
                    and u.get("status") == "active"
                    and u.get("deleted_at") is None
                ):
                    res.append({"user_id": uid})
            self._all = res
            return

        if "FROM admin_user_role aur JOIN admin_role r" in s:
            uid = int(params[0])
            aur = self.state["admin_user_roles"].get(uid)
            if aur:
                role = self.state["admin_roles"].get(aur["role_code"])
                if role:
                    self._one = {
                        "role_code": aur["role_code"],
                        "data_scope": aur["data_scope"],
                        "aur_status": aur["status"],
                        "authorization_version": aur.get("authorization_version", 1),
                        "permissions": role["permissions"],
                        "role_status": role["status"],
                    }
            return

        if (
            "SELECT * FROM admin_user_role WHERE user_id = %s" in s
            or "SELECT role_code, status FROM admin_user_role" in s
            or "SELECT user_id, role_code FROM admin_user_role" in s
        ):
            uid = int(params[0])
            aur = self.state["admin_user_roles"].get(uid)
            self._one = dict(aur) if aur else None
            return

        if "SELECT aur.user_id FROM admin_user_role aur" in s:
            res = []
            for uid, aur in self.state["admin_user_roles"].items():
                r = self.state["admin_roles"].get(aur["role_code"], {})
                u = self.state["users"].get(uid, {})
                if (
                    aur["role_code"] == "super_admin"
                    and aur["status"] == "active"
                    and r.get("status") == "active"
                    and u.get("status") == "active"
                    and u.get("deleted_at") is None
                ):
                    res.append({"user_id": uid})
            self._all = res
            return

        if "FROM admin_role WHERE code = %s" in s:
            r = self.state["admin_roles"].get(str(params[0]))
            self._one = dict(r) if r else None
            return

        if "SELECT id, user_no, status, deleted_at FROM app_user WHERE id = %s" in s:
            u = self.state["users"].get(int(params[0]))
            self._one = dict(u) if u else None
            return

        if "FROM step_up_grant WHERE grant_hash = %s" in s:
            g = self.state["grants"].get(str(params[0]))
            self._one = dict(g) if g else None
            return

        if s.startswith("UPDATE step_up_grant SET status='consumed'"):
            gid = params[0]
            for g in self.state["grants"].values():
                if g["id"] == gid and g["status"] == "active":
                    g["status"] = "consumed"
                    self.rowcount = 1
            return

        if s.startswith("UPDATE step_up_grant SET status="):
            return

        if s.startswith("INSERT INTO admin_user_role"):
            uid, role_code, dept, scope, reason, by = params
            self.state["admin_user_roles"][int(uid)] = {
                "user_id": int(uid),
                "role_code": role_code,
                "department": dept,
                "data_scope": scope,
                "status": "active",
                "grant_reason": reason,
                "granted_by": by,
                "authorization_version": 1,
            }
            return

        if s.startswith("UPDATE admin_user_role SET status = 'disabled'"):
            uid = int(params[0])
            if uid in self.state["admin_user_roles"]:
                self.state["admin_user_roles"][uid]["status"] = "disabled"
            return

        if s.startswith("UPDATE admin_user_role SET role_code"):
            role_code, dept, scope, _reason, uid = params
            aur = self.state["admin_user_roles"][int(uid)]
            aur["role_code"] = role_code
            aur["department"] = dept
            aur["data_scope"] = scope
            return

        if s.startswith("UPDATE app_user SET session_version"):
            uid = int(params[0])
            if uid in self.state["users"]:
                self.state["users"][uid]["session_version"] += 1
            return

        if s.startswith("UPDATE admin_user_role SET authorization_version"):
            if "WHERE user_id" in s:
                uid = int(params[0])
                if uid in self.state["admin_user_roles"]:
                    self.state["admin_user_roles"][uid]["authorization_version"] += 1
            elif "WHERE role_code" in s:
                rc = str(params[0])
                out = []
                for uid, aur in self.state["admin_user_roles"].items():
                    if aur["role_code"] == rc:
                        aur["authorization_version"] += 1
                        out.append({"user_id": uid})
                self._all = out
            return

        if s.startswith("UPDATE auth_session SET status = 'revoked'") or s.startswith("DELETE FROM user_role"):
            if "DELETE FROM user_role" in s:
                self.state["legacy_admins"].discard(int(params[0]))
            return

        if s.startswith("INSERT INTO user_role"):
            self.state["legacy_admins"].add(int(params[0]))
            return

        if s.startswith("UPDATE admin_role SET name"):
            name, desc, perms_json, rc = params
            role = self.state["admin_roles"][rc]
            role["name"] = name
            role["description"] = desc
            role["permissions"] = perms_json.adapted if hasattr(perms_json, "adapted") else perms_json
            return

    def fetchone(self):
        return self._one

    def fetchall(self):
        return list(self._all)


def _make_state():
    return {
        "users": {
            1: {"id": 1, "user_no": "SUPER1", "status": "active", "deleted_at": None, "session_version": 1},
            2: {"id": 2, "user_no": "AUDIT1", "status": "active", "deleted_at": None, "session_version": 1},
            3: {"id": 3, "user_no": "AIOPS1", "status": "active", "deleted_at": None, "session_version": 1},
            4: {"id": 4, "user_no": "ORGADM1", "status": "active", "deleted_at": None, "session_version": 1},
            5: {"id": 5, "user_no": "PLAIN1", "status": "active", "deleted_at": None, "session_version": 1},
        },
        "legacy_admins": {1, 2, 3, 4},
        "org_memberships": {4: [88]},
        "admin_roles": {
            "super_admin": {"code": "super_admin", "name": "超管", "permissions": ["*"], "status": "active"},
            "auditor": {
                "code": "auditor",
                "name": "审计员",
                "permissions": ["audit.read", "system.overview.read"],
                "status": "active",
            },
            "ai_operator": {
                "code": "ai_operator",
                "name": "AI运营",
                "permissions": ["ai.overview.read", "ai.strategy.read", "ai.strategy.edit", "ai.lab.execute"],
                "status": "active",
            },
            "org_operator": {
                "code": "org_operator",
                "name": "机构运营",
                "permissions": ["business.read", "business.write"],
                "status": "active",
            },
        },
        "admin_user_roles": {
            1: {
                "user_id": 1,
                "role_code": "super_admin",
                "data_scope": "all",
                "status": "active",
                "authorization_version": 1,
            },
            2: {
                "user_id": 2,
                "role_code": "auditor",
                "data_scope": "all",
                "status": "active",
                "authorization_version": 1,
            },
            3: {
                "user_id": 3,
                "role_code": "ai_operator",
                "data_scope": "all",
                "status": "active",
                "authorization_version": 1,
            },
            4: {
                "user_id": 4,
                "role_code": "org_operator",
                "data_scope": "org",
                "status": "active",
                "authorization_version": 1,
            },
        },
        "grants": {},
    }


def _patch_db(monkeypatch, state):
    from contextlib import contextmanager

    @contextmanager
    def fake_cursor(commit=False):
        yield _SecurityFakeCursor(state)

    monkeypatch.setattr("db.get_cursor", fake_cursor)
    monkeypatch.setattr("modules.system_management.rbac.get_cursor", fake_cursor)
    monkeypatch.setattr("modules.system_management.rbac.audit_record", lambda *a, **kw: None)
    monkeypatch.setattr(
        "core.middleware.validate_session_state",
        lambda uid, sid, ver, **kw: SimpleNamespace(
            state="active",
            is_usable_normal=True,
            session_version=state["users"][uid]["session_version"],
        ),
    )
    monkeypatch.setattr("core.middleware.raise_for_session_state", lambda res: None)
    monkeypatch.setattr(
        step_up,
        "_session_revoked_in_db",
        lambda cur, uid, sid, *, token_ver: token_ver != state["users"][uid]["session_version"],
    )


def test_all_admin_routes_declared_and_default_deny():
    from core.rbac_enforcer import DataPolicy
    from core.step_up_policy import ADMIN_STEP_UP_PURPOSES, get_security_operation_policy

    registered = {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        if path.startswith("/api/tech-transfer/v1/admin/")
        for method in operations.keys() & {"get", "post", "patch", "put", "delete"}
    }
    assert registered
    rules = rbac_enforcer.ADMIN_ROUTE_PERMISSIONS
    assert registered <= rules.keys()
    assert all(isinstance(rules[key].data_policy, DataPolicy) for key in registered)
    step_up_rules = {rules[key].step_up_purpose: rules[key] for key in registered if rules[key].step_up_purpose}
    assert step_up_rules.keys() == ADMIN_STEP_UP_PURPOSES
    for purpose, rule in step_up_rules.items():
        policy = get_security_operation_policy(purpose)
        assert policy.requires_request_digest
        assert policy.required_permission == rule.permission

    ctx = rbac_enforcer.AuthorizationContext(
        user_id=1,
        role_code="super_admin",
        permissions=frozenset({"*"}),
        data_scope="all",
        organization_ids=(),
        is_super_admin=True,
    )
    with pytest.raises(BizError) as exc:
        rbac_enforcer.enforce_route_permission(ctx, "GET", "/api/tech-transfer/v1/admin/undeclared-endpoint")
    assert exc.value.http_status == 403


def test_real_jwt_rbac_matrix_and_disabled_admin_cannot_fallback(monkeypatch):
    state = _make_state()
    _patch_db(monkeypatch, state)
    client = TestClient(app)

    auditor_tok = sign_access_token(2, "AUDIT1", ["admin"], sid="11111111-1111-4111-8111-111111111112")
    ai_tok = sign_access_token(3, "AIOPS1", ["admin"], sid="11111111-1111-4111-8111-111111111113")
    super_tok = sign_access_token(1, "SUPER1", ["admin"], sid="11111111-1111-4111-8111-111111111111")

    # 1. Auditor cannot publish AI strategy (403)
    r1 = client.post(
        "/api/tech-transfer/v1/admin/ai/strategies/1/publish",
        headers={"Authorization": f"Bearer {auditor_tok}"},
        json={"reason": "bypass"},
    )
    assert r1.status_code == 403

    # 2. AI operator cannot disable/grant other admins (403)
    r2 = client.post(
        "/api/tech-transfer/v1/admin/system/administrators/2/disable",
        headers={"Authorization": f"Bearer {ai_tok}"},
        json={"reason": "attack"},
    )
    assert r2.status_code == 403

    # 3. Disabled admin_user_role must NOT fall back to legacy user_role='admin'
    state["admin_user_roles"][2]["status"] = "disabled"
    r3 = client.get(
        "/api/tech-transfer/v1/admin/me/permissions",
        headers={"Authorization": f"Bearer {auditor_tok}"},
    )
    assert r3.status_code == 403

    # 4. Super admin can query /admin/me/permissions
    r4 = client.get(
        "/api/tech-transfer/v1/admin/me/permissions",
        headers={"Authorization": f"Bearer {super_tok}"},
    )
    assert r4.status_code == 200
    assert r4.json()["data"]["isSuperAdmin"] is True


def test_rbac_upsert_bypass_closed_last_super_admin_and_step_up(monkeypatch):
    from modules.system_management import rbac

    state = _make_state()
    _patch_db(monkeypatch, state)
    monkeypatch.setattr(
        rbac,
        "get_administrator_detail",
        lambda uid: {"userId": uid, "roleCode": state["admin_user_roles"][uid]["role_code"]},
    )

    actor_super = {"userId": 1, "userNo": "SUPER1"}
    sid = "11111111-1111-4111-8111-111111111111"
    req = SimpleNamespace(headers={"Authorization": f"Bearer {sign_access_token(1, 'SUPER1', ['admin'], sid=sid)}"})
    monkeypatch.setattr(
        step_up,
        "session_context_from_request",
        lambda r, uid: step_up.SessionAuthContext(
            user_id=1,
            sid=sid,
            auth_time=int(time.time()),
            session_version=1,
            token_iat=int(time.time()),
            legacy_fingerprint="",
        ),
    )

    def _issue_grant(purpose: str, target_id: str, token: str):
        fp = step_up._stable_session_digest(1, sid, 1, purpose)
        tfp = step_up._target_fingerprint(target_id, purpose=purpose)
        state["grants"][hashlib.sha256(token.encode()).hexdigest()] = {
            "id": len(state["grants"]) + 1,
            "user_id": 1,
            "purpose": purpose,
            "method": "password",
            "session_fingerprint": fp,
            "session_id": sid,
            "target_fingerprint": tfp,
            "request_digest": step_up.compute_operation_context_digest(
                purpose, target_id, {"role": state["admin_roles"]["auditor"], "dataScope": "all", "department": ""}
            ),
            "status": "active",
            "expires_at": time.time() + 300,
        }

    # 1. UPSERT bypass closed: granting user 2 (already auditor) returns 409 conflict
    with pytest.raises(BizError) as exc_dup:
        rbac.grant_administrator(
            actor_super, {"userNoOrId": "2", "roleCode": "super_admin", "reason": "dup"}, request=req
        )
    assert exc_dup.value.http_status == 409

    # 2. Missing step-up on grant user 5 -> 403
    with pytest.raises(BizError) as exc_su:
        rbac.grant_administrator(actor_super, {"userNoOrId": "5", "roleCode": "auditor", "reason": "init"}, request=req)
    assert exc_su.value.http_status == 403

    # 3. Wrong target step-up -> 403
    _issue_grant("admin_grant", "999", "tok-wrong-target")
    with pytest.raises(BizError) as exc_wt:
        rbac.grant_administrator(
            actor_super,
            {"userNoOrId": "5", "roleCode": "auditor", "reason": "init", "stepUpGrant": "tok-wrong-target"},
            request=req,
        )
    assert exc_wt.value.http_status == 403

    # 4. Valid grant succeeds & consumes once (replay fails)
    _issue_grant("admin_grant", "5", "tok-valid-5")
    res = rbac.grant_administrator(
        actor_super,
        {"userNoOrId": "5", "roleCode": "auditor", "reason": "init", "stepUpGrant": "tok-valid-5"},
        request=req,
    )
    assert res["roleCode"] == "auditor"
    with pytest.raises(BizError):
        # Cannot replay even on update if purpose/status consumed
        rbac.update_administrator(
            actor_super, 5, {"roleCode": "ai_operator", "stepUpGrant": "tok-valid-5"}, request=req
        )

    # 5. Last super admin protected against disable
    with pytest.raises(BizError) as exc_last:
        rbac.disable_administrator(actor_super, 1, "self disable", request=req)
    assert exc_last.value.http_status == 409


def test_cross_user_same_turn_id_isolation(monkeypatch):
    from core.request_schemas import AiCardImpressionRequest
    from modules.recommendation_ops import ops_service
    from modules.recommendation_ops import service as rec_svc

    # Two users both have turn_id = "same-turn"
    turns = [
        {
            "id": 101,
            "recommendation_id": "rec-101",
            "user_id": 11,
            "turn_id": "same-turn",
            "status": "succeeded",
            "cards": [{"id": 7, "card_type": "achievement"}],
        },
        {
            "id": 102,
            "recommendation_id": "rec-102",
            "user_id": 22,
            "turn_id": "same-turn",
            "status": "succeeded",
            "cards": [{"id": 8, "card_type": "achievement"}],
        },
    ]
    feedbacks = {}

    class _TurnCur:
        def __init__(self):
            self._one = None
            self._all = []

        def execute(self, sql: str, params=()):
            s = " ".join(sql.split())
            self._one = None
            self._all = []
            if "SELECT to_regclass('ai_chat_turn')" in s:
                self._one = {"rel": "ai_chat_turn"}
            elif "FROM ai_chat_turn WHERE user_id = %s AND (turn_id = %s OR recommendation_id = %s)" in s:
                uid, tid = int(params[0]), str(params[1])
                self._all = [t for t in turns if t["user_id"] == uid and t["turn_id"] == tid]
            elif "FROM ai_chat_turn WHERE recommendation_id = %s" in s:
                self._one = next((t for t in turns if t["recommendation_id"] == params[0]), None)
            elif "FROM ai_chat_turn WHERE turn_id = %s" in s:
                self._all = [t for t in turns if t["turn_id"] == params[0]]
            elif s.startswith("INSERT INTO ai_recommendation_feedback"):
                tid, rec_id, uid, _rid, _ftype, _rcode, _cmt = params
                feedbacks[(uid, tid)] = {
                    "id": len(feedbacks) + 1,
                    "status": "pending",
                    "revision": 1,
                    "recommendation_id": rec_id,
                }
                self._one = feedbacks[(uid, tid)]

        def fetchone(self):
            return self._one

        def fetchall(self):
            return self._all

    from contextlib import contextmanager

    @contextmanager
    def fake_cur(commit=False):
        yield _TurnCur()

    monkeypatch.setattr(ops_service, "get_cursor", fake_cur)
    monkeypatch.setattr(rec_svc, "get_cursor", fake_cur)
    monkeypatch.setattr(ops_service, "record_product_event", lambda *a, **kw: None)

    # User 22 must resolve rec-102 (not 403 from User 11's row)
    imp = ops_service.record_recommendation_impression(
        {"userId": 22}, "same-turn", AiCardImpressionRequest(targetType="achievement", targetId=8)
    )
    assert imp["recommendationId"] == "rec-102"

    fb = ops_service.submit_recommendation_feedback(
        {"userId": 22}, "same-turn", {"feedbackType": "helpful", "resultId": "8"}
    )
    assert fb["recommendationId"] == "rec-102"

    # Admin bare turn_id query detects ambiguity (409), while recommendationId resolves exact record
    with pytest.raises(BizError) as exc_amb:
        rec_svc.get_ai_recommendation_detail("same-turn")
    assert exc_amb.value.http_status == 409

    det = rec_svc.get_ai_recommendation_detail("rec-102")
    assert det["recommendationId"] == "rec-102"
